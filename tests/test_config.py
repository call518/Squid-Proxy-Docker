"""Static checks: script syntax and Compose file validity."""

from __future__ import annotations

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


def test_test_override_valid(squid: Squid) -> None:
    result = squid.compose("config", "-q")
    assert result.returncode == 0, result.stderr
    assert (TESTS_DIR / "compose.test.yaml").exists()
