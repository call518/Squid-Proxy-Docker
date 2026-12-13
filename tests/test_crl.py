"""generate-crl.sh (also run by generate-ca.sh): a DER CRL signed by the CA, whose
database (index.txt, crlnumber, ca.sha256) is created once and then kept."""

from __future__ import annotations

import hashlib
import shutil
from datetime import datetime
from pathlib import Path

import pytest

from helpers import run

CA_FILES = ("squid-ca.crt", "squid-ca.key")
CERTS_FILES = {"squid-ca.crt", "squid-ca.key", "squid-ca.crl", "crlnumber", "index.txt", "ca.sha256"}


@pytest.fixture
def ca_copy(ca_dir: Path, tmp_path: Path) -> Path:
    """A private copy of the session CA directory, for tests that change it."""
    return Path(shutil.copytree(ca_dir, tmp_path / "ca"))


def _crl(certs: Path, *args: str) -> str:
    result = run(["openssl", "crl", "-inform", "DER", "-in", str(certs / "squid-ca.crl"), "-noout", *args])
    assert result.returncode == 0, result.stderr
    return result.stdout + result.stderr


def _crl_number(certs: Path) -> int:
    value = _crl(certs, "-crlnumber").strip().split("=")[1]
    return int(value.removeprefix("0x"), 16)


def _crl_date(certs: Path, field: str) -> datetime:
    value = _crl(certs, f"-{field}").strip().split("=")[1]
    return datetime.strptime(value, "%b %d %H:%M:%S %Y %Z")


def _digest(paths: list[Path]) -> str:
    return "".join(hashlib.sha256(p.read_bytes()).hexdigest() for p in paths)


def _generate_crl(directory: Path, *args: str):
    return run([str(directory / "generate-crl.sh"), *args])


def _fingerprint(ca_crt: Path) -> str:
    output = run(["openssl", "x509", "-in", str(ca_crt), "-noout", "-fingerprint", "-sha256"]).stdout
    return output.strip().split("=")[1]


def _all_files(certs: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in certs.iterdir() if p.is_file()}


def test_generate_ca_creates_only_the_listed_files(certs: Path) -> None:
    assert {p.name for p in certs.iterdir()} - {".gitkeep"} == CERTS_FILES


def test_crl_is_der_and_signed_by_the_ca(certs: Path, ca_crt: Path) -> None:
    assert (certs / "squid-ca.crl").read_bytes()[:1] == b"\x30", "not DER"
    assert "verify OK" in _crl(certs, "-CAfile", str(ca_crt))
    subject = run(["openssl", "x509", "-in", str(ca_crt), "-noout", "-subject"]).stdout
    assert _crl(certs, "-issuer").split("=", 1)[1] == subject.split("=", 1)[1]


def test_crl_names_the_ca_key(certs: Path, ca_crt: Path) -> None:
    ca_text = run(["openssl", "x509", "-in", str(ca_crt), "-noout", "-text"]).stdout
    ski = ca_text.split("X509v3 Subject Key Identifier:")[1].split()[0]
    crl_text = _crl(certs, "-text")
    assert "X509v3 Authority Key Identifier" in crl_text
    assert ski in crl_text


def test_file_modes(certs: Path) -> None:
    names = ("squid-ca.crl", "index.txt", "crlnumber", "ca.sha256")
    modes = {name: oct((certs / name).stat().st_mode & 0o777) for name in names}
    assert modes == {"squid-ca.crl": "0o644", "index.txt": "0o600", "crlnumber": "0o600", "ca.sha256": "0o600"}


def test_fingerprint_file_names_the_ca(certs: Path, ca_crt: Path) -> None:
    assert (certs / "ca.sha256").read_text() == _fingerprint(ca_crt) + "\n"


def test_database_of_another_ca_is_refused(ca_copy: Path) -> None:
    certs = ca_copy / "certs"
    (certs / "ca.sha256").write_text("00:" * 31 + "00\n")
    before = _all_files(certs)
    result = _generate_crl(ca_copy)
    assert result.returncode == 1
    assert "belongs to another CA" in result.stderr
    assert _all_files(certs) == before


def test_existing_database_without_fingerprint_is_adopted(ca_copy: Path) -> None:
    """index.txt, crlnumber and a CRL made by hand or by an older version: kept and continued."""
    certs = ca_copy / "certs"
    (certs / "ca.sha256").unlink()
    index_before = (certs / "index.txt").read_bytes()
    result = _generate_crl(ca_copy)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Created ./certs/ca.sha256" in result.stdout
    assert (certs / "ca.sha256").read_text() == _fingerprint(certs / "squid-ca.crt") + "\n"
    assert _crl_number(certs) == 2
    assert (certs / "index.txt").read_bytes() == index_before


