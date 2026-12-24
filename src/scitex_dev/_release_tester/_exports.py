"""The test files of exactly the installed releases, and which of them form a seam."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from ._shell import CouldNotRun, normal, run

UNRELEASED = Path(__file__).resolve().parent / "unreleased"


class Exports:
    def __init__(self, plan, environment, folder):
        self.plan, self.environment, self.folder = plan, environment, folder
        self.folders = {}

    def export(self, name):
        """The files of the tag; its source folder is replaced by links to the installed packages."""
        options = self.environment.packages[name]
        repo, version = options.get("repo", name), self.environment.newest[name]
        tag, url = f"v{version}", f"https://github.com/scitex-ai/{repo}.git"
        entry = {"repository": url, "tag": tag}
        if options.get("private_repository"):
            return {**entry, "not_tested": "private repository, no login"}
        folder = self.folder / repo
        try:
            listed = run(
                ["git", "ls-remote", "--tags", "--refs", url, "v*"], timeout=60
            )
            there = re.search(
                rf"^(\w+)\trefs/tags/{re.escape(tag)}$", listed.stdout, re.M
            )
            if not there:
                return {**entry, "error": f"the repository has no tag {tag}"}
            kept = Path(self.plan["clones"]).expanduser() / f"{repo}.git"
            entry["fetched"] = self._fetch(kept, url, tag, there[1])
            run(
                ["git", "clone", "-q", "--branch", tag, kept.as_uri(), folder],
                timeout=300,
            )
        except (CouldNotRun, subprocess.TimeoutExpired) as error:
            return {**entry, "error": str(error)[-500:]}
        linked, dropped = self._link_installed(folder / "src")
        self.folders[name] = folder
        numbers = re.findall(r"refs/tags/v(\d+(?:\.\d+)+)$", listed.stdout, re.M)
        highest = max(numbers, key=lambda n: tuple(map(int, n.split("."))), default="")
        return {
            **entry,
            "commit": run(["git", "-C", folder, "rev-parse", "HEAD"]).stdout.strip(),
            "tag_newer_than_pypi": highest if highest not in ("", version) else None,
            "source_replaced_by_installed": linked,
            "source_removed": dropped,
        }

    @staticmethod
    def _fetch(kept, url, tag, commit):
        """Bring the kept clone to this one tag. True when something was fetched."""
        if not (kept / "HEAD").is_file():
            kept.parent.mkdir(parents=True, exist_ok=True)
            run(["git", "init", "-q", "--bare", kept])
        ref = f"refs/tags/{tag}"
        have = run(
            ["git", "-C", kept, "rev-parse", "-q", "--verify", ref], check=False
        ).stdout.strip()
        if have == commit:
            return False
        fetch = ["fetch", "-q", "--depth", "1", "--no-tags", url, f"+{ref}:{ref}"]
        run(["git", "-C", kept, *fetch], timeout=600)
        for old in run(["git", "-C", kept, "tag", "-l"]).stdout.split():
            if old != tag:
                run(["git", "-C", kept, "update-ref", "-d", f"refs/tags/{old}"])
        run(["git", "-C", kept, "gc", "-q", "--prune=now"], timeout=600)
        return True

    def _link_installed(self, source):
        linked, dropped = [], []
        for package in sorted(p for p in source.glob("*") if p.is_dir()):
            installed = self.environment.site / package.name
            shutil.rmtree(package)
            if installed.is_dir():
                package.symlink_to(installed)
                linked.append(package.name)
            else:
                dropped.append(package.name)
        return linked, dropped

    def seams(self):
        """The seams of the plan with their files, then the import gate of every package that has one."""
        gate = self.plan["gate"]
        listed = {
            (normal(s["package"]), t) for s in self.plan["seams"] for t in s["tests"]
        }
        result = []
        for seam in self.plan["seams"]:
            package = normal(seam["package"])
            seam = {**seam, "package": package, "tests": list(seam["tests"])}
            seam.update(dropped=[], unreleased=[])
            if folder := self.folders.get(package):
                if word := seam.get("tests_that_name"):
                    for file in sorted((folder / "tests").rglob("test_*.py")):
                        path = str(file.relative_to(folder))
                        if path == gate or (package, path) in listed:
                            continue
                        if word in file.read_text(errors="replace"):
                            seam["tests"].append(path)
                for test in list(seam["tests"]):
                    if (folder / test).is_file():
                        continue
                    carried = UNRELEASED / folder.name / f"{test}.txt"
                    if carried.is_file():
                        (folder / test).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(carried, folder / test)
                        seam["unreleased"].append(test)
                    else:
                        seam["tests"].remove(test)
                        seam["dropped"].append(test)
            result.append(seam)
        for name, options in self.environment.packages.items():
            folder = self.folders.get(name)
            fetch_failed = not folder and not options.get("private_repository")
            if fetch_failed or folder and (folder / gate).is_file():
                result.append(
                    {
                        "name": "imports of other packages",
                        "package": name,
                        "tests": [gate],
                        "dropped": [],
                        "unreleased": [],
                    }
                )
        for number, seam in enumerate(result):
            seam["id"] = f"{number:02d}-{seam['package']}"
        return result
