"""Static auditor for SciTeX Python APIs — thin orchestrator.

Rules cover the `(A)`-marked items from
`scitex-python/src/scitex/_skills/general/03_interface/01_python-api/12_audit-checklist.md`.

Numbering: `PA<§><idx>` (e.g. PA-101 = §1 rule 01). Mirrors the `S<n>` / `M<n>`
rule-numbering used elsewhere in scitex-dev.

This module is the engine: it owns `audit_api`. The rule registry
(`Rule`/`RULES`), the `Violation` dataclass, and the per-section rule checks
live in the `_checks/` subpackage (split out to stay under the 512-line file
hook — mirrors `_project/_check_*.py` issue #103 and `_django/_checks.py`).
Every public name from that subpackage is re-exported below so existing
imports — `from ..._audit import audit_api, _locate_init, _audit_init,
_audit_no_mocks, _audit_playwright_capture, RULES, Violation` — keep
resolving unchanged.
"""

from __future__ import annotations

import importlib.metadata as im
from pathlib import Path

import click

from .._emit import emit as _emit

# Re-export the rule registry, Violation dataclass, shared constants, and every
# per-section check from the `_checks/` subpackage so all historical import
# paths through `_audit` keep working (pure refactor — no behaviour change).
from ._checks import (  # noqa: F401
    RULES,
    Rule,
    Violation,
    _audit_init,
    _audit_no_mocks,
    _audit_playwright_capture,
    _audit_test_quality,
    _audit_umbrella_imports,
    _import_name,
    _inspect_version_pattern,
    _locate_init,
    _MOCK_FIXTURE_PARAMS_AUDIT,
    _MOCK_MODULES_AUDIT,
    _MOCK_SYMBOLS_AUDIT,
    _STDLIB_SAFE_ROOTS,
    _THIRD_PARTY_ROOTS,
    _type_checking_import_node_ids,
)

__all__ = ["audit_api", "Violation", "RULES", "Rule"]


