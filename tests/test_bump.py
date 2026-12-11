"""SSL_BUMP_MODE=bump: decrypt and cache HTTPS, except the splice list."""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import REPO_DIR, URL_BAD_CERT, URL_HTTPS, Squid, client, is_squid_issuer, lines, results_for


@pytest.fixture(scope="module")
def bump(squid: Squid, certs: Path) -> Squid:
    squid.start("bump", certs=certs)
    return squid


def test_client_without_ca_is_rejected(bump: Squid) -> None:
    out = client("curl_code -x $PROXY $URL_HTTPS", network=bump.network)
    assert out.strip() == "000 rc=60"  # curl: peer certificate cannot be authenticated


def test_https_is_decrypted_and_cached(bump: Squid, ca_crt: Path) -> None:
    mark = bump.log_mark()
    out = lines(
        client(
            "curl_code --cacert /ca/squid-ca.crt -x $PROXY $URL_HTTPS\n"
            "curl_code --cacert /ca/squid-ca.crt -x $PROXY $URL_HTTPS\n"
            "curl_issuer --cacert /ca/squid-ca.crt -x $PROXY $URL_HTTPS",
            network=bump.network,
            ca_crt=ca_crt,
        )
    )
    assert out[:2] == ["200 rc=0", "200 rc=0"]
    assert is_squid_issuer(out[2]), out[2]
    results = results_for(bump.log_since(mark), f"GET {URL_HTTPS} ")
    assert results[0].startswith("TCP_MISS")
    assert "HIT" in results[1]


def test_origin_with_invalid_certificate_is_refused(bump: Squid, ca_crt: Path) -> None:
    out = client(f"curl_code --cacert /ca/squid-ca.crt -x $PROXY {URL_BAD_CERT}", network=bump.network, ca_crt=ca_crt)
    assert out.strip() == "503 rc=0"


def test_splice_list_wins_after_reconfigure(bump: Squid) -> None:
    splice_list = Path(bump.env["SQT_SPLICE_LIST"])
    splice_list.write_text(".jsdelivr.net\n")
    try:
        bump.reconfigure()
        out = lines(client("curl_code -x $PROXY $URL_HTTPS; curl_issuer -x $PROXY $URL_HTTPS", network=bump.network))
        assert out[0] == "200 rc=0"  # works without the CA
        assert not is_squid_issuer(out[1]), out[1]
    finally:
        splice_list.write_text((REPO_DIR / "ssl-splice-domains.list").read_text())
