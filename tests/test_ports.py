"""Non-standard ports: denied by default, allowed by the commented squid.conf.template samples."""

from __future__ import annotations

import re
from pathlib import Path

from helpers import REPO_DIR, Squid, client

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
