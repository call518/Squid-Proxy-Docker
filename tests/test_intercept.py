"""Transparent mode with iptables-intercept.example.sh, in off and bump modes.

The Squid container acts as the clients' gateway: the example script runs in its
network namespace with LAN_IF=eth0, and a client routes its default traffic
through it without any proxy settings. Host iptables are not touched.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import CLIENT_IMAGE, REPO_DIR, URL_HTTP, URL_HTTPS, Squid, client, is_squid_issuer, lines, results_for, run


def apply_rules(network: str, env: str = "") -> str:
    """Run the example script with LAN_IF=eth0 (plus env) in a network namespace.

    Returns the resulting nat PREROUTING and OUTPUT rules.
    """
    result = run(
        [
            "docker", "run", "--rm", "--network", network, "--cap-add", "NET_ADMIN",
            "-v", f"{REPO_DIR / 'iptables-intercept.example.sh'}:/ipt.sh:ro",
            CLIENT_IMAGE, "bash", "-c",
            f"LAN_IF=eth0 {env} /ipt.sh && iptables -t nat -S PREROUTING && iptables -t nat -S OUTPUT",
        ]
    )  # fmt: skip
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def rule_index(rules: list[str], *parts: str) -> int:
    """Position of the first rule containing all parts (rules are matched top-down)."""
    return next(i for i, rule in enumerate(rules) if all(part in rule for part in parts))


@pytest.fixture(scope="module", params=["off", "bump"])
def intercept(request: pytest.FixtureRequest, squid: Squid, certs: Path) -> Squid:
    mode: str = request.param
    squid.start(mode, certs=certs if mode != "off" else None)
    rules = lines(apply_rules(f"container:{squid.cid}"))
    for chain in ("PREROUTING", "OUTPUT"):
        chain_rules = [rule for rule in rules if rule.startswith(f"-A {chain} ")]
        # The default BYPASS_DST (127.0.0.0/8) must be checked before any REDIRECT.
        assert rule_index(chain_rules, "-d 127.0.0.0/8", "RETURN") < rule_index(
            chain_rules, "--dport 443", "REDIRECT --to-ports 13130"
        ), chain_rules
    return squid


def test_gateway_client(intercept: Squid, ca_crt: Path) -> None:
    mode = intercept.env["SQT_MODE"]
    install_ca = "cp /ca/squid-ca.crt /usr/local/share/ca-certificates/ && update-ca-certificates >/dev/null 2>&1"
    mark = intercept.log_mark()
    out = lines(
        client(
            f"{install_ca if mode != 'off' else ':'}\n"
            f"ip route replace default via {intercept.ip()}\n"
            "curl_code $URL_HTTP; curl_code $URL_HTTP\n"
            "curl_code $URL_HTTPS; curl_code $URL_HTTPS; curl_issuer $URL_HTTPS",
            network=intercept.network,
            ca_crt=ca_crt,
            extra=["--cap-add", "NET_ADMIN"],
        )
    )
    log = intercept.log_since(mark)
    assert out[:4] == ["200 rc=0"] * 4, out

    http = results_for(log, f"GET {URL_HTTP} ")
    assert http[0] == "TCP_MISS:ORIGINAL_DST"
    assert "HIT" in http[1]

    if mode == "off":
        assert not is_squid_issuer(out[4]), out[4]
        assert any("TCP_TUNNEL:ORIGINAL_DST" in line for line in log), log
    else:
        assert is_squid_issuer(out[4]), out[4]
        https = results_for(log, f"GET {URL_HTTPS} ")
        assert https[0] == "TCP_MISS:ORIGINAL_DST"
        assert "HIT" in https[1]


def test_local_traffic_is_intercepted(intercept: Squid, ca_crt: Path) -> None:
    cacert = "--cacert /ca/squid-ca.crt" if intercept.env["SQT_MODE"] != "off" else ""
    mark = intercept.log_mark()
    out = lines(
        client(
            f"curl_code $URL_HTTP; curl_code {cacert} $URL_HTTPS",
            network=f"container:{intercept.cid}",
            ca_crt=ca_crt,
        )
    )
    assert out == ["200 rc=0", "200 rc=0"]
    log = intercept.log_since(mark)
    assert any("ORIGINAL_DST" in line for line in log), log


def test_local_loopback_is_not_intercepted(intercept: Squid) -> None:
    # Nothing listens on 127.0.0.1:80 there: a direct connection is refused
    # (curl exit 7). If it were intercepted, Squid would answer 403 instead.
    mark = intercept.log_mark()
    out = client("curl_code http://127.0.0.1/", network=f"container:{intercept.cid}")
    assert out.strip() == "000 rc=7"
    assert not [line for line in intercept.log_since(mark) if "127.0.0.1" in line]


def test_custom_bypass_cidrs_return_before_redirect(client_image: None) -> None:
    # Rule generation only, in a throwaway client container's own namespace.
    rules = lines(apply_rules("bridge", 'BYPASS_DST="127.0.0.0/8 10.0.0.0/8 192.168.0.0/16"'))
    for chain in ("PREROUTING", "OUTPUT"):
        chain_rules = [rule for rule in rules if rule.startswith(f"-A {chain} ")]
        redirect = rule_index(chain_rules, "--dport 80", "REDIRECT")
        for cidr in ("127.0.0.0/8", "10.0.0.0/8", "192.168.0.0/16"):
            assert rule_index(chain_rules, f"-d {cidr}", "RETURN") < redirect, chain_rules


def test_direct_access_blocked_except_explicit_port(intercept: Squid) -> None:
    probe = (
        f"for p in 13129 13130 13128; do "
        f'timeout 5 bash -c "</dev/tcp/{intercept.ip()}/$p" 2>/dev/null && echo $p:open || echo $p:closed; done'
    )
    assert lines(client(probe, network=intercept.network)) == ["13129:closed", "13130:closed", "13128:open"]
