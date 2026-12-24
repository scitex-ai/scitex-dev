"""One list of findings from the program and the reader, and a short page about it."""

from __future__ import annotations

from collections import Counter
from pathlib import PurePosixPath

from ._reader import KINDS

WORST = 5


def _flat(text):
    return " ".join(str(text or "").split())


def _quote_is_there(root, name, quote):
    """True when the quoted line is in the file; a wrong path or quote gives False."""
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or not (root / path).is_file():
        return False
    return _flat(quote) in _flat((root / path).read_text(errors="replace"))


def merge(machine, read, inputs):
    """The findings of the reader, worst first as it ordered them, then those of the program.

    ``quotes_found`` tells whether the quotes are really in the files that they name.
    """
    merged = []
    for finding in read:
        file, quote = finding.get("code_file") or "", finding.get("code_quote")
        found = not finding.get("page_quote") or _quote_is_there(
            inputs / "skills", finding["page"], finding["page_quote"]
        )
        if quote:
            found = found and any(
                _quote_is_there(root, file, quote)
                for root in (inputs / "src", inputs / "cli", inputs)
            )
        merged.append({**finding, "found_by": "reader", "quotes_found": found})
    seen = {(f["page"], _flat(f.get("page_quote"))) for f in merged}
    for finding in machine:
        if (finding["page"], _flat(finding["page_quote"])) not in seen:
            merged.append({**finding, "quotes_found": True})
    return merged


def count_kinds(findings):
    found = Counter(f["kind"] for f in findings)
    return {kind: found[kind] for kind in KINDS if found[kind]}


def title(package, version, findings):
    places = f"{len(findings)} place{'' if len(findings) == 1 else 's'}"
    verb = "differs" if len(findings) == 1 else "differ"
    return (
        f"Skill pages of {package}: {places} {verb} from the code (version {version})"
    )


def write_page(package, version, findings, notes, not_judged, problems):
    """The short page: how many of each kind, the worst, and what nobody looked at."""
    counts = ", ".join(f"{n} {kind}" for kind, n in count_kinds(findings).items())
    lines = [f"# {title(package, version, findings)}", ""]
    lines += [f"By kind: {counts or 'nothing found'}."]
    doubtful = sum(not f["quotes_found"] for f in findings)
    if doubtful:
        lines += [
            f"In {doubtful} of them a quote is not in the file it names: look twice."
        ]
    if findings:
        lines += ["", f"## The worst {min(WORST, len(findings))}", ""]
    for number, finding in enumerate(findings[:WORST], 1):
        lines += [
            f"{number}. {finding['kind']}, `{finding['page']}`: {_flat(finding['why'])}"
        ]
        lines += [f"   Correct: {_flat(finding['correct'])}"]
    lines += ["", "## Not read or not judged", ""]
    lines += ["The reader:", "", notes.strip() or "(it left no notes)", ""]
    lines += ["The program:", ""]
    lines += [f"- {entry}" for entry in [*problems, *not_judged][:20]] or ["- nothing"]
    more = len(problems) + len(not_judged) - 20
    if more > 0:
        lines += [f"- and {more} more, in input/machine.json"]
    lines += [
        "",
        "All findings: findings.json, next to this page. Nothing was corrected.",
    ]
    return "\n".join(lines) + "\n"
