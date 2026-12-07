"""The ``IconRecord`` value returned by the icon registry."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

# Where a leaf package keeps its icon, relative to its import directory.
ASSETS_DIR = "_assets"
METADATA_FILE = "icon.toml"
DEFAULT_ICON_FILE = "icon.svg"

# Values accepted for the ``source`` key of ``icon.toml``.
SOURCE_SCITEX = "scitex"
SOURCE_FONT_AWESOME_FREE = "font-awesome-free"
# Third-party stock art and brand marks: licence must be confirmed
# explicitly (``licence_confirmed = true``) before validation passes.
SOURCE_STOCK = "third-party-stock"
SOURCE_BRAND = "third-party-brand"
THIRD_PARTY_SOURCES = frozenset({SOURCE_STOCK, SOURCE_BRAND})
SOURCES = frozenset({SOURCE_SCITEX, SOURCE_FONT_AWESOME_FREE}) | THIRD_PARTY_SOURCES


@dataclass(frozen=True)
class IconRecord:
    """One package's icon, as declared by the package itself.

    ``path`` points into the installed (or editable) package, so a consumer
    always reads the owner's file instead of keeping a copy.
    """

    package: str  # distribution name, e.g. "scitex-clew"
    import_name: str  # top-level import name, e.g. "scitex_clew"
    version: str | None  # installed distribution version
    path: Path
    sha256: str
    licence: str
    attribution: str
    source: str  # one of SOURCES
    source_version: str | None = None  # e.g. "6.7.2" for Font Awesome
    name: str | None = None  # the upstream icon name, e.g. "file-pen"
    style: str | None = None  # Font Awesome style, e.g. "solid"
    mono_path: Path | None = None
    mono_sha256: str | None = None
    provisional: bool = False
    licence_confirmed: bool = False
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """JSON-ready dict (paths as strings)."""
        data = asdict(self)
        data["path"] = str(self.path)
        data["mono_path"] = str(self.mono_path) if self.mono_path else None
        return data

    def read_svg(self, *, mono: bool = False) -> str:
        """Return the SVG text (the mono variant when ``mono`` and present)."""
        target = self.mono_path if (mono and self.mono_path) else self.path
        return Path(target).read_text(encoding="utf-8")


# EOF