@pytest.mark.parametrize("crl", ["missing", "not signed by the CA"])
def test_database_without_fingerprint_is_refused_without_proof(ca_copy: Path, crl: str) -> None:
    certs = ca_copy / "certs"
    (certs / "ca.sha256").unlink()
    if crl == "missing":
        (certs / "squid-ca.crl").unlink()
    else:
        (certs / "squid-ca.crl").write_bytes(b"\x30\x03\x02\x01\x00")
    before = _all_files(certs)
    result = _generate_crl(ca_copy)
    assert result.returncode == 1
    assert "belong to this CA" in result.stderr
    assert _all_files(certs) == before


def _ca_end(ca_crt: Path) -> datetime:
    value = run(["openssl", "x509", "-in", str(ca_crt), "-noout", "-enddate"]).stdout.strip().split("=")[1]
    return datetime.strptime(value, "%b %d %H:%M:%S %Y %Z")


def test_first_crl_has_number_1_and_is_valid_until_the_ca_expires(certs: Path, ca_crt: Path) -> None:
    assert _crl_number(certs) == 1
    assert (certs / "crlnumber").read_text().strip() == "02"
    # Default: nextUpdate 60 seconds (plus signing time) before the CA's notAfter.
    before_ca_end = (_ca_end(ca_crt) - _crl_date(certs, "nextupdate")).total_seconds()
    assert 0 <= before_ca_end <= 120


def test_default_renewal_is_valid_until_the_ca_expires_without_warning(ca_copy: Path) -> None:
    certs = ca_copy / "certs"
    result = _generate_crl(ca_copy)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "WARNING" not in result.stderr
    before_ca_end = (_ca_end(certs / "squid-ca.crt") - _crl_date(certs, "nextupdate")).total_seconds()
    assert 0 <= before_ca_end <= 120


def test_days_beyond_the_ca_expiry_warn(ca_copy: Path) -> None:
    certs = ca_copy / "certs"
    result = _generate_crl(ca_copy, "4000")  # the session CA is valid for 3653 days
    assert result.returncode == 0, result.stdout + result.stderr
    assert "after the CA expires" in result.stderr
    validity = _crl_date(certs, "nextupdate") - _crl_date(certs, "lastupdate")
    assert validity.days == 4000


def test_renewal_keeps_ca_and_records_and_increments_number(ca_copy: Path) -> None:
    certs = ca_copy / "certs"
    ca_before = _digest([certs / name for name in CA_FILES])
    # A revocation record, added the way openssl ca does it.
    leaf_key, leaf_crt = ca_copy / "leaf.key", ca_copy / "leaf.crt"
    config = ca_copy / "revoke.cnf"
    config.write_text(
        "[ca]\ndefault_ca = c\n[c]\n"
        f"database = {certs / 'index.txt'}\ncertificate = {certs / 'squid-ca.crt'}\n"
        f"private_key = {certs / 'squid-ca.key'}\ndefault_md = sha256\n"
    )
    assert run(["openssl", "req", "-new", "-nodes", "-newkey", "rsa:2048", "-subj", "/CN=leaf",
                "-keyout", str(leaf_key), "-out", str(ca_copy / "leaf.csr")]).returncode == 0  # fmt: skip
    assert run(["openssl", "x509", "-req", "-in", str(ca_copy / "leaf.csr"), "-CA", str(certs / "squid-ca.crt"),
                "-CAkey", str(certs / "squid-ca.key"), "-set_serial", "0x1234ABCD", "-days", "1",
                "-out", str(leaf_crt)]).returncode == 0  # fmt: skip
    revoked = run(["openssl", "ca", "-config", str(config), "-revoke", str(leaf_crt)])
    assert revoked.returncode == 0, revoked.stderr
    index_before = (certs / "index.txt").read_text()
    assert index_before.startswith("R\t")

    for expected in (2, 3):
        result = _generate_crl(ca_copy, "30")
        assert result.returncode == 0, result.stdout + result.stderr
        assert "Revoked entries: 1" in result.stdout
        assert _crl_number(certs) == expected
        assert (certs / "index.txt").read_text() == index_before
        assert "1234ABCD" in _crl(certs, "-text")
        validity = _crl_date(certs, "nextupdate") - _crl_date(certs, "lastupdate")
        assert validity.days == 30
    assert _digest([certs / name for name in CA_FILES]) == ca_before
    # Nothing left behind: no PEM CRL, config, crlnumber.old or work directory.
    assert not [p.name for p in certs.iterdir() if p.name.startswith((".crl", "crlnumber.", "squid-ca.crl."))]


