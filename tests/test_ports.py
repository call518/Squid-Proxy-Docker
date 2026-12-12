"""Ports: SQUID_PORT, and non-standard destination ports (denied by default, allowed by the commented samples)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from helpers import PROXY_HOST, REPO_DIR, Squid, client, lines

REQUEST_8443 = "curl -s -o /dev/null -m 10 -x $PROXY https://example.com:8443/"


def _connect_8443(log_lines: list[str]) -> list[str]:
    return [line for line in log_lines if "CONNECT example.com:8443" in line]


def test_port_8443_denied_by_default(squid: Squid) -> None:
    squid.start("off")
    mark = squid.log_mark()
    client(REQUEST_8443, network=squid.network)
    entries = _connect_8443(squid.log_since(mark))
    assert entries and all("TCP_DENIED" in line for line in entries), entries


def test_port_8443_allowed_once_sample_uncommented(squid: Squid, workspace: Path) -> None:
    text = (REPO_DIR / "squid.conf.template").read_text()
    conf_text, count = re.subn(r"(?m)^#(acl (SSL|Safe)_ports port 8443)$", r"\1", text)
    assert count == 2, "expected the two 8443 sample lines in squid.conf.template"
    conf = workspace / "squid-8443.conf"
    conf.write_text(conf_text)
    squid.start("off", squid_conf=conf)
    mark = squid.log_mark()
    client(REQUEST_8443, network=squid.network)
    entries = _connect_8443(squid.log_since(mark))
    assert entries and not any("TCP_DENIED" in line for line in entries), entries


@pytest.mark.parametrize("mode", ["off", "bump"])
def test_squid_port_from_env(squid: Squid, certs: Path, ca_crt: Path, mode: str) -> None:
    # SQUID_PORT moves the explicit proxy port; the default port is then closed.
    squid.start(mode, certs=certs, squid_port="23128")
    assert "local=0.0.0.0:23128" in squid.logs()
    out = lines(
        client(
            f"curl_code --cacert /ca/squid-ca.crt -x http://{PROXY_HOST}:23128 $URL_HTTPS\n"
            f"curl_code -x http://{PROXY_HOST}:13128 $URL_HTTP",
            network=squid.network,
            ca_crt=ca_crt,
        )
    )
    assert out == ["200 rc=0", "000 rc=7"], out  # rc=7: connection refused
