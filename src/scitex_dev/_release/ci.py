#!/usr/bin/env python3
# Timestamp: 2026-03-27
# File: scitex_dev/ci.py

"""GitHub Actions CI checking for the SciTeX ecosystem.

Provides convenience APIs to check workflow status, wait for completion,
and verify PyPI publish across all ecosystem packages.
"""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass, field
from typing import Any

from .._core.config import DevConfig, load_config


@dataclass
class WorkflowRun:
    """A single GitHub Actions workflow run."""

    id: int
    name: str
    status: str  # queued, in_progress, completed
    conclusion: str | None  # success, failure, cancelled, None if running
    branch: str  # for a run started by a tag: the tag
    url: str
    commit: str = ""

    @property
    def ok(self) -> bool:
        return self.conclusion == "success"

    @property
    def failed(self) -> bool:
        return self.conclusion == "failure"

    @property
    def running(self) -> bool:
        return self.status in ("queued", "in_progress")


@dataclass
class CIStatus:
    """CI status for a single package."""

    package: str
    repo: str
    runs: list[WorkflowRun] = field(default_factory=list)
    error: str | None = None

    @property
    def latest(self) -> WorkflowRun | None:
        return self.runs[0] if self.runs else None

    @property
    def ok(self) -> bool:
        return self.latest is not None and self.latest.ok

    @property
    def failed(self) -> bool:
        return self.latest is not None and self.latest.failed