def audit_api(
    distribution: str,
    *,
    json_out: bool = False,
    rules: set[str] | None = None,
    repo_root: Path | None = None,
) -> int:
    """Audit source against the Python API checklist.

    Parameters
    ----------
    distribution : str
        Distribution name (e.g. ``"scitex-io"``).
    json_out : bool
        Emit machine-readable output on stdout.
    rules : set of str, optional
        If given, only run these rule codes.
    repo_root : Path, optional
        Authoritative source checkout and configuration root. When given,
        inspect only its src/flat package initializer; missing source returns
        exit 2 instead of substituting an installed copy. Also,
        the project's ``audit.skip`` list defers the named PA rules — they are
        dropped from the violation set entirely, mirroring ``audit-project`` —
        and a ``django`` project-type relaxes the no-mocks rule (PA-306) from
        error to warning. When ``None`` the legacy behaviour is preserved
        (every rule applies at its declared severity).

    Returns
    -------
    int
        Exit code: 0 = no violations, 1 = violations,
        2 = resolved source is not auditable.
    """
    # Category-aware skip — see `should_skip_audit` in _ecosystem._core.
    try:
        from ...._ecosystem import should_skip_audit
    except ImportError:
        should_skip_audit = lambda *_a, **_k: (False, "")  # noqa: E731
    skip, reason = should_skip_audit(distribution, "audit-python-apis")
    if skip:
        if json_out:
            import json

            click.echo(
                json.dumps(
                    {
                        "distribution": distribution,
                        "init": None,
                        "skipped": reason,
                        "violations": [],
                    },
                    indent=2,
                )
            )
        else:
            _emit("skip", f"{distribution}: {reason}")
        return 0

    import_name = _import_name(distribution)
    init_path = _locate_init(distribution, import_name, repo_root=repo_root)
    if init_path is None:
        if repo_root is not None:
            detail = (
                f"resolved checkout {repo_root} contains no source "
                f"__init__.py for '{import_name}'; installed fallback refused"
            )
            if json_out:
                import json

                click.echo(
                    json.dumps(
                        {
                            "distribution": distribution,
                            "init": None,
                            "repo_root": str(repo_root),
                            "status": "not-auditable",
                            "detail": detail,
                            "violations": [],
                        },
                        indent=2,
                    )
                )
            else:
                _emit("error", f"{distribution}: not-auditable: {detail}", err=True)
            return 2
        # Skipped, not failed: many packages run audit-all from CI before
        # `pip install -e .` (e.g. when scitex_dev is the only install).
        # Treat absence as "no API surface to check" rather than an error.
        _emit(
            "info",
            f"{distribution}: cannot locate __init__.py for "
            f"'{import_name}' — package not importable, skipped.",
            err=True,
        )
        return 0

    # Probe distribution metadata to surface missing-install issues early.
    try:
        im.version(distribution)
    except im.PackageNotFoundError:
        _emit(
            "warning",
            f"audit-api: distribution metadata for '{distribution}' "
            "not found (continuing with source-only checks)",
            err=True,
        )

    violations = _audit_init(init_path, distribution)
    violations.extend(_audit_umbrella_imports(init_path, distribution, import_name))
    violations.extend(_audit_playwright_capture(init_path, distribution, import_name))
    # PA-306 scans tests/ + examples/ + scripts/, which live in the source
    # checkout and NOT in an installed wheel. Same reason TQ is given
    # repo_root below, and the same bug: without it, an importable target
    # resolves init_path into site-packages, repo_root collapses to
    # site-packages itself, and the scan walks a FOREIGN tests/ directory —
    # reporting another distribution's files as this one's verdict.
    # The DENOMINATOR, filled in place like `violations`. Without it
    # "no Python API violations" reads identically whether this auditor read
    # four hundred files or none — and #652 proved the zero case is reachable
    # in practice, not hypothetically: a discovery bug had this walk landing
    # in site-packages, so the verdict was computed from another
    # distribution's files and looked exactly like a clean run.
    inspected: set[Path] = set()
    violations.extend(
        _audit_no_mocks(
            init_path,
            distribution,
            import_name,
            repo_root=repo_root,
            inspected=inspected,
        )
    )
    # TQ scans the repo's tests/ tree — which lives in the source checkout,
    # NOT the installed wheel. Pass the resolved repo_root (--path target) so
    # it does not fall back to the import-resolved init_path (site-packages),
    # which has no tests/ and would report a silent 0. See #435.
    violations.extend(
        _audit_test_quality(init_path, distribution, import_name, repo_root=repo_root)
    )
    if rules:
        violations = [v for v in violations if v.rule in rules]

    # repo_root may be None when the registry's dev-box local_path is absent
    # (notably on CI runners). Derive it from the authoritatively-resolved
    # init_path so the package's deferral config loads on CI exactly as on a dev
    # box; otherwise deferred rules silently re-fire as false positives. Only
    # acts when repo_root was not supplied; never overrides an explicit root.
    if repo_root is None:
        _src_pkg = init_path.parent  # <repo>/src/<pkg>/
        _src = _src_pkg.parent  # <repo>/src/  (or <repo>/ flat)
        _derived = _src.parent if _src.name == "src" else _src
        if (_derived / "pyproject.toml").is_file():
            repo_root = _derived
        else:
            # Fail loud (no silent fallback): repo root unresolved -> deferral
            # config will NOT apply. Surface it rather than silently emitting
            # deferred rules as violations.
            _emit(
                "warning",
                f"audit-api: could not resolve repo root for '{distribution}' "
                f"from {init_path} (no pyproject.toml at {_derived}); deferral "
                f"config NOT applied — violations may include deferred rules.",
                err=True,
            )

    # Per-project rule scoping — mirror ``audit-project``. A repo can defer
    # specific PA rules via ``.scitex/dev/config.yaml`` ``audit.skip`` (with a
    # documented reason in ``audit.reasons``), and a ``django`` project-type
    # relaxes the no-mocks rule to a warning. Deferred rules are dropped from
    # the violation set entirely (not merely downgraded) so they no longer
    # drive the error-level exit code that ``audit-all`` gates on.
    downgraded: set[str] = set()
    if repo_root is not None:
        from .._config import load_config

        cfg = load_config(repo_root)
        if "deferred" in cfg.project_types:
            # `deferred` = "I know this is messy; remind me later." Mirror the
            # project auditor: opt out of all rules for this run.
            violations = []
        else:
            violations = [
                v for v in violations if cfg.applies(v.rule) and v.rule not in cfg.skip
            ]
            # Django apps legitimately use test doubles for external services
            # (HTTP, browser, telegram, ssh); the no-mocks rule (PA-306) is
            # wrong-by-default for them, so a ``django`` project-type drops it
            # to a warning. PA-307 (test-quality) still applies at full
            # severity. Explicit and documented, not a silent exception.
            if "django" in cfg.project_types:
                downgraded.add("PA-306")

    def _effective_severity(rule: str) -> str:
        if rule in downgraded:
            return "warning"
        return getattr(RULES.get(rule), "severity", "warning")

    # An "info" rule tells the reader something and fails nothing.
    only_notices = all(_effective_severity(v.rule) == "info" for v in violations)

    if json_out:
        import json

        click.echo(
            json.dumps(
                {
                    "distribution": distribution,
                    "init": str(init_path),
                    "repo_root": str(repo_root) if repo_root else None,
                    "files_inspected": len(inspected),
                    "violations": [
                        {
                            "rule": v.rule,
                            "where": v.where,
                            "detail": v.detail,
                            "severity": _effective_severity(v.rule),
                        }
                        for v in violations
                    ],
                },
                indent=2,
            )
        )
        return 0 if only_notices else 1

    from ...._audit_disclaimer import emit_disclaimer, emit_skill_hints

    if not violations:
        # REFUSE rather than pass when nothing was read. Zero files inspected
        # is not a clean API surface, it is an unanswered question — and it
        # renders exactly like a package with four hundred conforming files.
        # Mirrors `_summary/_run.py`'s not-auditable refusal and
        # `SurfaceCoverage.is_answerable`; the same condition, so the two
        # auditors cannot disagree about what a verdict requires.
        if not inspected:
            _emit(
                "error",
                f"{distribution}: not-auditable: the API walker inspected 0 "
                "files, so no verdict is possible (is the resolved repo root "
                "pointing at an installed package rather than a checkout?)",
                err=True,
            )
            return 1
        # The ROOT, not only the COUNT. A count alone is not enough, and this
        # is measured rather than assumed: replaying #652's failure shape (an
        # importable target, no repo_root) inspected 311 files and reported
        # zero violations. Not an empty scan — a PLAUSIBLE one, of the wrong
        # tree, in site-packages. "311 file(s) inspected" would have been
        # believed; "311 file(s) under /opt/venv-.../site-packages" is
        # self-refuting to anyone who knows which package they asked about.
        # A denominator that cannot say WHERE only catches the zero case, and
        # the zero case was never the one that bit us.
        scanned_root = repo_root or init_path.parent
        _emit(
            "success",
            f"{distribution}: no Python API violations "
            f"({len(inspected)} file(s) inspected under {scanned_root})",
        )
        emit_disclaimer()
        return 0

    # Compute the highest severity across all fired rules. The headline
    # ("error" vs "warning") and exit code track that — so packages
    # that break error-severity rules (NM/TQ) fail CI gates, while
    # warning-only violations don't. A rule relaxed for this run (e.g.
    # PA-306 under a `django` project-type) reports at warning level so it
    # no longer drives the error exit code or the error headline.
    has_error = any(_effective_severity(v.rule) == "error" for v in violations)
    headline_level = (
        "error" if has_error else "info" if only_notices else "warning"
    )
    # Category-named failure line — mirrors the clean line's
    # "no Python API violations". See the note in _project/_audit.py.
    _emit(headline_level, f"{distribution}: Python API: {len(violations)} violation(s)")
    # Per-violation lines use the rule's effective severity so a mixed run
    # shows each rule at its actual level (warnings for PA-301, errors for
    # PA-307, and PA-306 as a warning when django-relaxed).
    for v in violations:
        sev = _effective_severity(v.rule)
        line = v.format()
        _emit(sev, line)
    emit_disclaimer()
    emit_skill_hints()
    if only_notices:
        return 0
    return 2 if has_error else 1
