"""Ship the canonical CLI dictionary without maintaining a second source copy."""

from pathlib import Path

try:
    from setuptools.command.build_py import build_py
except ImportError as exc:
    raise ImportError(
        "This private build hook requires the PEP 517 build dependencies."
    ) from exc

_CLI_DICTIONARY = ".scitex/dev/cli-audit-dict.yaml"


class _BuildCliData(build_py):
    """Copy source-owned audit data into the package's conventional resource."""

    def get_source_files(self) -> list[str]:
        """Name the dictionary as a source, so that the sdist can build the wheel."""
        return [*super().get_source_files(), _CLI_DICTIONARY]

    def run(self) -> None:
        """Build modules, then copy the canonical CLI audit dictionary."""
        super().run()
        source = Path(__file__).resolve().parents[3] / _CLI_DICTIONARY
        target = Path(self.build_lib) / "scitex_dev/_cli_audit_dict.yaml"
        self.mkpath(str(target.parent))
        self.copy_file(str(source), str(target))
