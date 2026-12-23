"""PS-171: a repository that uploads coverage keeps Codecov from commenting.

Codecov comments on every pull request unless ``codecov.yml`` says
``comment: false``, also when there is no ``codecov.yml`` at all. GitHub mails
each comment to everybody who watches the repository. The coverage status and
the badge do not depend on the comment.
"""

from __future__ import annotations

import re
from pathlib import Path

#: Where Codecov looks for its configuration.
_CONFIGS = ("codecov.yml", ".codecov.yml", ".github/codecov.yml")

#: An upload step of the repository's own, or the shared test workflow, which uploads.
_UPLOADS = re.compile(
    r"^[^#\n]*\buses:\s*[\"']?(?:codecov/|\S*/pytest-matrix\.yml@)", re.MULTILINE
)

#: A workflow other repositories call uploads for the caller, unless this
#: repository's own pushes or pull requests start it too.
_CALLED = re.compile(r"^\s*workflow_call\s*:", re.MULTILINE)
_STARTS_HERE = re.compile(r"^\s*(?:push|pull_request)\s*:", re.MULTILINE)


def _uploads_coverage(repo: Path) -> bool:
    """Whether a workflow of *repo* sends coverage to Codecov."""
    folder = repo / ".github" / "workflows"
    texts = (
        path.read_text(encoding="utf-8", errors="replace")
        for pattern in ("*.yml", "*.yaml")
        for path in sorted(folder.glob(pattern))
    )
    return any(
        _UPLOADS.search(text)
        and (_STARTS_HERE.search(text) or not _CALLED.search(text))
        for text in texts
    )


def check_codecov_comment(repo: Path, violation_cls: type, out: list) -> None:
    """Append PS-171 when *repo* uploads coverage and Codecov may still comment.

    Skipped when nothing is uploaded, and when the configuration cannot be
    parsed (what Codecov then does is not ours to guess).
    """
    if not _uploads_coverage(repo):
        return
    config = next((repo / name for name in _CONFIGS if (repo / name).is_file()), None)
    if config is not None:
        import yaml  # type: ignore[import-untyped]

        try:
            data = yaml.safe_load(config.read_text(encoding="utf-8", errors="replace"))
        except yaml.YAMLError:
            return
        if isinstance(data, dict) and data.get("comment") is False:
            return
    out.append(
        violation_cls(
            "PS-171",
            str(config or repo / _CONFIGS[0]),
            "Codecov comments on every pull request, and GitHub mails each "
            "comment to everybody watching: add the line `comment: false` to "
            "codecov.yml. Coverage status and badge stay as they are.",
        )
    )
