"""Find imports of sister packages and own modules that no longer resolve.

``from scitex.utils._notify import notify`` stood in a ``try`` long after the
module was gone: the error was caught, and the feature silently never worked.
:func:`imports_that_are_gone` tries every such import against what is
installed and reports the dead ones with file and line.
"""

from __future__ import annotations

import json
import os
import shutil
import site
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement

from .._ecosystem._sister_imports import SisterImport, imports_of_sisters

try:
    import tomllib  # 3.11+
except ImportError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]

#: Table in ``pyproject.toml``: ``"module:name" = "reason"``.
EXCEPTIONS_TABLE = "tool.scitex_dev.imports_that_are_gone"

_PROBE = Path(__file__).with_name("_import_probe.py")

#: Variables the probe keeps. All others could change what a package does
#: when it is imported (a database address, a token, a mode).
_KEPT_ENV = ("PATH", "LD_LIBRARY_PATH", "LANG", "LC_ALL", "VIRTUAL_ENV", "SYSTEMROOT")


@dataclass
class GoneImportsReport:
    """Result of :func:`imports_that_are_gone`.

    The keys are ``module`` or ``module:name``.
    """

    #: Dead imports: where they stand and what is missing.
    gone: dict[str, str] = field(default_factory=dict)
    #: Imports nothing can be said about here, and why. NOT passed.
    not_checked: dict[str, str] = field(default_factory=dict)
    #: Declared exceptions that are not needed any more.
    unneeded_exceptions: list[str] = field(default_factory=list)
    #: Imports that were tried and work.
    resolved: list[str] = field(default_factory=list)

    def not_checked_text(self) -> str:
        """``not_checked`` by reason, in one line; empty when all was checked."""
        by_reason: dict[str, list[str]] = {}
        for key, reason in self.not_checked.items():
            by_reason.setdefault(reason, []).append(key)
        return "; ".join(
            f"{reason} ({', '.join(sorted(keys))})"
            for reason, keys in sorted(by_reason.items())
        )


def _pyproject(repo: Path) -> dict:
    path = repo / "pyproject.toml"
    return tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _outside_the_range(repo: Path) -> dict[str, str]:
    """``{import root: why}`` for sisters outside the range the package asks for.

    A name that is missing or present there says nothing about the source: it
    is written for another version, which may have it or not.
    """
    project = _pyproject(repo).get("project", {})
    wanted = list(project.get("dependencies", []))
    for group in project.get("optional-dependencies", {}).values():
        wanted.extend(group)
    found = {}
    for text in wanted:
        try:
            asked = Requirement(text)
            installed = metadata.version(asked.name)
        except (InvalidRequirement, metadata.PackageNotFoundError):
            continue
        if asked.marker and not asked.marker.evaluate({"extra": ""}):
            continue
        if not asked.specifier.contains(installed, prereleases=True):
            found[asked.name.lower().replace("-", "_")] = (
                f"{asked.name} {installed} is installed, "
                f"the package asks for {asked.specifier}"
            )
    return found


def declared_exceptions(repo: Path) -> dict[str, str]:
    """The exceptions in ``pyproject.toml``; each must have a reason."""
    pyproject = repo / "pyproject.toml"
    table = _pyproject(repo)
    for part in EXCEPTIONS_TABLE.split("."):
        table = table.get(part, {})
    for key, reason in table.items():
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(
                f"{pyproject}: [{EXCEPTIONS_TABLE}] {key!r} needs a reason: "
                f'"{key}" = "why this import may stay"'
            )
    return table


def _probe_env(src: Path, home: str) -> dict[str, str]:
    env = {k: os.environ[k] for k in _KEPT_ENV if k in os.environ}
    paths = [str(src), *os.environ.get("PYTHONPATH", "").split(os.pathsep)]
    env.update(
        HOME=home,
        TMPDIR=home,
        SCITEX_DIR=os.path.join(home, ".scitex"),
        SCITEX_CLEW_CAPTURE="0",
        MPLBACKEND="Agg",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH=os.pathsep.join(p for p in paths if p),
        # HOME moves, packages installed with `pip install --user` do not.
        PYTHONUSERBASE=site.getuserbase(),
    )
    return env


