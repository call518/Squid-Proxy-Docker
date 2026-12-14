"""Log rotation: logrotate run by cron at LOG_ROTATE_AT and at start (entrypoint.sh).

Requests are tagged with a unique User-Agent (logged by custom_logformat in
access_custom.log), so each test finds its own entries in the shared test log
directory. logrotate rotates once per calendar day; the tests write its state
file with yesterday's date to stand in for a day change.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from helpers import REPO_DIR, SERVICE, Squid, client

LOG = "/var/log/squid/access_custom.log"
STANDARD_LOG = "/var/log/squid/access.log"
CACHE_LOG = "/var/log/squid/cache.log"
STATE = "/var/log/squid/.logrotate.status"
LOGROTATE = ["logrotate", "-s", STATE, "/etc/squid/logrotate.conf"]
ROTATED = "Rotated logs"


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


def set_rotated_yesterday(squid: Squid) -> None:
    """Write the logrotate state as if all logs were last rotated yesterday."""
    yesterday = datetime.now(container_tz(squid)) - timedelta(days=1)
    stamp = f"{yesterday.year}-{yesterday.month}-{yesterday.day}-0:0:0"
    entries = "".join(f'"{path}" {stamp}\n' for path in (STANDARD_LOG, LOG, CACHE_LOG))
    (squid.tmp / "logs" / ".logrotate.status").write_text(
        f"logrotate state -- version 2\n{entries}"
    )


def assert_reopened(squid: Squid, old: str) -> None:
    """old is in access_custom.log.0; Squid writes new requests to a new file."""
    wait_for(lambda: old in read(squid, f"{LOG}.0"), 10, "access_custom.log.0")
    assert squid.exec("test", "-s", f"{STANDARD_LOG}.0").returncode == 0
    assert squid.exec("test", "-s", f"{CACHE_LOG}.0").returncode == 0
    new = tagged_request(squid)
    wait_for(lambda: new in read(squid, LOG), 10, "request in the new access_custom.log")
    assert old not in read(squid, LOG)
    assert new not in read(squid, f"{LOG}.0")


def test_forced_rotation_reopens_logs(squid: Squid) -> None:
    squid.start("off")
    assert "Log rotation: daily at 00:00, keeping 14 old files" in squid.logs()
    # The squid package's own logrotate fragment would conflict.
    assert squid.exec("test", "-e", "/etc/logrotate.d/squid").returncode != 0
    old = tagged_request(squid)
    wait_for(lambda: old in read(squid, LOG), 10, "request in access_custom.log")

    # Squid runs with -N (foreground); postrotate's -k rotate must still find it.
    result = squid.exec(*LOGROTATE[:1], "-f", *LOGROTATE[1:])
    assert result.returncode == 0, result.stderr
    assert ROTATED in result.stdout
    assert_reopened(squid, old)


def test_rotation_at_start_catches_up_once(squid: Squid) -> None:
    squid.configure("off")
    set_rotated_yesterday(squid)
    squid.start("off")
    assert squid.logs().count(ROTATED) == 1, squid.logs()
    assert squid.exec("test", "-e", f"{LOG}.0").returncode == 0

    # Already rotated today: another run does nothing.
    result = squid.exec(*LOGROTATE)
    assert result.returncode == 0, result.stderr
    assert ROTATED not in result.stdout


def test_daily_rotation_at_configured_time(squid: Squid) -> None:
    squid.configure("off")  # sets the SQT_* variables that compose config needs
    now = datetime.now(container_tz(squid))
    at = (now + timedelta(seconds=90)).replace(second=0, microsecond=0)  # 30-90 s ahead
    hhmm = at.strftime("%H:%M")
    squid.start("off", log_rotate_at=hhmm)
    assert f"Log rotation: daily at {hhmm}" in squid.logs()
    rotated_at_start = squid.logs().count(ROTATED)

    old = tagged_request(squid)
    wait_for(lambda: old in read(squid, LOG), 10, "request in access_custom.log")
    set_rotated_yesterday(squid)  # the day changes before LOG_ROTATE_AT
    assert squid.logs().count(ROTATED) == rotated_at_start  # not before the time

    wait_for(
        lambda: old in read(squid, f"{LOG}.0"),
        (at - datetime.now(at.tzinfo)).total_seconds() + 60,
        f"rotation at {hhmm}",
    )
    assert datetime.now(at.tzinfo) >= at
    wait_for(lambda: squid.logs().count(ROTATED) == rotated_at_start + 1, 10, "cron output")
    assert "error:" not in squid.logs()  # logrotate's error prefix
    assert_reopened(squid, old)


def test_keeps_log_rotate_keep_old_files(squid: Squid) -> None:
    squid.start("off", log_rotate_keep="3")
    for _ in range(5):
        result = squid.exec(*LOGROTATE[:1], "-f", *LOGROTATE[1:])
        assert result.returncode == 0, result.stderr
    for n in range(3):
        assert squid.exec("test", "-e", f"{STANDARD_LOG}.{n}").returncode == 0
    assert squid.exec("test", "-e", f"{STANDARD_LOG}.3").returncode != 0


def test_schedule_off_starts_no_rotation(squid: Squid) -> None:
    squid.start("off", log_rotate_at="off")
    assert "Log rotation: off" in squid.logs()
    assert squid.exec("test", "-e", "/etc/cron.d/squid-logrotate").returncode != 0
    assert squid.exec("pgrep", "-x", "cron").returncode != 0


@pytest.fixture
def squid_conf_rotate_14(tmp_path: Path) -> Path:
    conf = tmp_path / "squid.conf"
    text = (REPO_DIR / "squid.conf.template").read_text()
    assert "\nlogfile_rotate 0\n" in text
    conf.write_text(text.replace("\nlogfile_rotate 0\n", "\nlogfile_rotate 14\n"))
    return conf


def test_squid_conf_must_not_rotate_itself(squid: Squid, squid_conf_rotate_14: Path) -> None:
    code, logs = squid.start_expect_exit("off", squid_conf=squid_conf_rotate_14)
    assert code == 1
    assert "LOG_ROTATE_AT needs 'logfile_rotate 0' in squid.conf" in logs
    # Without the schedule, Squid's own logfile_rotate is the user's choice.
    squid.start("off", squid_conf=squid_conf_rotate_14, log_rotate_at="off")
