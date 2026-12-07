"""Retired SciTeX brand artwork that READMEs should stop embedding.

Direction (2026-12-07): the ecosystem stops using the large rectangular
"SciTeX for researchers" logo and unifies on the round icon. The scan
below finds README image references to the retired logo, by file name
and, for local files, by content hash. It reports only; the READMEs are
migrated separately.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

# File names the retired logo ships under in package docs/.
RETIRED_LOGO_NAME = re.compile(
    r"scitex-logo(?:-blue-cropped|-banner|-cropped|-transparent)?\.(?:png|svg|jpe?g)$",
    re.IGNORECASE,
)
# SHA-256 of the retired logo files found in package docs/ directories.
RETIRED_LOGO_SHA256 = frozenset(
    {
        "aa6cf7313934d10dc483e9ae9f7e6c01d9f2586664c085c52c435adf5e01dac7",
        "df8ba81bc2b2a60abe640a696d62d7feb2b6a7ec5e18e39b157070cf3fd4dac9",
    }
)

_MD_IMAGE = re.compile(r"!\[[^\]]*\]\(\s*<?([^)\s>]+)")
_HTML_IMG = re.compile(r"<img\b[^>]*?\bsrc\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)


def iter_image_refs(text: str):
    """Yield ``(line_number, src)`` for every image reference in markdown/HTML."""
    for lineno, line in enumerate(text.splitlines(), start=1):
        for pattern in (_MD_IMAGE, _HTML_IMG):
            for match in pattern.finditer(line):
                yield lineno, match.group(1)


def _is_retired(src: str, base_dir: Path) -> bool:
    name = src.split("?", 1)[0].split("#", 1)[0].rstrip("/").rsplit("/", 1)[-1]
    if RETIRED_LOGO_NAME.search(name):
        return True
    if "://" in src or src.startswith("data:"):
        return False
    local = (base_dir / src).resolve()
    try:
        digest = hashlib.sha256(local.read_bytes()).hexdigest()
    except OSError:
        return False
    return digest in RETIRED_LOGO_SHA256


def find_retired_logo_refs(path: str | Path) -> list:
    """``[(line_number, src), ...]`` of retired-logo images in a markdown file."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    return [
        (lineno, src)
        for lineno, src in iter_image_refs(text)
        if _is_retired(src, path.parent)
    ]


# EOF
