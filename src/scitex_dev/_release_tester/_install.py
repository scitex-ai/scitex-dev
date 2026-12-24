"""Install the newest release of every package together and check what came out."""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from ._shell import CouldNotRun, clean_environment, normal, pins, run

PROBE = '''"""Put here by the release tester: writes down from where the tests imported each package."""
import json, os, sys

def pytest_unconfigure(config):
    names = json.loads(os.environ.get("SCITEX_DEV_RELEASE_TESTER_MODULES", "[]"))
    files = {n: getattr(sys.modules[n], "__file__", None) for n in names if n in sys.modules}
    with open(os.environ["SCITEX_DEV_RELEASE_TESTER_PROBE"], "w") as out:
        json.dump(files, out)
'''
MISSING_EXTRAS = """
import json, sys
from importlib.metadata import PackageNotFoundError, requires, version
from packaging.requirements import Requirement
missing = []
for name, extras in json.loads(sys.argv[1]).items():
    for text in requires(name) or []:
        need = Requirement(text)
        if need.marker and not any(need.marker.evaluate({"extra": e}) for e in ["", *extras]):
            continue
        try:
            version(need.name)
        except PackageNotFoundError:
            missing.append(f"{name}: {text}")
print(json.dumps(missing))
"""
IMPORT_ALL = """
import importlib, json, sys
found = {}
for name in json.loads(sys.argv[1]):
    try:
        found[name] = {"file": importlib.import_module(name).__file__}
    except BaseException as error:
        found[name] = {"error": f"{type(error).__name__}: {error}"[:600]}
print("RESULT " + json.dumps(found))
"""
COMPLAINT = (
    r"The package `([^`]+)` requires `([^`]+)`, "
    r"but (?:`([^`]+)` is installed|it's not installed)"
)


