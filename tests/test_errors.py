"""entrypoint.sh refuses invalid configurations with a clear message."""

from __future__ import annotations

from helpers import Squid


def test_invalid_mode_exits_with_message(squid: Squid) -> None:
    code, logs = squid.start_expect_exit("on")
    assert code == 1
    assert "SSL_BUMP_MODE must be 'off', 'splice' or 'bump'" in logs


def test_bump_without_ca_exits_with_message(squid: Squid) -> None:
    code, logs = squid.start_expect_exit("bump")  # default certs dir is empty
    assert code == 1
    assert "squid-ca.crt not found" in logs