def _gh_json(args: list[str], timeout: int = 15) -> list[dict[str, Any]]:
    """Run gh CLI and return JSON output."""
    import json

    result = subprocess.run(
        ["gh"] + args,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(
            result.stderr.strip() or f"gh failed with exit code {result.returncode}"
        )
    return json.loads(result.stdout) if result.stdout.strip() else []


def get_workflow_runs(
    repo: str,
    workflow: str | None = None,
    limit: int = 3,
) -> list[WorkflowRun]:
    """Get recent workflow runs for a repository.

    Parameters
    ----------
    repo : str
        GitHub repo in "owner/name" format.
    workflow : str | None
        Workflow filename filter (e.g. "publish-pypi.yml"). None = all.
    limit : int
        Max runs to return.

    Returns
    -------
    list[WorkflowRun]
        Newest first. Empty only when GitHub answered that there is none.

    Raises
    ------
    RuntimeError
        When ``gh`` fails (not logged in, no such repository, network).
    """
    args = [
        "run",
        "list",
        "-R",
        repo,
        "--limit",
        str(limit),
        "--json",
        "databaseId,name,status,conclusion,headBranch,headSha,url",
    ]
    if workflow:
        args.extend(["-w", workflow])

    return [
        WorkflowRun(
            id=r["databaseId"],
            name=r.get("name", ""),
            status=r.get("status", "unknown"),
            conclusion=r.get("conclusion"),
            branch=r.get("headBranch", ""),
            url=r.get("url", ""),
            commit=r.get("headSha", ""),
        )
        for r in _gh_json(args)
    ]


def _targets(packages: list[str] | None, config: DevConfig | None) -> list:
    """The configured packages that were asked for; None = all of them."""
    found = (config or load_config()).packages
    return [p for p in found if p.name in packages] if packages else found


def check_ci(
    packages: list[str] | None = None,
    config: DevConfig | None = None,
) -> dict[str, CIStatus]:
    """Check CI status for ecosystem packages.

    Parameters
    ----------
    packages : list[str] | None
        Package names. None = all ecosystem packages.
    config : DevConfig | None
        Configuration.

    Returns
    -------
    dict[str, CIStatus]
        {package_name: CIStatus}. When ``gh`` failed for a package, its
        ``error`` says why; empty ``runs`` alone means there are none.
    """
    targets = _targets(packages, config)

    results: dict[str, CIStatus] = {}
    for pkg in targets:
        repo = pkg.github_repo
        if not repo:
            results[pkg.name] = CIStatus(
                package=pkg.name, repo="", error="no github_repo configured"
            )
            continue

        try:
            runs = get_workflow_runs(repo, limit=3)
            results[pkg.name] = CIStatus(package=pkg.name, repo=repo, runs=runs)
        except Exception as e:
            results[pkg.name] = CIStatus(package=pkg.name, repo=repo, error=str(e))

    return results


def check_pypi_publish(
    repo: str,
    workflow: str = "publish-pypi.yml",
) -> WorkflowRun | None:
    """Check the latest publish-pypi.yml workflow run.

    Parameters
    ----------
    repo : str
        GitHub repo in "owner/name" format.
    workflow : str
        Workflow filename.

    Returns
    -------
    WorkflowRun | None
        Latest run, or None if no runs found. It may belong to an older
        release; see :func:`wait_for_workflow` for the run of one tag.
    """
    runs = get_workflow_runs(repo, workflow=workflow, limit=1)
    return runs[0] if runs else None


def wait_for_workflow(
    repo: str,
    workflow: str = "publish-pypi.yml",
    timeout: int = 600,
    poll_interval: int = 30,
    *,
    tag: str | None = None,
    commit: str | None = None,
) -> WorkflowRun | None:
    """Wait until the workflow run of one tag or commit is complete.

    Right after a tag is pushed its run does not exist yet, and the newest
    run is the one of the release before. So the caller has to name what is
    waited for, and any other run is ignored.

    Parameters
    ----------
    repo : str
        GitHub repo in "owner/name" format.
    workflow : str
        Workflow filename.
    timeout : int
        Max seconds to wait (default 600 = 10 min).
    poll_interval : int
        Seconds between polls (default 30).
    tag : str | None
        Tag whose run is wanted (e.g. "v1.2.3").
    commit : str | None
        Full commit id whose run is wanted. With ``tag``, both must match.

    Returns
    -------
    WorkflowRun | None
        Final run state, or None on timeout.

    Raises
    ------
    ValueError
        When neither ``tag`` nor ``commit`` is given.
    RuntimeError
        When ``gh`` still failed at the last question before the timeout.
    """
    if not tag and not commit:
        raise ValueError("wait_for_workflow needs the tag or the commit to wait for")
    deadline = time.time() + timeout
    failure: Exception | None = None
    while time.time() < deadline:
        failure = None
        try:
            runs = get_workflow_runs(repo, workflow=workflow, limit=30)
        except Exception as e:  # one failed question need not end the wait
            failure, runs = e, []
        for run in runs:
            if (tag and run.branch != tag) or (commit and run.commit != commit):
                continue
            if run.status == "completed":
                return run
            break  # the newest run of this tag is still going
        time.sleep(poll_interval)
    if failure is not None:
        raise RuntimeError(f"cannot read the runs of {repo}: {failure}") from failure
    return None


def wait_all_pypi(
    packages: list[str] | None = None,
    config: DevConfig | None = None,
    timeout: int = 600,
    poll_interval: int = 30,
    *,
    tags: dict[str, str] | None = None,
) -> dict[str, WorkflowRun | None]:
    """Wait for the PyPI publish workflow of each package's tag to complete.

    Parameters
    ----------
    packages : list[str] | None
        Package names. None = all with github_repo.
    config : DevConfig | None
        Configuration.
    timeout : int
        Max seconds to wait per package.
    poll_interval : int
        Seconds between polls.
    tags : dict[str, str]
        {package_name: tag to wait for}, one for every package with a
        github_repo.

    Returns
    -------
    dict[str, WorkflowRun | None]
        {package_name: final WorkflowRun or None on timeout}

    Raises
    ------
    ValueError
        When a package has no tag in ``tags``.
    """
    targets = _targets(packages, config)

    targets = [p for p in targets if p.github_repo]
    tags = tags or {}
    untagged = [p.name for p in targets if not tags.get(p.name)]
    if untagged:
        raise ValueError(f"no tag to wait for given for: {', '.join(untagged)}")

    results: dict[str, WorkflowRun | None] = {}
    for pkg in targets:
        results[pkg.name] = wait_for_workflow(
            pkg.github_repo,
            timeout=timeout,
            poll_interval=poll_interval,
            tag=tags[pkg.name],
        )

    return results


def get_failing_packages(
    packages: list[str] | None = None,
    config: DevConfig | None = None,
) -> list[str]:
    """Return package names with failing CI.

    Parameters
    ----------
    packages : list[str] | None
        Package names. None = all.
    config : DevConfig | None
        Configuration.

    Returns
    -------
    list[str]
        Names of packages whose latest CI run failed.

    Raises
    ------
    RuntimeError
        When the runs of a package could not be read: an empty list would
        say that nothing is failing.
    """
    statuses = check_ci(packages, config)
    unread = [f"{n}: {st.error}" for n, st in statuses.items() if st.repo and st.error]
    if unread:
        raise RuntimeError(f"CI status could not be read ({'; '.join(unread)})")
    return [name for name, st in statuses.items() if st.failed]


def verify_pypi_config(
    repo: str,
    workflow: str = "publish-pypi.yml",
) -> dict[str, Any]:
    """Check if a publish-pypi.yml workflow exists in the repo.

    Parameters
    ----------
    repo : str
        GitHub repo in "owner/name" format.
    workflow : str
        Expected workflow filename.

    Returns
    -------
    dict
        {repo, workflow_exists, workflow_name, needs_first_publish}
    """
    try:
        data = _gh_json(
            [
                "api",
                f"repos/{repo}/actions/workflows",
                "--jq",
                ".workflows[] | {name, path, state}",
            ]
        )
    except Exception:
        data = []

    # Check if any workflow matches
    workflows = data if isinstance(data, list) else [data] if data else []
    found = any(
        workflow in str(w.get("path", "")) for w in workflows if isinstance(w, dict)
    )

    return {
        "repo": repo,
        "workflow_exists": found,
        "workflow_name": workflow,
        "needs_first_publish": not found,
    }


def verify_all_pypi_configs(
    packages: list[str] | None = None,
    config: DevConfig | None = None,
) -> dict[str, dict[str, Any]]:
    """Check PyPI publish workflow config for all packages.

    Parameters
    ----------
    packages : list[str] | None
        Package names. None = all.
    config : DevConfig | None
        Configuration.

    Returns
    -------
    dict
        {package_name: {repo, workflow_exists, needs_first_publish}}
    """
    targets = _targets(packages, config)

    results: dict[str, dict[str, Any]] = {}
    for pkg in targets:
        if not pkg.github_repo:
            results[pkg.name] = {
                "repo": "",
                "workflow_exists": False,
                "needs_first_publish": True,
            }
            continue
        results[pkg.name] = verify_pypi_config(pkg.github_repo)

    return results


def create_github_release(
    repo: str,
    tag: str,
    generate_notes: bool = True,
    confirm: bool = False,
) -> dict[str, Any]:
    """Create a GitHub release for a tag.

    Parameters
    ----------
    repo : str
        GitHub repo in "owner/name" format.
    tag : str
        Tag name (e.g. "v0.4.1").
    generate_notes : bool
        Auto-generate release notes from commits.
    confirm : bool
        If False (default), preview only.

    Returns
    -------
    dict
        {repo, tag, action, url, status}
    """
    if not confirm:
        return {
            "repo": repo,
            "tag": tag,
            "action": "would_create",
            "status": "dry_run",
        }

    args = ["release", "create", tag, "-R", repo]
    if generate_notes:
        args.append("--generate-notes")

    try:
        result = subprocess.run(
            ["gh"] + args,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode == 0:
            return {
                "repo": repo,
                "tag": tag,
                "action": "created",
                "url": result.stdout.strip(),
                "status": "ok",
            }
        return {
            "repo": repo,
            "tag": tag,
            "action": "failed",
            "error": result.stderr.strip(),
            "status": "error",
        }
    except Exception as e:
        return {
            "repo": repo,
            "tag": tag,
            "action": "failed",
            "error": str(e),
            "status": "error",
        }


# EOF