class Environment:
    """The Python environment that holds the releases."""

    def __init__(self, plan, out, work):
        self.plan, self.out, self.work = plan, out, work
        self.uv = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
        self.folder = work / "venv"
        self.python = self.folder / "bin/python"
        self.packages = {normal(n): (o or {}) for n, o in plan["packages"].items()}
        self.modules = {n: n.replace("-", "_") for n in self.packages}

    def newest_versions(self):
        names = self.work / "names.in"
        names.write_text("\n".join(self.packages) + "\n")
        done = run(
            [self.uv, "pip", "compile", "--no-config", "--no-deps", "--refresh"]
            + ["--no-header", "--no-annotate"]
            + ["--python-version", self.plan["python"], names]
        )
        self.newest = pins(done.stdout)
        if missing := sorted(set(self.packages) - set(self.newest)):
            raise CouldNotRun(f"no version found for {missing}")
        return self.newest

    def requirement(self, name, version=""):
        extras = self.packages[name].get("extras")
        extras = f"[{','.join(extras)}]" if extras else ""
        return name + extras + (f"=={version}" if version else "")

    def install(self):
        """Once as pip would choose (only computed), once with every newest release forced (installed)."""
        common = ["--no-config", "--torch-backend", "cpu"]
        tools = "\n".join(self.plan["test_tools"]) + "\n"
        free = self.work / "free.in"
        free.write_text(
            "\n".join(self.requirement(n) for n in self.packages) + "\n" + tools
        )
        done = run(
            [self.uv, "pip", "compile", *common, "--no-header", "--no-annotate"]
            + ["--python-version", self.plan["python"], free],
            log=self.out / "logs/resolve.log",
            check=False,
        )
        chosen = pins(done.stdout) if done.returncode == 0 else {}
        resolution = {
            "possible": done.returncode == 0,
            "error": None if done.returncode == 0 else done.stderr[-3000:],
            "held_back": {
                n: {"newest": v, "pip_would_install": chosen[n]}
                for n, v in self.newest.items()
                if chosen.get(n, v) != v
            },
        }
        exact = "\n".join(self.requirement(n, v) for n, v in self.newest.items()) + "\n"
        forced, override = self.work / "forced.in", self.work / "override.txt"
        forced.write_text(exact + tools)
        # With the extras: uv 0.12 takes the override in place of the whole requirement.
        override.write_text(exact)
        run(
            [self.uv, "venv", "--no-config", "-q"]
            + ["--python", self.plan["python"], self.folder]
        )
        run(
            [self.uv, "pip", "install", *common, "--python", self.python]
            + ["--override", override, "-r", forced],
            log=self.out / "logs/install.log",
        )
        installed = self._check_installed()
        site = "import sysconfig; print(sysconfig.get_path('purelib'))"
        self.site = Path(run([self.python, "-I", "-c", site]).stdout.strip())
        (self.site / "release_tester_probe.py").write_text(PROBE)
        check = run([self.uv, "pip", "check", "--python", self.python], check=False)
        says = check.stdout + check.stderr
        return {
            "pip_resolution": resolution,
            "pip_check": self._complaints(says, installed),
            "pip_check_exit_code": check.returncode,
            "pip_check_says": says.strip()[-300:],
        }

    def _check_installed(self):
        frozen = run([self.uv, "pip", "freeze", "--python", self.python]).stdout
        (self.out / "installed.txt").write_text(frozen)
        installed = pins(frozen)
        wrong = {
            n: installed.get(n) for n, v in self.newest.items() if installed.get(n) != v
        }
        if wrong:
            raise CouldNotRun(f"not installed at the newest version: {wrong}")
        extras = json.dumps({n: o.get("extras", []) for n, o in self.packages.items()})
        done = run([self.python, "-I", "-c", MISSING_EXTRAS, extras])
        if missing := json.loads(done.stdout):
            raise CouldNotRun(f"requirements that were not installed: {missing}")
        return installed

    def _complaints(self, says, installed):
        complaints = []
        for line in says.splitlines():
            if m := re.search(COMPLAINT, line):
                wanted = normal(re.split(r"[^A-Za-z0-9._-]", m[2])[0])
                ours = wanted in self.packages and m[3]
                complaints.append(
                    {
                        "package": m[1],
                        "version": installed.get(normal(m[1])),
                        "requires": m[2],
                        "installed": m[3],
                        "holds_back_newest_scitex_release": wanted if ours else None,
                    }
                )
            elif "is not compatible" in line or "requires" in line:
                complaints.append({"text": line.strip()})
        return complaints

    def import_all(self, home, wrap=None):
        """From which file each package is imported. ``wrap`` runs it somewhere else, such as in an image."""
        names = json.dumps(sorted(self.modules.values()))
        env = clean_environment(HOME=str(home))
        command = [self.python, "-I", "-c", IMPORT_ALL, names]
        if wrap:  # apptainer itself needs the real HOME, where it keeps its instances
            command, env = wrap(command, env, self.work), clean_environment()
        done = run(command, cwd=self.work, check=False, env=env)
        lines = [x for x in done.stdout.splitlines() if x.startswith("RESULT ")]
        if not lines:
            raise CouldNotRun(f"import check died: {done.stderr[-1500:]}")
        found = json.loads(lines[-1][7:])
        for entry in found.values():
            entry["from_installed"] = self.is_installed(entry.get("file"))
        return found

    def is_installed(self, file):
        return bool(file) and Path(file).resolve().is_relative_to(self.site.resolve())

    def missing_module(self, text, package):
        """For "No module named 'a.b'" while a is installed: the module, and where the tested package still imports it."""
        gone = re.search(r"No module named '((\w+)(?:\.\w+)+)'", text)
        if not gone or not (self.site / gone[2]).is_dir():
            return {}
        parent, _, last = gone[1].rpartition(".")
        whole, parent = re.escape(gone[1]), re.escape(parent)
        wanted = re.compile(
            rf"^\s*(?:(?:from|import)\s+{whole}\b|from\s+{parent}\s+import\s.*\b{last}\b)"
        )
        places = []
        for file in sorted((self.site / self.modules[package]).rglob("*.py")):
            lines = file.read_text(errors="replace").splitlines()
            for number, line in enumerate(lines, 1):
                if wanted.match(line):
                    place = f"{file.relative_to(self.site)}:{number}"
                    places.append(f"{place}: {line.strip()[:120]}")
        return {"missing_module": gone[1], "still_imported_at": places[:8]}
