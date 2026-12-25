"""One daily round: choose, install, look, tell."""

from __future__ import annotations

import fcntl
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .._release_tester._shell import CouldNotRun, say
from .._release_tester._slurm import delete_old_results, new_run_folder
from ._cards import maintainer_of, write_card
from ._install import collect, install
from ._queue import State, choose, read_guide
from ._report import count_kinds, merge, write_page

RESULTS = "~/.scitex/dev/runtime/skills-drift"
KEEP_DAYS = 90
COMMAND = "validate-skills-drift"
FAILURES = (CouldNotRun, OSError, ValueError, subprocess.SubprocessError)


def plan(releases, results, guide=None):
    """The releases that wait for an inspection, the next one first."""
    dates = read_guide(Path(guide).expanduser().read_text()) if guide else {}
    return choose(releases, State(results), dates)


def _write_json(file, content):
    file.write_text(json.dumps(content, indent=1, ensure_ascii=False) + "\n")


class Round:
    """``store`` is the card board, or None when no card is wanted.

    ``prepare(release, folder, work)`` fills the input folder and returns (facts, machine).
    """

    def __init__(self, reader, results, store=None, prepare=None):
        self.reader, self.store = reader, store
        self.results = Path(results).expanduser().resolve()
        self.prepare = prepare or self._install_and_collect

    def run(self, waiting, limit):
        """Look at up to LIMIT packages. Return (exit code, report)."""
        self.results.mkdir(parents=True, exist_ok=True)
        with (self.results / "lock").open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 3, {"exit_code": 3, "reason": "another round is active"}
            return self._run(waiting, limit)

    def _run(self, waiting, limit):
        now = datetime.now(timezone.utc)
        self.state = State(self.results)
        delete_old_results(self.results, now, COMMAND, KEEP_DAYS)
        self.folder = new_run_folder(self.results, now, COMMAND)
        cards, looked = self._send_waiting_cards(), []
        for release in waiting:
            if sum(p["state"] != "no skill pages" for p in looked) >= limit:
                break
            say(f"{release.package} {release.version}")
            looked.append(self._look_at(release))
            say(looked[-1]["state"], looked[-1].get("kinds", ""))
        failed = any(p["state"] == "could not run" for p in looked)
        failed = failed or any(c["state"] == "failed" for c in cards)
        failed = failed or any(p.get("card") == "failed" for p in looked)
        code = 3 if failed else 1 if any(p.get("findings") for p in looked) else 0
        report = {
            "exit_code": code,
            "started": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "folder": str(self.folder),
            "packages": looked,
            "cards_of_earlier_rounds": cards,
        }
        _write_json(self.folder / "result.json", report)
        return code, report

    def _look_at(self, release):
        """Inspect one release and tell its maintainer."""
        package, folder = release.package, self.folder / release.package
        entry = {"package": package, "version": release.version, "folder": str(folder)}
        folder.mkdir()
        work = folder / "work"
        try:
            facts, machine = self.prepare(release, folder / "input", work)
        except FAILURES as error:
            return self._failed(entry, error)
        finally:
            shutil.rmtree(work, ignore_errors=True)  # the environment, up to some GB
        done = {
            "inspected": release.version,
            "at": self._now(),
            "folder": str(folder),
            "tried": "",
            "error": "",
        }
        if not facts["pages"]:
            self.state.update(package, **done, findings=0, card="")
            return {**entry, "state": "no skill pages"}
        try:
            read, notes, run = self.reader.read(folder / "input", folder / "reader")
        except FAILURES as error:
            # What the program found is kept, but the version still waits for its reader.
            findings = merge(machine["findings"], [], folder / "input")
            _write_json(folder / "findings.json", findings)
            return self._failed(entry, error)
        findings = merge(machine["findings"], read, folder / "input")
        _write_json(folder / "findings.json", findings)
        (folder / "notes.md").write_text(notes)
        page = write_page(
            package,
            release.version,
            findings,
            notes,
            machine["not_judged"],
            facts["problems"],
        )
        (folder / "report.md").write_text(page)
        self.state.update(package, **done, findings=len(findings), card="")
        return {
            **entry,
            "state": "inspected",
            "findings": len(findings),
            "kinds": count_kinds(findings),
            "found_by_program": sum(f["found_by"] == "machine" for f in findings),
            "pages": facts["pages"],
            "card": self._send_card(package) if findings else "",
            "usage": run.get("usage"),
        }

    def _install_and_collect(self, release, folder, work):
        python = install(release.requirement, work / "venv")
        home = work / "home"
        return collect(python, release.package, release.module, folder, home)

    def _failed(self, entry, error):
        reason = f"{type(error).__name__}: {error}"[-1500:]
        self.state.update(entry["package"], tried=self._now(), error=reason)
        return {**entry, "state": "could not run", "reason": reason}

    def _send_card(self, package):
        """The id of the card, "switched off" or "failed". A failed one is sent next time."""
        if self.store is None:
            card = "switched off"
        else:
            record = self.state.get(package)
            folder = Path(record["folder"])
            try:
                findings = json.loads((folder / "findings.json").read_text())
                version = record["inspected"]
                maintainer = maintainer_of(package, self.results)
                card = write_card(
                    self.store, package, version, findings, folder, maintainer
                )
            except Exception as error:  # noqa: BLE001 - whatever the board raises
                say(f"no card for {package}: {type(error).__name__}: {error}")
                card = "failed"
        self.state.update(package, card=card)
        return card

    def _send_waiting_cards(self):
        waiting = [
            n for n, r in self.state.packages.items() if r.get("card") == "failed"
        ]
        if self.store is None:
            return []
        return [{"package": n, "state": self._send_card(n)} for n in sorted(waiting)]

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