def test_existing_ca_without_crl_gets_one(ca_copy: Path) -> None:
    """An existing user's CA: only crt and key, no database yet."""
    certs = ca_copy / "certs"
    for name in ("squid-ca.crl", "index.txt", "crlnumber", "ca.sha256"):
        (certs / name).unlink()
    ca_before = _digest([certs / name for name in CA_FILES])
    result = _generate_crl(ca_copy)
    assert result.returncode == 0, result.stdout + result.stderr
    assert {p.name for p in certs.iterdir()} - {".gitkeep"} == CERTS_FILES
    assert _crl_number(certs) == 1
    assert _digest([certs / name for name in CA_FILES]) == ca_before


@pytest.mark.parametrize("missing", [("index.txt",), ("crlnumber",), ("index.txt", "crlnumber")])
def test_partial_database_is_refused_and_not_recreated(ca_copy: Path, missing: tuple[str, ...]) -> None:
    certs = ca_copy / "certs"
    for name in missing:
        (certs / name).unlink()
    before = sorted(p.name for p in certs.iterdir())
    crl_before = _digest([certs / "squid-ca.crl"])
    result = _generate_crl(ca_copy)
    assert result.returncode == 1
    assert "do not recreate it" in result.stderr
    assert sorted(p.name for p in certs.iterdir()) == before
    assert _digest([certs / "squid-ca.crl"]) == crl_before


@pytest.mark.parametrize("days", ["0", "-1", "abc", "1.5", "100000", "07"])
def test_invalid_days_are_refused(ca_copy: Path, days: str) -> None:
    certs = ca_copy / "certs"
    before = _digest(sorted(p for p in certs.iterdir() if p.is_file()))
    result = _generate_crl(ca_copy, days)
    assert result.returncode == 1
    assert "days must be a number" in result.stderr
    assert _digest(sorted(p for p in certs.iterdir() if p.is_file())) == before


def test_missing_ca_is_refused(tmp_path: Path) -> None:
    shutil.copy(Path(__file__).resolve().parent.parent / "generate-crl.sh", tmp_path)
    (tmp_path / "certs").mkdir()
    result = _generate_crl(tmp_path)
    assert result.returncode == 1
    assert "Run ./generate-ca.sh first" in result.stderr
    assert list((tmp_path / "certs").iterdir()) == []


def test_ca_without_crl_sign_is_refused(tmp_path: Path) -> None:
    shutil.copy(Path(__file__).resolve().parent.parent / "generate-crl.sh", tmp_path)
    certs = tmp_path / "certs"
    certs.mkdir()
    config = tmp_path / "ca.cnf"
    config.write_text(
        "[req]\ndistinguished_name = dn\nx509_extensions = v3\nprompt = no\n[dn]\nCN = No CRL Sign\n"
        "[v3]\nbasicConstraints = critical,CA:TRUE\nkeyUsage = critical,keyCertSign\n"
    )
    created = run(["openssl", "req", "-x509", "-new", "-nodes", "-config", str(config), "-newkey", "rsa:2048",
                   "-days", "30", "-keyout", str(certs / "squid-ca.key"), "-out", str(certs / "squid-ca.crt")])  # fmt: skip
    assert created.returncode == 0, created.stderr
    result = _generate_crl(tmp_path)
    assert result.returncode == 1
    assert "no cRLSign key usage" in result.stderr
    assert {p.name for p in certs.iterdir()} == set(CA_FILES)


def test_failed_generation_keeps_previous_crl_and_database(ca_copy: Path, tmp_path: Path) -> None:
    certs = ca_copy / "certs"
    # A key that does not belong to the certificate: openssl ca refuses to sign.
    assert run(["openssl", "genrsa", "-out", str(certs / "squid-ca.key"), "2048"]).returncode == 0
    before = _digest([certs / name for name in ("squid-ca.crl", "index.txt", "crlnumber")])
    result = _generate_crl(ca_copy)
    assert result.returncode != 0
    assert _digest([certs / name for name in ("squid-ca.crl", "index.txt", "crlnumber")]) == before
    assert not [p.name for p in certs.iterdir() if p.name.startswith(".crl")]


@pytest.mark.parametrize("leftover", ["squid-ca.crl", "index.txt", "crlnumber", "ca.sha256"])
def test_generate_ca_refuses_database_of_a_previous_ca(ca_copy: Path, leftover: str) -> None:
    certs = ca_copy / "certs"
    for name in CERTS_FILES - {leftover}:
        (certs / name).unlink()
    before = _digest([certs / leftover])
    result = run([str(ca_copy / "generate-ca.sh")])
    assert result.returncode == 1
    assert "from a previous CA" in result.stderr
    assert {p.name for p in certs.iterdir()} - {".gitkeep"} == {leftover}
    assert _digest([certs / leftover]) == before
