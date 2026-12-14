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


@pytest.mark.parametrize(
    ("setting", "option"),
    [
        ("SQUID_PORT", "squid_port"),
        ("SQUID_INTERCEPT_HTTP_PORT", "intercept_http_port"),
        ("SQUID_INTERCEPT_HTTPS_PORT", "intercept_https_port"),
    ],
)
@pytest.mark.parametrize("value", ["0", "65536", "013128", "abc"])
def test_invalid_port_exits_with_message(squid: Squid, setting: str, option: str, value: str) -> None:
    code, logs = squid.start_expect_exit("off", **{option: value})
    assert code == 1
    assert f"{setting} must be a port number 1-65535 (got '{value}')" in logs


@pytest.mark.parametrize(
    "ports",
    [
        {"squid_port": "13129"},
        {"squid_port": "13130"},
        {"intercept_http_port": "13130"},
    ],
)
def test_duplicate_ports_exit_with_message(squid: Squid, ports: dict[str, str]) -> None:
    code, logs = squid.start_expect_exit("off", **ports)
    assert code == 1
    assert "SQUID_PORT, SQUID_INTERCEPT_HTTP_PORT and SQUID_INTERCEPT_HTTPS_PORT must be different" in logs


@pytest.mark.parametrize("value", ["25:00", "7:00", "daily"])
def test_invalid_log_rotate_at_exits_with_message(squid: Squid, value: str) -> None:
    code, logs = squid.start_expect_exit("off", log_rotate_at=value)
    assert code == 1
    assert f"LOG_ROTATE_AT must be HH:MM (00:00-23:59) or 'off' (got '{value}')" in logs


@pytest.mark.parametrize("value", ["0", "1000", "07", "-1", "x"])
def test_invalid_log_rotate_keep_exits_with_message(squid: Squid, value: str) -> None:
    code, logs = squid.start_expect_exit("off", log_rotate_keep=value)
    assert code == 1
    assert f"LOG_ROTATE_KEEP must be a number 1-999 (got '{value}')" in logs
