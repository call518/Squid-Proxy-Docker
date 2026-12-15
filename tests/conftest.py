"""Session fixtures: temporary workspace, test CA, client image and the Squid stack."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from helpers import CLIENT_IMAGE, REPO_DIR, TEST_PROJECT, Squid, build_client_image, run


@pytest.fixture(scope="session")
def workspace(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Temporary data/logs/lists for the stack; uid-13 files are removed via Docker."""
    tmp = tmp_path_factory.mktemp("squid")
    for name in ("logs", "empty-certs"):
        (tmp / name).mkdir()
    shutil.copy(REPO_DIR / "ssl-bump-domains.list", tmp / "bump.list")
    shutil.copy(REPO_DIR / "ssl-splice-domains.list", tmp / "splice.list")
    yield tmp
    # Squid writes data-*/ and logs/ as uid 13; remove them from inside a container.
    run(["docker", "run", "--rm", "-v", f"{tmp}:/t", CLIENT_IMAGE, "sh", "-c", "rm -rf /t/data-* /t/logs"])


@pytest.fixture(scope="session")
def client_image() -> None:
    build_client_image()


@pytest.fixture(scope="session")
def squid(workspace: Path, client_image: None) -> Iterator[Squid]:
    """The compose stack (not started); tests call start()/start_expect_exit()."""
    stack = Squid(project=TEST_PROJECT, network=f"{TEST_PROJECT}-net", tmp=workspace)
    stack.configure("off")
    # A fixed project name: first remove what an interrupted run left under it.
    stack.down()
    yield stack
    stack.down()


@pytest.fixture(scope="session")
def ca_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A CA (and its CRL) created by the real generate-ca.sh, run from a temporary copy."""
    directory = tmp_path_factory.mktemp("ca")
    shutil.copy(REPO_DIR / "generate-ca.sh", directory)
    shutil.copy(REPO_DIR / "generate-crl.sh", directory)
    result = run([str(directory / "generate-ca.sh")])
    if result.returncode != 0:
        pytest.fail(f"generate-ca.sh failed:\n{result.stdout}{result.stderr}")
    return directory


@pytest.fixture(scope="session")
def certs(ca_dir: Path) -> Path:
    return ca_dir / "certs"


@pytest.fixture(scope="session")
def ca_crt(certs: Path) -> Path:
    return certs / "squid-ca.crt"
