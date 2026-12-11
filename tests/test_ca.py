"""generate-ca.sh: a valid, long-lived CA that is never overwritten."""

from __future__ import annotations

import hashlib
from pathlib import Path

from helpers import run


def _x509_text(crt: Path) -> str:
    return run(["openssl", "x509", "-in", str(crt), "-noout", "-text"]).stdout


def test_key_file_mode_is_600(certs: Path) -> None:
    assert oct((certs / "squid-ca.key").stat().st_mode & 0o777) == "0o600"


def test_certificate_verifies_as_its_own_ca(ca_crt: Path) -> None:
    result = run(["openssl", "verify", "-CAfile", str(ca_crt), str(ca_crt)])
    assert result.returncode == 0, result.stdout + result.stderr


def test_ca_extensions(ca_crt: Path) -> None:
    text = _x509_text(ca_crt)
    assert text.count("Basic Constraints") == 1, "duplicate basicConstraints"
    assert "Basic Constraints: critical" in text
    assert "CA:TRUE" in text
    assert "Certificate Sign" in text


def test_valid_for_at_least_10_years(ca_crt: Path) -> None:
    seconds = 3652 * 86400
    result = run(["openssl", "x509", "-in", str(ca_crt), "-noout", "-checkend", str(seconds)])
    assert result.returncode == 0, result.stdout


def test_refuses_to_overwrite_existing_ca(ca_dir: Path, certs: Path) -> None:
    def digest() -> str:
        return "".join(hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(certs.glob("*")))

    before = digest()
    result = run([str(ca_dir / "generate-ca.sh")])
    assert result.returncode == 1
    assert "already exists" in result.stderr
    assert digest() == before