def _probe(
    imports: list[tuple[str, str | None]], sisters: list[str], src: Path, timeout: float
) -> dict[str, tuple[str, str]]:
    """``{key: (verdict, detail)}`` from a process of its own."""
    home = tempfile.mkdtemp(prefix="imports-gone-")
    try:
        request, answer = Path(home, "request.json"), Path(home, "answer.jsonl")
        request.write_text(json.dumps({"imports": imports, "sisters": sisters}))
        answer.touch()
        try:
            done = subprocess.run(
                [sys.executable, str(_PROBE), str(request), str(answer)],
                cwd=home,
                env=_probe_env(src, home),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                errors="replace",
                timeout=timeout,
                check=False,
            )
            ended = f"ended with {done.returncode}: {done.stderr[-500:]}"
        except subprocess.TimeoutExpired:
            ended = f"did not end within {timeout:g} s"
        lines = [json.loads(x) for x in answer.read_text().splitlines()]
    finally:
        # A process an imported module started may still write there.
        shutil.rmtree(home, ignore_errors=True)
    if len(lines) != len(imports):
        module, name = imports[len(lines)]
        raise RuntimeError(
            f"the import check stopped at {module}{':' + name if name else ''}: it {ended}"
        )
    return {
        (f"{module}:{name}" if name else module): (verdict, detail)
        for module, name, verdict, detail in lines
    }


def _split(key: str) -> tuple[str, str | None]:
    module, _, name = key.partition(":")
    return module, name or None


def _names(key: str, missing: str) -> bool:
    """Whether the import ``key`` itself asks for what is ``missing``."""
    asked, gone = (f"{text.replace(':', '.')}." for text in (key, missing))
    return asked.startswith(gone)


def imports_that_are_gone(
    repo: str | os.PathLike, *, timeout: float = 600
) -> GoneImportsReport:
    """Try every import of a sister package or an own module in ``repo/src``.

    Parameters
    ----------
    repo : path
        The repository: the folder with ``pyproject.toml`` and ``src/``.
    timeout : float
        Seconds the imports may take together.

    Returns
    -------
    GoneImportsReport
        A sister that is not installed, or not in the version that
        ``pyproject.toml`` asks for, is in ``not_checked``, never counted as
        passed. So is an own module that fails for another gone import: that
        one is in ``gone``. Exceptions come from ``pyproject.toml``::

            [tool.scitex_dev.imports_that_are_gone]
            "figrecipe.old:name" = "why this import may stay"

    Raises
    ------
    FileNotFoundError
        There is no ``src/`` folder to read.
    ValueError
        An exception has no reason.
    RuntimeError
        The process that imports crashed or took too long.
    """
    repo = Path(repo).resolve()
    if not (repo / "src").is_dir():
        raise FileNotFoundError(f"{repo} has no src/ folder")
    exceptions = declared_exceptions(repo)
    listed = imports_of_sisters(repo, own_too=True)
    by_key: dict[str, list[SisterImport]] = {}
    for item in listed.found:
        by_key.setdefault(item.key, []).append(item)
    wanted = sorted(set(by_key) | {r for i in listed.found for r in i.replacements})
    verdicts = {}
    if wanted:
        sisters = sorted({key.split(":")[0].split(".")[0] for key in wanted})
        verdicts = _probe([_split(k) for k in wanted], sisters, repo / "src", timeout)

    outside = _outside_the_range(repo)
    report = GoneImportsReport(not_checked=dict(listed.unread))
    needed = set()
    for key, items in sorted(by_key.items()):
        verdict, detail = verdicts[key]
        if verdict != "unknown" and items[0].root in outside:
            verdict, detail = "unknown", outside[items[0].root]
        if verdict == "gone" and items[0].own and not _names(key, detail):
            why = outside.get(_split(detail)[0].split(".")[0])
            verdict = "unknown"
            detail = why or f"it needs {detail}, which does not exist"
        if verdict == "unknown":
            report.not_checked[key] = detail
            needed.add(key)
            continue
        dead = [
            item.where
            for item in items
            if verdict == "gone"
            and not any(verdicts[r][0] == "ok" for r in item.replacements)
        ]
        if not dead:
            report.resolved.append(key)
        elif key in exceptions:
            needed.add(key)
        else:
            report.gone[key] = f"{', '.join(dead)} (does not exist: {detail})"
    report.unneeded_exceptions = sorted(set(exceptions) - needed)
    return report


# EOF
