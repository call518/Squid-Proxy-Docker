"""entrypoint.sh refuses invalid configurations with a clear message."""

from __future__ import annotations

import pytest

from helpers import Squid


def test_invalid_mode_exits_with_message(squid: Squid) -> None:
    code, logs = squid.start_expect_exit("on")
    assert code == 1
    assert "SSL_BUMP_MODE must be 'off', 'splice' or 'bump'" in logs


def test_bump_without_ca_exits_with_message(squid: Squid) -> None:
    code, logs = squid.start_expect_exit("bump")  # default certs dir is empty
    assert code == 1
    assert "squid-ca.crt not found" in logs


@pytest.mark.parametrize("value", ["25:00", "7:00", "daily"])
def test_invalid_log_rotate_at_exits_with_message(squid: Squid, value: str) -> None:
    code, logs = squid.start_expect_exit("off", log_rotate_at=value)
    assert code == 1
    assert f"LOG_ROTATE_AT must be HH:MM (00:00-23:59) or 'off' (got '{value}')" in logs
