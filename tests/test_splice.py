"""SSL_BUMP_MODE=splice: decrypt only the sites in the bump list."""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import Squid, client, is_squid_issuer, lines


@pytest.fixture(scope="module")
def splice(squid: Squid, certs: Path, workspace: Path) -> Squid:
    bump_list = workspace / "bump-example.list"
    bump_list.write_text("example.com\n")
    squid.start("splice", certs=certs, bump_list=bump_list)
    return squid


def test_listed_site_is_decrypted(splice: Squid, ca_crt: Path) -> None:
    out = client("curl_issuer --cacert /ca/squid-ca.crt -x $PROXY https://example.com/", network=splice.network, ca_crt=ca_crt)
    assert is_squid_issuer(out), out


def test_other_site_passes_through(splice: Squid) -> None:
    out = lines(client("curl_code -x $PROXY $URL_HTTPS; curl_issuer -x $PROXY $URL_HTTPS", network=splice.network))
    assert out[0] == "200 rc=0"  # works without the CA
    assert not is_squid_issuer(out[1]), out[1]
