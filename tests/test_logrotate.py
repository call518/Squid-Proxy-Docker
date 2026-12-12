"""Log rotation: LOG_ROTATE_AT (entrypoint.sh) and logfile_rotate (squid.conf).

Requests are tagged with a unique User-Agent (logged by custom_logformat in
access_custom.log), so each test finds its own entries in the shared test log
directory.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from helpers import SERVICE, Squid, client

LOG = "/var/log/squid/access_custom.log"
STANDARD_LOG = "/var/log/squid/access.log"


def tagged_request(squid: Squid) -> str:
    """Send one proxied request with a unique User-Agent; return that tag."""
    tag = f"rot-{uuid.uuid4().hex[:8]}"
    out = client(f"curl_code -x $PROXY -A {tag} $URL_HTTP", network=squid.network)
    assert out.strip() == "200 rc=0", out
    return tag


def read(squid: Squid, path: str) -> str:
    return squid.exec("cat", path).stdout


def wait_for(condition, timeout: float, what: str) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(1)


def container_tz(squid: Squid) -> ZoneInfo:
    """TZ the service runs with (docker-compose.yaml), to compute its local time."""
    config = json.loads(squid.compose("config", "--format", "json").stdout)
    return ZoneInfo(config["services"][SERVICE]["environment"].get("TZ", "UTC"))


def test_manual_rotate_with_schedule_off(squid: Squid) -> None:
    squid.start("off", log_rotate_at="off")
    assert "Log rotation: off" in squid.logs()
    old = tagged_request(squid)
    wait_for(lambda: old in read(squid, LOG), 10, "request in access_custom.log")

    # Squid runs with -N (foreground); -k rotate must still find it.
    result = squid.exec("squid-openssl", "-k", "rotate")
    assert result.returncode == 0, result.stderr
    wait_for(lambda: old in read(squid, f"{LOG}.0"), 10, "access_custom.log.0")
    assert squid.exec("test", "-s", f"{STANDARD_LOG}.0").returncode == 0
    assert squid.exec("test", "-s", "/var/log/squid/cache.log.0").returncode == 0

    new = tagged_request(squid)
    wait_for(lambda: new in read(squid, LOG), 10, "request in the new access_custom.log")
    assert old not in read(squid, LOG)
    assert new not in read(squid, f"{LOG}.0")


def test_daily_rotation_at_configured_time(squid: Squid) -> None:
    squid.configure("off")  # sets the SQT_* variables that compose config needs
    now = datetime.now(container_tz(squid))
    at = (now + timedelta(seconds=90)).replace(second=0, microsecond=0)  # 30-90 s ahead
    hhmm = at.strftime("%H:%M")
    squid.start("off", log_rotate_at=hhmm)
    assert f"Log rotation: daily at {hhmm}" in squid.logs()

    old = tagged_request(squid)
    wait_for(lambda: old in read(squid, LOG), 10, "request in access_custom.log")
    assert "Rotating logs" not in squid.logs()  # not before the configured time

    wait_for(
        lambda: old in read(squid, f"{LOG}.0"),
        (at - datetime.now(at.tzinfo)).total_seconds() + 30,
        f"rotation at {hhmm}",
    )
    assert datetime.now(at.tzinfo) >= at
    logs = squid.logs()
    assert logs.count("Rotating logs") == 1, logs
    assert "WARNING: squid -k rotate failed" not in logs

    new = tagged_request(squid)
    wait_for(lambda: new in read(squid, LOG), 10, "request in the new access_custom.log")
    time.sleep(5)
    assert squid.logs().count("Rotating logs") == 1  # next run is tomorrow
