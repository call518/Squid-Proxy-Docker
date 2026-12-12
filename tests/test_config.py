"""Static checks: script syntax and Compose file validity."""

from __future__ import annotations

import os
import re

import pytest

from helpers import REPO_DIR, TESTS_DIR, Squid, run


@pytest.mark.parametrize(
    "script", ["generate-ca.sh", "iptables-intercept.example.sh", "iptables-policy-route.example.sh"]
)
def test_bash_syntax(script: str) -> None:
    result = run(["bash", "-n", str(REPO_DIR / script)])
    assert result.returncode == 0, result.stderr


def test_entrypoint_sh_syntax() -> None:
    result = run(["sh", "-n", str(REPO_DIR / "entrypoint.sh")])
    assert result.returncode == 0, result.stderr


def test_iptables_samples_valid_once_uncommented(tmp_path) -> None:
    text = (REPO_DIR / "iptables-intercept.example.sh").read_text()
    uncommented = re.sub(r"(?m)^#(if |    iptables|fi$|iptables )", r"\1", text)
    assert uncommented != text, "no commented samples found"
    script = tmp_path / "uncommented.sh"
    script.write_text(uncommented)
    result = run(["bash", "-n", str(script)])
    assert result.returncode == 0, result.stderr


def test_compose_file_valid() -> None:
    result = run(["docker", "compose", "-f", str(REPO_DIR / "docker-compose.yaml"), "config", "-q"])
    assert result.returncode == 0, result.stderr


def test_intercept_override_uses_host_network_without_ports() -> None:
    result = run(
        [
            "docker", "compose",
            "-f", str(REPO_DIR / "docker-compose.yaml"),
            "-f", str(REPO_DIR / "docker-compose.intercept.yaml"),
            "config",
        ]
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert "network_mode: host" in result.stdout
    assert "published:" not in result.stdout


def test_squidstats_overlay_valid(tmp_path) -> None:
    # squidstats.env is local (git-ignored); config needs one to exist.
    (tmp_path / "squidstats.env").write_text("FIRST_PASSWORD=x\n")
    result = run(
        [
            "docker", "compose", "--project-directory", str(tmp_path),
            "-f", str(REPO_DIR / "docker-compose.yaml"),
            "-f", str(REPO_DIR / "docker-compose.squidstats.yaml"),
            "config",
        ]
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert "network_mode: service:squid-container" in result.stdout
    # The panel port only on localhost; the cache manager is not published.
    assert "host_ip: 127.0.0.1" in result.stdout and "published: \"5000\"" in result.stdout, result.stdout


def test_squidstats_overlay_with_intercept(tmp_path) -> None:
    # Transparent mode: the intercept override given last removes all published
    # ports; SquidStats still shares Squid's (host) network and listens where told.
    (tmp_path / "squidstats.env").write_text("FIRST_PASSWORD=x\n")
    result = run(
        [
            "docker", "compose", "--project-directory", str(tmp_path),
            "-f", str(REPO_DIR / "docker-compose.yaml"),
            "-f", str(REPO_DIR / "docker-compose.squidstats.yaml"),
            "-f", str(REPO_DIR / "docker-compose.intercept.yaml"),
            "config",
        ],
        env={**os.environ, "SQUIDSTATS_LISTEN_HOST": "127.0.0.1"},
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert "network_mode: host" in result.stdout
    assert "network_mode: service:squid-container" in result.stdout
    assert "published:" not in result.stdout
    assert "LISTEN_HOST: 127.0.0.1" in result.stdout


def test_squidstats_local_files_ignored_by_git() -> None:
    ignored = run(["git", "-C", str(REPO_DIR), "check-ignore", "squidstats.env", "squidstats-data/squidstats.db"])
    assert ignored.returncode == 0, ignored.stdout + ignored.stderr
    assert run(["git", "-C", str(REPO_DIR), "check-ignore", "squidstats.env.example"]).returncode == 1


def test_test_override_valid(squid: Squid) -> None:
    result = squid.compose("config", "-q")
    assert result.returncode == 0, result.stderr
    assert (TESTS_DIR / "compose.test.yaml").exists()
