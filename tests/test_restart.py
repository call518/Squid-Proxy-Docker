"""Restart of the same container after Squid was killed (entrypoint.sh).

A Windows reboot, a Docker Desktop restart or "docker restart" can stop Squid
without a clean shutdown, so /run/squid.pid stays in the container. Restart
reuses that filesystem; the stale file must not stop Squid from starting.
"""

from __future__ import annotations

import time

from helpers import Squid, client, run

READY = "local=0.0.0.0:13130"


def test_starts_again_after_kill(squid: Squid) -> None:
    squid.start("off")
    assert squid.exec("test", "-s", "/run/squid.pid").returncode == 0

    assert run(["docker", "kill", squid.cid]).returncode == 0  # SIGKILL: no clean shutdown
    assert run(["docker", "start", squid.cid]).returncode == 0

    for _ in range(60):
        if squid.logs().count(READY) == 2:
            break
        time.sleep(0.5)
    logs = squid.logs()
    assert logs.count(READY) == 2 and squid.running(), logs
    assert "Squid is already running" not in logs, logs
    out = client("curl_code -x $PROXY $URL_HTTP", network=squid.network)
    assert out.strip() == "200 rc=0", out
