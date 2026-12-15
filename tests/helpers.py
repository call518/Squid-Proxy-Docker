"""Helpers for the integration tests: Docker commands, the Squid stack, clients.

Every test talks to real containers. Isolation: a dedicated Compose project and
network, temporary data/logs/CA/lists, no published host ports and no host
settings changes. The repository's certs/, data/ and logs/ are never used.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
TESTS_DIR = REPO_DIR / "tests"

SERVICE = "squid-container"
PROXY_HOST = SERVICE
# Tests run with the default ports (13128, 13129, 13130) unless a test sets others.
PROXY = f"http://{PROXY_HOST}:13128"
CLIENT_IMAGE = "squid-proxy-test-client"
# Compose project of the test stack: one name, so leftovers are easy to spot.
# Two test sessions must not run at the same time.
TEST_PROJECT = "test-squid-proxy-docker"

URL_HTTP = "http://deb.debian.org/debian/README"
URL_HTTPS = "https://cdn.jsdelivr.net/npm/jquery@3.7.1/dist/jquery.min.js"
URL_BAD_CERT = "https://expired.badssl.com/"
SQUID_CA_CN = "Squid Proxy Local CA"
# The SquidStats release in .env.template (tests do not read the local .env).
SQUIDSTATS_VERSION = re.search(
    r"^SQUIDSTATS_VERSION=(\S+)$", (REPO_DIR / ".env.template").read_text(), re.MULTILINE
).group(1)

# Bash functions available to every client script.
CLIENT_PRELUDE = r"""
curl_code() { curl -s -o /dev/null -m 20 -w "%{http_code}" "$@"; echo " rc=$?"; }
curl_issuer() {
    curl -sv -o /dev/null -m 20 "$@" 2>&1 | grep -m1 -oE "issuer: .*" || echo "issuer: none"
}
"""


def run(
    args: list[str], *, env: dict[str, str] | None = None, timeout: int = 900
) -> subprocess.CompletedProcess[str]:
    """Run a command and capture its output as text; never raises on exit code."""
    return subprocess.run(
        args, capture_output=True, text=True, env=env, timeout=timeout, check=False
    )


def build_client_image() -> None:
    """Build the curl/iptables test client image (cached by Docker after the first run)."""
    result = run(["docker", "build", "-q", "-t", CLIENT_IMAGE, str(TESTS_DIR / "client")])
    if result.returncode != 0:
        raise RuntimeError(f"building {CLIENT_IMAGE} failed:\n{result.stderr}")


def lines(text: str) -> list[str]:
    """Non-empty lines of a command output."""
    return [line for line in text.splitlines() if line.strip()]


def results_for(log_lines: list[str], text: str) -> list[str]:
    """Cache result field (last column) of access_custom.log lines containing text."""
    return [line.split()[-1] for line in log_lines if text in line]


@dataclass
class Squid:
    """The real docker-compose service, layered with tests/compose.test.yaml."""

    project: str
    network: str
    tmp: Path
    env: dict[str, str] = field(default_factory=dict)
    starts: int = 0

    def compose(self, *args: str) -> subprocess.CompletedProcess[str]:
        return run(
            [
                # --env-file: not the local .env, so its settings do not change the tests.
                "docker", "compose", "-p", self.project, "--env-file", os.devnull,
                "-f", str(REPO_DIR / "docker-compose.yaml"),
                "-f", str(TESTS_DIR / "compose.test.yaml"),
                *args,
            ],
            env={**os.environ, **self.env},
        )  # fmt: skip

    def configure(
        self,
        mode: str,
        *,
        certs: Path | None = None,
        squid_conf: Path | None = None,
        bump_list: Path | None = None,
        splice_list: Path | None = None,
        log_rotate_at: str = "00:00",
        log_rotate_keep: str = "14",
        squid_port: str = "13128",
        intercept_http_port: str = "13129",
        intercept_https_port: str = "13130",
    ) -> None:
        """Set the SQT_* variables; unspecified ones fall back to the defaults.

        Each configuration gets an empty cache directory, so cache results do
        not depend on what earlier tests requested.
        """
        self.starts += 1
        data = self.tmp / f"data-{self.starts}"
        data.mkdir()
        self.env = {
            "SQT_MODE": mode,
            "SQT_NET": self.network,
            "SQT_TMP": str(self.tmp),
            "SQT_DATA": str(data),
            "SQT_CERTS": str(certs or self.tmp / "empty-certs"),
            "SQT_SQUID_CONF": str(squid_conf or REPO_DIR / "squid.conf.template"),
            "SQT_BUMP_LIST": str(bump_list or self.tmp / "bump.list"),
            "SQT_SPLICE_LIST": str(splice_list or self.tmp / "splice.list"),
            "SQT_LOG_ROTATE_AT": log_rotate_at,
            "SQT_LOG_ROTATE_KEEP": log_rotate_keep,
            "SQT_SQUID_PORT": squid_port,
            "SQT_INTERCEPT_HTTP_PORT": intercept_http_port,
            "SQT_INTERCEPT_HTTPS_PORT": intercept_https_port,
        }

    def _up(self) -> None:
        result = self.compose("up", "-d", "--force-recreate")
        if result.returncode != 0:
            raise RuntimeError(f"docker compose up failed:\n{result.stderr}")

    def start(self, mode: str, **kwargs: Path | str | None) -> None:
        """(Re)create the container and wait until all three ports listen."""
        self.configure(mode, **kwargs)
        self._up()
        ready = f"local=0.0.0.0:{self.env['SQT_INTERCEPT_HTTPS_PORT']}"
        for _ in range(60):
            if ready in self.logs():
                return
            if not self.running():
                raise RuntimeError(f"squid exited during start:\n{self.logs()}")
            time.sleep(0.5)
        raise RuntimeError(f"squid did not become ready:\n{self.logs()}")

    def start_expect_exit(self, mode: str, **kwargs: Path | str | None) -> tuple[int, str]:
        """Start a configuration that must fail; return (exit code, logs)."""
        self.configure(mode, **kwargs)
        self._up()
        for _ in range(30):
            if not self.running():
                break
            time.sleep(0.5)
        code = run(["docker", "inspect", "-f", "{{.State.ExitCode}}", self.cid]).stdout
        return int(code.strip()), self.logs()

    @property
    def cid(self) -> str:
        return self.compose("ps", "-aq", SERVICE).stdout.strip()

    def running(self) -> bool:
        state = run(["docker", "inspect", "-f", "{{.State.Running}}", self.cid]).stdout
        return state.strip() == "true"

    def ip(self) -> str:
        template = f'{{{{(index .NetworkSettings.Networks "{self.network}").IPAddress}}}}'
        return run(["docker", "inspect", "-f", template, self.cid]).stdout.strip()

    def logs(self) -> str:
        result = run(["docker", "logs", self.cid])
        return result.stdout + result.stderr

    def exec(self, *args: str) -> subprocess.CompletedProcess[str]:
        return run(["docker", "exec", self.cid, *args])

    def reconfigure(self) -> None:
        result = self.exec("squid-openssl", "-k", "reconfigure")
        if result.returncode != 0:
            raise RuntimeError(f"squid -k reconfigure failed:\n{result.stderr}")
        time.sleep(2)

    def access_log(self, name: str = "access_custom.log") -> list[str]:
        """Current lines of a log in /var/log/squid (written by a daemon helper with a
        short delay). Default: access_custom.log (custom_logformat)."""
        time.sleep(1.5)
        return lines(self.exec("cat", f"/var/log/squid/{name}").stdout)

    def log_mark(self) -> int:
        return len(self.access_log())

    def log_since(self, mark: int) -> list[str]:
        return self.access_log()[mark:]

    def down(self) -> None:
        self.compose("down", "--remove-orphans")


def client(
    script: str,
    *,
    network: str,
    ca_crt: Path | None = None,
    extra: list[str] | None = None,
) -> str:
    """Run a bash script in the test client image and return its stdout.

    The test CA (if given) is mounted at /ca/squid-ca.crt, and PROXY, URL_HTTP
    and URL_HTTPS are set. ``network`` may be ``container:<id>``.
    """
    args = [
        "docker", "run", "--rm", "--network", network,
        "-v", f"{ca_crt or '/dev/null'}:/ca/squid-ca.crt:ro",
        "-e", f"PROXY={PROXY}", "-e", f"URL_HTTP={URL_HTTP}", "-e", f"URL_HTTPS={URL_HTTPS}",
        *(extra or []),
        CLIENT_IMAGE, "bash", "-c", CLIENT_PRELUDE + script,
    ]  # fmt: skip
    return run(args).stdout


def run_rules(network: str, env: str = "", env_file: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run iptables-intercept.example.sh with LAN_IF=eth0 (plus env) in a network namespace.

    The script sits at /ipt.sh, so it reads /.env: env_file if given, else none
    (the defaults). On success, the nat PREROUTING and OUTPUT rules follow its output.
    """
    return run(
        [
            "docker", "run", "--rm", "--network", network, "--cap-add", "NET_ADMIN",
            "-v", f"{REPO_DIR / 'iptables-intercept.example.sh'}:/ipt.sh:ro",
            *(["-v", f"{env_file}:/.env:ro"] if env_file else []),
            CLIENT_IMAGE, "bash", "-c",
            f"LAN_IF=eth0 {env} /ipt.sh && iptables -t nat -S PREROUTING && iptables -t nat -S OUTPUT",
        ]
    )  # fmt: skip


def apply_rules(network: str, env: str = "", env_file: Path | None = None) -> str:
    """run_rules(), which must succeed; returns its output (ports line and rules)."""
    result = run_rules(network, env, env_file)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def is_squid_issuer(issuer_line: str) -> bool:
    """True if a curl 'issuer:' line names the local Squid CA."""
    return re.search(re.escape(SQUID_CA_CN), issuer_line) is not None
