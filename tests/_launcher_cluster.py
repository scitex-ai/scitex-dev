"""Recognise the cluster that ``.github/ci/run-in-sif.sh`` starts for the suite.

The launcher passes its cluster in ``SCITEX_STORE_DSN`` only, and the tests
take a server from ``SCITEX_TEST_PG_DSN`` only. The launcher cannot be changed
here: the release workflow accepts it by its sha256. So ``tests/conftest.py``
declares the cluster, when the address carries the launcher's own mark: the
socket directory ``$TMPDIR/postgres`` below the scratch directory of that run,
with the running cluster's data beside the socket. A managed store has its
socket elsewhere, or is reached over TCP. ``GITHUB_ACTIONS`` is no such mark.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from urllib.parse import quote

#: `export TMPDIR="/tmp/ci-scitex_dev-<run>-<attempt>-<python>"` in the launcher.
_SCRATCH_PREFIX = "ci-scitex_dev-"


def launcher_cluster_dsn(environ: Mapping[str, str]) -> str | None:
    """The launcher's DSN when ``environ`` names its running cluster."""
    scratch = Path(environ.get("TMPDIR", ""))
    if not (scratch.is_absolute() and scratch.name.startswith(_SCRATCH_PREFIX)):
        return None
    sockets = scratch / "postgres"
    dsn = f"postgresql://postgres@{quote(str(sockets), safe='')}/postgres"
    if environ.get("SCITEX_STORE_DSN") != dsn:
        return None
    running = (sockets / "data" / "postmaster.pid").is_file()
    return dsn if running else None


# EOF
