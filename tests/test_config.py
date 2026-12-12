"""Static checks: script syntax and Compose file validity."""

from __future__ import annotations

import os
import re

import pytest

from helpers import REPO_DIR, SQUIDSTATS_VERSION, TESTS_DIR, Squid, run


RUN_SCRIPTS = {
    "run-squid.sh": ["docker-compose.yaml"],
    "run-squid-and-squidstats.sh": ["docker-compose.yaml", "docker-compose.squidstats.yaml"],
    "run-squid-intercept.sh": ["docker-compose.yaml", "docker-compose.intercept.yaml"],
    "run-squid-intercept-and-squidstats.sh": [
        "docker-compose.yaml", "docker-compose.squidstats.yaml", "docker-compose.intercept.yaml",
    ],
}  # fmt: skip


@pytest.mark.parametrize(
    "script",
    ["generate-ca.sh", "iptables-intercept.example.sh", "iptables-policy-route.example.sh", *RUN_SCRIPTS],
)
def test_bash_syntax(script: str) -> None:
    result = run(["bash", "-n", str(REPO_DIR / script)])
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(("script", "files"), RUN_SCRIPTS.items())
def test_run_scripts_call_compose(tmp_path, script: str, files: list[str]) -> None:
    # A stand-in docker prints its directory, arguments and the listen address.
    fake = tmp_path / "docker"
    fake.write_text('#!/bin/sh\necho "$PWD|$*|${SQUIDSTATS_LISTEN_HOST-unset}"\n')
    fake.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k != "SQUIDSTATS_LISTEN_HOST"}
    env["PATH"] = f"{tmp_path}:{env['PATH']}"
    result = run(["bash", "-c", f'cd "{tmp_path}" && "{REPO_DIR / script}"'], env=env)  # from another directory
    assert result.returncode == 0, result.stderr
    cwd, args, listen = result.stdout.strip().split("|")
    assert cwd == str(REPO_DIR)
    expected = ["compose", *[arg for f in files for arg in ("-f", f)], "up", "-d", "--remove-orphans"]
    assert args.split() == expected
    intercept_with_panel = script == "run-squid-intercept-and-squidstats.sh"
    assert listen == ("127.0.0.1" if intercept_with_panel else "unset")
    assert (REPO_DIR / script).stat().st_mode & 0o111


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
        ],
        env={**os.environ, "SQUIDSTATS_VERSION": SQUIDSTATS_VERSION},
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert "network_mode: service:squid-container" in result.stdout
    # One setting names both the release that is built and the image tag.
    assert f"SquidStats.git#{SQUIDSTATS_VERSION}" in result.stdout, result.stdout
    assert f"image: squidstats:{SQUIDSTATS_VERSION}" in result.stdout, result.stdout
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
        env={**os.environ, "SQUIDSTATS_VERSION": SQUIDSTATS_VERSION, "SQUIDSTATS_LISTEN_HOST": "127.0.0.1"},
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert "network_mode: host" in result.stdout
    assert "network_mode: service:squid-container" in result.stdout
    assert "published:" not in result.stdout
    assert "LISTEN_HOST: 127.0.0.1" in result.stdout


def test_squidstats_overlay_stops_without_version(tmp_path) -> None:
    # No .env (and no SQUIDSTATS_VERSION): stop with a hint instead of guessing.
    (tmp_path / "squidstats.env").write_text("FIRST_PASSWORD=x\n")
    env = {k: v for k, v in os.environ.items() if k != "SQUIDSTATS_VERSION"}
    result = run(
        [
            "docker", "compose", "--project-directory", str(tmp_path),
            "-f", str(REPO_DIR / "docker-compose.yaml"),
            "-f", str(REPO_DIR / "docker-compose.squidstats.yaml"),
            "config", "-q",
        ],
        env=env,
    )  # fmt: skip
    assert result.returncode != 0
    assert "set SQUIDSTATS_VERSION in .env (cp .env.template .env)" in result.stderr, result.stderr


def test_local_files_ignored_by_git() -> None:
    local = [".env", "squidstats.env", "squidstats-data/squidstats.db"]
    ignored = run(["git", "-C", str(REPO_DIR), "check-ignore", *local])
    assert ignored.stdout.split() == local, ignored.stdout + ignored.stderr
    for template in (".env.template", "squidstats.env.example"):
        assert run(["git", "-C", str(REPO_DIR), "check-ignore", template]).returncode == 1, template


def test_test_override_valid(squid: Squid) -> None:
    result = squid.compose("config", "-q")
    assert result.returncode == 0, result.stderr
    assert (TESTS_DIR / "compose.test.yaml").exists()
