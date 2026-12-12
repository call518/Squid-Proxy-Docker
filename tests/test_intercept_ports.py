"""Ports from .env: Squid and iptables-intercept.example.sh use the same values.

Squid starts with non-default ports, and the example script reads the intercept
ports from a .env file, as it does next to docker-compose.yaml.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import URL_HTTP, URL_HTTPS, Squid, apply_rules, client, lines, results_for, run_rules

PORTS_ENV = "SQUID_PORT=23128\nSQUID_INTERCEPT_HTTP_PORT=23129\nSQUID_INTERCEPT_HTTPS_PORT=23130\n"


def redirects(output: str) -> list[str]:
    return [rule for rule in lines(output) if "REDIRECT" in rule]


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / ".env"
    path.write_text(PORTS_ENV)
    return path


def test_squid_and_rules_use_ports_from_env(squid: Squid, env_file: Path) -> None:
    squid.start("off", squid_port="23128", intercept_http_port="23129", intercept_https_port="23130")
    logs = squid.logs()
    for port in ("23128", "23129", "23130"):
        assert f"local=0.0.0.0:{port}" in logs, logs
    out = apply_rules(f"container:{squid.cid}", env_file=env_file)
    assert "Intercept ports: TCP 80 -> 23129, TCP 443 -> 23130" in out, out
    rules = redirects(out)
    assert len(rules) == 4, rules  # PREROUTING and OUTPUT, for 80 and 443
    for rule in rules:
        expected = "23129" if "--dport 80 " in rule else "23130"
        assert rule.endswith(f"--to-ports {expected}"), rule

    mark = squid.log_mark()
    out = lines(
        client(
            f"ip route replace default via {squid.ip()}\ncurl_code $URL_HTTP; curl_code $URL_HTTPS",
            network=squid.network,
            extra=["--cap-add", "NET_ADMIN"],
        )
    )
    assert out == ["200 rc=0", "200 rc=0"], out
    log = squid.log_since(mark)
    assert results_for(log, f"GET {URL_HTTP} ") == ["TCP_MISS:ORIGINAL_DST"], log
    assert any("TCP_TUNNEL:ORIGINAL_DST" in line and URL_HTTPS.split("/")[2] in line for line in log), log


def test_rules_default_ports_without_env(client_image: None) -> None:
    out = apply_rules("bridge")
    assert "Intercept ports: TCP 80 -> 13129, TCP 443 -> 13130" in out, out


def test_environment_overrides_env_file(client_image: None, env_file: Path) -> None:
    out = apply_rules("bridge", "SQUID_INTERCEPT_HTTP_PORT=33129", env_file)
    assert "Intercept ports: TCP 80 -> 33129, TCP 443 -> 23130" in out, out


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("SQUID_INTERCEPT_HTTP_PORT=0\n", "intercept ports must be port numbers 1-65535"),
        ("SQUID_INTERCEPT_HTTP_PORT=abc\n", "intercept ports must be port numbers 1-65535"),
        ("SQUID_INTERCEPT_HTTP_PORT=13130\n", "must be different (both 13130)"),
    ],
)
def test_rules_refuse_invalid_ports(client_image: None, tmp_path: Path, content: str, message: str) -> None:
    path = tmp_path / ".env"
    path.write_text(content)
    result = run_rules("bridge", env_file=path)
    assert result.returncode == 1
    assert message in result.stderr, result.stderr
    assert "-A " not in result.stdout  # nothing applied
