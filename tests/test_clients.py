"""README client instructions (CA trust and proxy settings) in real client images.

Runs in bump mode, so every client must trust the test CA. Each check first
confirms the failure without the README step, then success with it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import PROXY, PROXY_HOST, TESTS_DIR, URL_HTTPS, Squid, client, lines, run

pytestmark = pytest.mark.clients


@pytest.fixture(scope="module")
def bump(squid: Squid, certs: Path) -> Squid:
    squid.start("bump", certs=certs)
    return squid


def _run_in(image: str, script: str, bump: Squid, ca_crt: Path, *extra: str) -> list[str]:
    args = [
        "docker", "run", "--rm", "--network", bump.network,
        "-v", f"{ca_crt}:/tmp/squid-ca.crt:ro",
        "-e", f"PROXY_HOST={PROXY_HOST}", "-e", f"TARGET_URL={URL_HTTPS}",
        *extra, image, "bash", "-c", script,
    ]  # fmt: skip
    result = run(args)
    return lines(result.stdout + result.stderr)


def test_ubuntu_apt_and_update_ca_certificates(bump: Squid, ca_crt: Path) -> None:
    out = lines(
        client(
            r"""printf 'Acquire::http::Proxy "%s";\nAcquire::https::Proxy "%s";\n' $PROXY $PROXY \
                > /etc/apt/apt.conf.d/95proxy
            apt-get update -qq >/dev/null 2>&1 && echo apt:ok || echo apt:fail
            export https_proxy=$PROXY
            curl_code $URL_HTTPS
            cp /ca/squid-ca.crt /usr/local/share/ca-certificates/squid-ca.crt && update-ca-certificates >/dev/null 2>&1
            curl_code $URL_HTTPS""",
            network=bump.network,
            ca_crt=ca_crt,
        )
    )
    assert out == ["apt:ok", "000 rc=60", "200 rc=0"]


def test_rocky_dnf_and_update_ca_trust(bump: Squid, ca_crt: Path) -> None:
    out = _run_in(
        "rockylinux:9",
        r"""sed -i "/^\[main\]/a proxy=http://$PROXY_HOST:13128" /etc/dnf/dnf.conf
        dnf -q makecache >/dev/null 2>&1 && echo dnf:ok || echo dnf:fail
        cp /tmp/squid-ca.crt /etc/pki/ca-trust/source/anchors/ && update-ca-trust
        dnf -q makecache >/dev/null 2>&1 && echo dnf:ok || echo dnf:fail""",
        bump,
        ca_crt,
    )
    assert out == ["dnf:fail", "dnf:ok"]


def test_node_extra_ca_certs(bump: Squid, ca_crt: Path) -> None:
    out = _run_in(
        "node:22-slim",
        "node /t.js; NODE_EXTRA_CA_CERTS=/tmp/squid-ca.crt node /t.js",
        bump,
        ca_crt,
        "-v", f"{TESTS_DIR / 'clients' / 'node-test.js'}:/t.js:ro",
    )  # fmt: skip
    assert out[0].startswith("ERROR"), out
    assert out[1] == "status 200", out


def test_pip_cert_and_requests_ca_bundle(bump: Squid, ca_crt: Path) -> None:
    out = _run_in(
        "python:3.12-slim",
        """pip install -q --no-cache-dir requests >/dev/null 2>&1 && echo pip:ok || echo pip:fail
        cp /tmp/squid-ca.crt /usr/local/share/ca-certificates/squid-ca.crt && update-ca-certificates >/dev/null 2>&1
        PIP_CERT=/etc/ssl/certs/ca-certificates.crt pip install -q --no-cache-dir requests >/dev/null 2>&1 \
            && echo pip:ok || echo pip:fail
        python /t.py
        REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt python /t.py""",
        bump,
        ca_crt,
        "-v", f"{TESTS_DIR / 'clients' / 'requests_check.py'}:/t.py:ro",
        "-e", f"http_proxy={PROXY}", "-e", f"https_proxy={PROXY}",
        "-e", "PIP_DISABLE_PIP_VERSION_CHECK=1", "-e", "PIP_ROOT_USER_ACTION=ignore",
    )  # fmt: skip
    assert out[:2] == ["pip:fail", "pip:ok"], out
    assert out[2].startswith("ERROR"), out
    assert out[3] == "200", out


def test_java_keytool_import(bump: Squid, ca_crt: Path) -> None:
    out = _run_in(
        "eclipse-temurin:21-jdk",
        """java /JavaTest.java
        keytool -importcert -cacerts -alias squid-ca -file /tmp/squid-ca.crt -storepass changeit -noprompt \
            >/dev/null 2>&1
        java /JavaTest.java""",
        bump,
        ca_crt,
        "-v", f"{TESTS_DIR / 'clients' / 'JavaTest.java'}:/JavaTest.java:ro",
    )  # fmt: skip
    assert out[0].startswith("ERROR"), out
    assert out[1] == "status 200", out
