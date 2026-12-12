"""Optional SquidStats panel (docker-compose.squidstats.yaml) with the real Squid service.

Marked "squidstats": the first run builds the image from GitHub (about
2 minutes). SquidStats shares the Squid container's network, so it reaches
the cache manager as 127.0.0.1:13128, while other clients are still denied.
The panel listens on SQUIDSTATS_PORT (default 5000).
"""

from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Iterator

import pytest

from helpers import REPO_DIR, SQUIDSTATS_VERSION, TESTS_DIR, Squid, client, run

pytestmark = pytest.mark.squidstats

FILES = [
    REPO_DIR / "docker-compose.yaml",
    REPO_DIR / "docker-compose.squidstats.yaml",
    TESTS_DIR / "compose.test.yaml",
    TESTS_DIR / "compose.squidstats.test.yaml",
]


def compose(squid: Squid, *args: str) -> subprocess.CompletedProcess[str]:
    files = [arg for path in FILES for arg in ("-f", str(path))]
    env = {**os.environ, "SQUIDSTATS_VERSION": SQUIDSTATS_VERSION, **squid.env}
    return run(["docker", "compose", "-p", squid.project, "--env-file", os.devnull, *files, *args], env=env)


@pytest.fixture(scope="module")
def stats(squid: Squid, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Squid]:
    tmp = tmp_path_factory.mktemp("squidstats")
    env_file = tmp / "squidstats.env"
    env_file.write_text("FIRST_PASSWORD=test-password\nSECRET_KEY=test-key\nJWT_SECRET_KEY=test-key\n")
    (tmp / "data").mkdir()
    squid.configure("off")
    squid.env |= {"SQT_SQUIDSTATS_ENV": str(env_file), "SQT_SQUIDSTATS_DATA": str(tmp / "data")}

    result = compose(squid, "up", "-d", "--build", "--force-recreate")
    assert result.returncode == 0, result.stderr
    try:
        wait_until_ready(squid)
        yield squid
    finally:
        compose(squid, "down", "--remove-orphans")


def panel_logs(squid: Squid) -> str:
    result = compose(squid, "logs", "squidstats")
    return result.stdout + result.stderr


def panel_port(squid: Squid) -> str:
    return squid.env.get("SQUIDSTATS_PORT", "5000")


def panel_code(squid: Squid) -> str:
    # From inside the shared network namespace, as the published port does.
    script = f"curl -s -o /dev/null -w '%{{http_code}}' http://127.0.0.1:{panel_port(squid)}/"
    return client(script, network=f"container:{squid.cid}").strip()


def wait_until_ready(squid: Squid) -> None:
    for _ in range(90):
        if "local=0.0.0.0:13130" in squid.logs() and panel_code(squid) in ("200", "302"):
            return
        time.sleep(1)
    raise AssertionError(f"not ready:\n{squid.logs()[-2000:]}\n{panel_logs(squid)[-3000:]}")


def test_panel_answers(stats: Squid) -> None:
    assert panel_code(stats) in ("200", "302")


def test_reads_cache_manager_and_log(stats: Squid) -> None:
    # A proxied request puts a line in access.log for the panel's log reader.
    assert client("curl_code -x $PROXY $URL_HTTP", network=stats.network).strip() == "200 rc=0"
    time.sleep(5)
    # SquidStats' own requests to the cache manager (its User-Agent): allowed.
    mgr = [line for line in stats.access_log() if "squid-internal-mgr" in line and '"SquidStats/' in line]
    assert mgr, f"no cache manager requests from SquidStats\n{panel_logs(stats)[-3000:]}"
    assert not any("TCP_DENIED" in line for line in mgr), mgr
    errors = [line for line in panel_logs(stats).splitlines() if "| ERROR" in line]
    assert not errors, errors


def test_cache_manager_still_closed_to_other_clients(stats: Squid) -> None:
    out = client(f"curl_code http://{stats.ip()}:13128/squid-internal-mgr/info", network=stats.network)
    assert out.strip() == "403 rc=0", out


def test_pdf_reports_can_be_rendered(stats: Squid) -> None:
    # The release's image lacks WeasyPrint's libraries; ours adds them.
    script = (
        "from weasyprint import HTML; "
        "pdf = HTML(string='<h1>SquidStats</h1>').write_pdf(); "
        "print(pdf[:5].decode(), len(pdf))"
    )
    result = compose(stats, "exec", "-T", "squidstats", "python", "-c", script)
    assert result.returncode == 0, result.stderr
    magic, size = result.stdout.split()
    assert magic == "%PDF-" and int(size) > 500, result.stdout


def test_listen_host_limits_who_reaches_the_panel(stats: Squid) -> None:
    # Bridge mode default (0.0.0.0): reachable on the container's address too.
    other = f"curl -s -o /dev/null -w '%{{http_code}}' http://{stats.ip()}:5000/; echo \" rc=$?\""
    assert client(other, network=stats.network).split()[0] in ("200", "302")

    # SQUIDSTATS_LISTEN_HOST=127.0.0.1 (for transparent mode): only from the
    # shared network namespace, as the host's loopback would be.
    stats.env["SQUIDSTATS_LISTEN_HOST"] = "127.0.0.1"
    try:
        result = compose(stats, "up", "-d", "--force-recreate", "--no-deps", "squidstats")
        assert result.returncode == 0, result.stderr
        wait_until_ready(stats)
        assert client(other, network=stats.network).strip() == "000 rc=7"
    finally:
        del stats.env["SQUIDSTATS_LISTEN_HOST"]


def test_panel_port_from_env(stats: Squid) -> None:
    # SQUIDSTATS_PORT moves the panel; the default port is then closed.
    stats.env["SQUIDSTATS_PORT"] = "25000"
    try:
        result = compose(stats, "up", "-d", "--force-recreate", "--no-deps", "squidstats")
        assert result.returncode == 0, result.stderr
        wait_until_ready(stats)  # on 25000
        default = "curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:5000/; echo \" rc=$?\""
        assert client(default, network=f"container:{stats.cid}").strip() == "000 rc=7"
    finally:
        del stats.env["SQUIDSTATS_PORT"]
        compose(stats, "up", "-d", "--force-recreate", "--no-deps", "squidstats")
