"""Static checks: script syntax and Compose file validity."""

from __future__ import annotations

import json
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
    ["generate-ca.sh", "generate-crl.sh", "iptables-intercept.example.sh", "iptables-policy-route.example.sh", *RUN_SCRIPTS],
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


# Squid settings that docker-compose.yaml reads from .env.
SQUID_SETTINGS = {
    "SQUID_IMAGE", "TIMEZONE", "SSL_BUMP_MODE", "LOG_ROTATE_AT", "LOG_ROTATE_KEEP", "SQUID_PORT",
    "SQUID_INTERCEPT_HTTP_PORT", "SQUID_INTERCEPT_HTTPS_PORT", "SQUID_DATA_DIR", "SQUID_LOGS_DIR",
}  # fmt: skip


def _squid_config(env_file: str) -> str:
    # Shell values take precedence over the env file: leave them out.
    env = {k: v for k, v in os.environ.items() if k not in SQUID_SETTINGS}
    result = run(
        [
            "docker", "compose", "--env-file", env_file,
            "-f", str(REPO_DIR / "docker-compose.yaml"),
            "config",
        ],
        env=env,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_compose_defaults_without_env() -> None:
    # Squid alone runs without .env; the defaults match .env.template.
    config = _squid_config(os.devnull)
    assert "image: call518/squid-openssl:7.7" in config
    assert "TZ: Asia/Seoul" in config
    assert 'SSL_BUMP_MODE: "off"' in config
    assert 'LOG_ROTATE_AT: "00:00"' in config
    assert 'LOG_ROTATE_KEEP: "14"' in config
    assert 'published: "13128"' in config and "target: 13128" in config
    assert 'SQUID_PORT: "13128"' in config
    assert 'SQUID_INTERCEPT_HTTP_PORT: "13129"' in config
    assert 'SQUID_INTERCEPT_HTTPS_PORT: "13130"' in config
    assert f"source: {REPO_DIR / 'data'}\n        target: /var/spool/squid" in config
    assert f"source: {REPO_DIR / 'logs'}\n        target: /var/log/squid" in config
    assert config == _squid_config(str(REPO_DIR / ".env.template"))


def test_compose_reads_settings_from_env_file(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "SQUID_IMAGE=example/squid:1.0\nTIMEZONE=UTC\nSSL_BUMP_MODE=bump\n"
        "LOG_ROTATE_AT=03:30\nLOG_ROTATE_KEEP=30\nSQUID_PORT=23128\n"
        "SQUID_INTERCEPT_HTTP_PORT=23129\nSQUID_INTERCEPT_HTTPS_PORT=23130\n"
        "SQUID_DATA_DIR=/mnt/cache/squid\nSQUID_LOGS_DIR=/mnt/logs/squid\n"
    )
    config = _squid_config(str(env_file))
    assert "image: example/squid:1.0" in config
    assert "TZ: UTC" in config
    assert "SSL_BUMP_MODE: bump" in config
    assert 'LOG_ROTATE_AT: "03:30"' in config
    assert 'LOG_ROTATE_KEEP: "30"' in config
    # Same port on the host and in the container; entrypoint.sh gets it too.
    assert 'published: "23128"' in config and "target: 23128" in config
    assert 'SQUID_PORT: "23128"' in config
    assert 'SQUID_INTERCEPT_HTTP_PORT: "23129"' in config
    assert 'SQUID_INTERCEPT_HTTPS_PORT: "23130"' in config
    assert "source: /mnt/cache/squid\n        target: /var/spool/squid" in config
    assert "source: /mnt/logs/squid\n        target: /var/log/squid" in config


@pytest.mark.parametrize("setting", ["SQUID_DATA_DIR", "SQUID_LOGS_DIR"])
def test_compose_dirs_reject_volume_names(tmp_path, setting: str) -> None:
    # Host paths only: a name is a named volume, and none is declared.
    env_file = tmp_path / ".env"
    env_file.write_text(f"{setting}=squid-data\n")
    env = {k: v for k, v in os.environ.items() if k not in SQUID_SETTINGS}
    result = run(
        [
            "docker", "compose", "--env-file", str(env_file),
            "-f", str(REPO_DIR / "docker-compose.yaml"),
            "config", "-q",
        ],
        env=env,
    )  # fmt: skip
    assert result.returncode != 0
    assert "refers to undefined volume squid-data" in result.stderr, result.stderr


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
    assert "LISTEN_PORT: \"5000\"" in result.stdout, result.stdout
    # The panel shares Squid's network: its own EXPOSE would have no effect.
    assert "EXPOSE" not in result.stdout, result.stdout


def test_squidstats_overlay_reads_panel_settings(tmp_path) -> None:
    (tmp_path / "squidstats.env").write_text("FIRST_PASSWORD=x\n")
    settings = {"SQUIDSTATS_PORT": "25000", "SQUIDSTATS_PUBLISH_HOST": "0.0.0.0", "SQUIDSTATS_DATA_DIR": "/mnt/squidstats"}
    result = run(
        [
            "docker", "compose", "--project-directory", str(tmp_path),
            "-f", str(REPO_DIR / "docker-compose.yaml"),
            "-f", str(REPO_DIR / "docker-compose.squidstats.yaml"),
            "config", "--format", "json",
        ],
        env={**os.environ, "SQUIDSTATS_VERSION": SQUIDSTATS_VERSION, **settings},
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    services = json.loads(result.stdout)["services"]
    # Published on the chosen address, same port number inside, where the panel listens.
    panel = [p for p in services["squid-container"]["ports"] if p["target"] == 25000]
    assert panel == [{"mode": "ingress", "host_ip": "0.0.0.0", "target": 25000, "published": "25000", "protocol": "tcp"}], panel
    assert services["squidstats"]["environment"]["LISTEN_PORT"] == "25000"
    sources = {v["target"]: v["source"] for v in services["squidstats"]["volumes"]}
    assert sources["/opt/SquidStats"] == "/mnt/squidstats", sources


def test_squidstats_overlay_follows_squid_settings(tmp_path) -> None:
    # The panel reads the logs from the same host directory that Squid writes,
    # and reaches the cache manager on the same SQUID_PORT that Squid listens on.
    (tmp_path / "squidstats.env").write_text("FIRST_PASSWORD=x\n")
    result = run(
        [
            "docker", "compose", "--project-directory", str(tmp_path),
            "-f", str(REPO_DIR / "docker-compose.yaml"),
            "-f", str(REPO_DIR / "docker-compose.squidstats.yaml"),
            "config", "--format", "json",
        ],
        env={**os.environ, "SQUIDSTATS_VERSION": SQUIDSTATS_VERSION, "SQUID_LOGS_DIR": "/mnt/logs/squid", "SQUID_PORT": "23128"},
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    services = json.loads(result.stdout)["services"]
    for name in ("squid-container", "squidstats"):
        sources = {v["target"]: v["source"] for v in services[name]["volumes"]}
        assert sources["/var/log/squid"] == "/mnt/logs/squid", (name, sources)
    assert services["squid-container"]["environment"]["SQUID_PORT"] == "23128"
    assert services["squidstats"]["environment"]["SQUID_PORT"] == "23128"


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


def test_ca_and_crl_files_ignored_by_git() -> None:
    local = [f"certs/{name}" for name in ("squid-ca.crt", "squid-ca.key", "squid-ca.crl", "crlnumber", "index.txt", "ca.sha256")]
    ignored = run(["git", "-C", str(REPO_DIR), "check-ignore", "--no-index", *local])
    assert ignored.stdout.split() == local, ignored.stdout + ignored.stderr


def test_test_override_valid(squid: Squid) -> None:
    result = squid.compose("config", "-q")
    assert result.returncode == 0, result.stderr
    assert (TESTS_DIR / "compose.test.yaml").exists()
