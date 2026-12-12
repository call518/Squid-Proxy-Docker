"""SSL_BUMP_MODE=off: plain caching proxy that needs no CA."""

from __future__ import annotations

import pytest

from helpers import URL_HTTP, Squid, client, is_squid_issuer, lines, results_for


@pytest.fixture(scope="module")
def off(squid: Squid) -> Squid:
    squid.start("off")  # no CA mounted
    return squid


def test_starts_without_ca(off: Squid) -> None:
    assert "SSL_BUMP_MODE: off" in off.logs()


def test_http_is_cached(off: Squid) -> None:
    mark = off.log_mark()
    out = lines(client("curl_code -x $PROXY $URL_HTTP; curl_code -x $PROXY $URL_HTTP", network=off.network))
    assert out == ["200 rc=0", "200 rc=0"]
    results = results_for(off.log_since(mark), f"GET {URL_HTTP} ")
    assert results[0].startswith("TCP_MISS")
    assert "HIT" in results[1]


def test_request_logged_in_standard_and_custom_format(off: Squid) -> None:
    standard_mark = len(off.access_log("access.log"))
    custom_mark = off.log_mark()
    out = client("curl_code -x $PROXY -A dual-log-check $URL_HTTP", network=off.network)
    assert out.strip() == "200 rc=0", out
    # access.log, native "squid" format:
    #   time elapsed client result/status bytes method URL user hierarchy/peer type
    standard = [line for line in off.access_log("access.log")[standard_mark:] if f" GET {URL_HTTP} " in line]
    assert len(standard) == 1, standard
    assert standard[0].split()[3].endswith("/200"), standard[0]
    assert "dual-log-check" not in standard[0]  # User-Agent is not in the native format
    # access_custom.log, custom_logformat: ends with the User-Agent and result:hierarchy
    custom = [line for line in off.log_since(custom_mark) if f"GET {URL_HTTP} " in line]
    assert len(custom) == 1, custom
    assert '"dual-log-check"' in custom[0], custom[0]


def test_https_passes_through_with_real_certificate(off: Squid) -> None:
    mark = off.log_mark()
    out = lines(client("curl_code -x $PROXY $URL_HTTPS; curl_issuer -x $PROXY $URL_HTTPS", network=off.network))
    assert out[0] == "200 rc=0"
    assert not is_squid_issuer(out[1]), out[1]
    assert any("CONNECT cdn.jsdelivr.net:443" in line and "TCP_TUNNEL" in line for line in off.log_since(mark))


def test_reconfigure(off: Squid) -> None:
    off.reconfigure()
    assert client("curl_code -x $PROXY $URL_HTTPS", network=off.network).strip() == "200 rc=0"


def test_cache_manager_from_localhost_only(off: Squid) -> None:
    # The proxy's own port (13128) is not in Safe_ports, so the manager rules
    # must come first. Inside the container there is no curl or squidclient.
    request = (
        "exec 3<>/dev/tcp/{host}/13128; "
        'printf "GET /squid-internal-mgr/info HTTP/1.0\\r\\nHost: {host}\\r\\n\\r\\n" >&3; cat <&3'
    )
    local = off.exec("bash", "-c", request.format(host="127.0.0.1")).stdout
    assert local.startswith("HTTP/1.1 200 OK"), local[:300]
    assert "Squid Object Cache" in local, local[:300]
    out = client(f"curl_code http://{off.ip()}:13128/squid-internal-mgr/info", network=off.network)
    assert out.strip() == "403 rc=0", out
