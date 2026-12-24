"""The steps of one run, and the run of one seam."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ._exports import Exports
from ._guards import check_guards, check_host_guards
from ._image import Image
from ._install import Environment
from ._judge import judge_seam, read_junit, why_not_tested
from ._plain import check_plain_install
from ._postgres import Postgres
from ._shell import CouldNotRun, clean_environment, say

REASONS = {
    "timeout": "stopped after {limit} s; the last lines of the log name the test",
    "imports": "the tests did not use the installed packages",
    "no result": "pytest ended without a result: {tail}",
}


class Tester:
    def __init__(self, plan, out, work, guards):
        self.plan, self.out, self.work, self.guards = plan, out, work, guards
        self.environment = Environment(plan, out, work)
        self.exports = Exports(plan, self.environment, work / "exports")
        self.postgres = Postgres()
        self.image = Image(plan, self.environment.uv, work, out)
        self.running, self.stopping = set(), False

    def steps(self):
        """(key in result.json, action), in this order."""
        environment = self.environment
        return [
            ("versions", environment.newest_versions),
            ("version_conflicts", environment.install),
            ("imports", lambda: environment.import_all(self.home("imports"))),
            ("tags", self.export_all),
            ("image", self.open_image),
            ("postgres", lambda: self.postgres.start(self.out / "logs/postgres.log")),
            ("seams", self.all_seams),
        ]

    def export_all(self):
        with ThreadPoolExecutor(8) as pool:
            names = list(self.environment.packages)
            return dict(zip(names, pool.map(self.exports.export, names)))

    def open_image(self):
        """The image with TeX, and proof that it uses our packages and not its own."""
        if not self.image.file:
            return {"file": None, "note": "no image or no apptainer: run without it"}
        self.image.start()
        imports = self.environment.import_all(self.home("image"), self.image.wrap)
        return {
            "file": self.image.file.name,
            "programs": self.image.programs(
                ["pdflatex", "xelatex", "latexmk", "bibtex", "pdftotext", "yq", "git"]
            ),
            "not_from_installed": {
                m: entry for m, entry in imports.items() if not entry["from_installed"]
            },
            "imports": {m: entry.get("file") for m, entry in imports.items()},
        }

    def home(self, name):
        home = self.work / "home" / name
        home.mkdir(parents=True, exist_ok=True)
        (home / ".gitconfig").write_text(
            "[user]\n\tname = release tester\n\temail = tester@example.invalid\n"
        )
        return home

    def all_seams(self):
        groups = {}
        for seam in self.exports.seams():
            groups.setdefault(seam["package"], []).append(seam)
        order = sorted(groups.values(), key=len, reverse=True)
        with ThreadPoolExecutor(self.plan["jobs"]) as pool:
            log = self.out / "logs/guards.log"
            guards = pool.submit(check_guards, self.guards, self.image, self.work, log)
            done = pool.map(lambda group: [self.run_seam(s) for s in group], order)
            seams = sorted((r for group in done for r in group), key=lambda r: r["id"])
            seams.append(guards.result())
        log = self.out / "logs/guards-host.log"
        seams.append(check_host_guards(Path.home(), self.work, log))
        seams.append(
            check_plain_install(self.plan, self.environment, self.work, self.out)
        )
        for seam in seams[-3:]:
            say(f"{seam['state']:13} {seam['seam']} {seam.get('counts')}")
        return seams

    def run_seam(self, seam):
        name, package = seam["id"], seam["package"]
        base = {
            "id": name,
            "seam": seam["name"],
            "package": package,
            "version": self.environment.newest[package],
            "test_files": seam["tests"],
            "files_not_in_this_tag": seam["dropped"],
            "files_not_released_yet": seam["unreleased"],
        }
        if package not in self.exports.folders:
            reason = "the files of the tag could not be fetched"
            return {**base, "state": "could not run", "reason": reason}
        if not seam["tests"]:
            reason = "none of the test files exists in this tag"
            return {**base, "state": "not tested", "reason": reason}
        if self.stopping:
            reason = "the run was stopped from outside"
            return {**base, "state": "could not run", "reason": reason}
        begin = time.monotonic()
        code, timed_out, in_image, probe = self._run_pytest(seam)
        junit, log = self.out / f"junit/{name}.xml", self.out / f"logs/{name}.log"
        imported = json.loads(probe.read_text()) if probe.is_file() else {}
        foreign = {
            m: f
            for m, f in imported.items()
            if f and not self.environment.is_installed(f)
        }
        modules = {m: n for n, m in self.environment.modules.items()}
        result = {
            **base,
            "state": "",
            "seconds": round(time.monotonic() - begin),
            "pytest_exit_code": code,
            "in_image": in_image,
            "without_conftest": package in self.plan["without_conftest"],
            "log": str(log.relative_to(self.out)),
            "junit": str(junit.relative_to(self.out)),
            "imported_from_source": foreign,
            **read_junit(
                junit,
                self.plan,
                modules,
                lambda text: self.environment.missing_module(text, package),
            ),
        }
        counts = result["counts"]
        result["state"] = judge_seam(
            counts, code, junit.is_file(), timed_out, bool(foreign)
        )
        why = "timeout" if timed_out else "imports" if foreign else ""
        if not why and result["state"] == "could not run":
            why = "no result"
        if why:
            limit = seam.get("timeout", self.plan["seam_timeout"])
            tail = log.read_text(errors="replace")[-1500:]
            result["reason"] = REASONS[why].format(limit=limit, tail=tail)
        if result["state"] == "not tested":
            result["reason"] = why_not_tested(result["not_tested"])
        say(f"{result['state']:13} {name}  {counts}  {result['seconds']} s")
        if result["state"] == "not tested":
            say(f"not tested: {result['reason']}")
        return result

    def _run_pytest(self, seam):
        """Exit code, stopped by the time limit, ran in the image, file with the imports."""
        name, package = seam["id"], seam["package"]
        folder = self.exports.folders[package]
        dsn = self.postgres.new_database("seam_" + name.replace("-", "_"))
        temporary = Path(tempfile.mkdtemp(prefix="t-"))
        probe = self.work / f"{name}.probe.json"
        env = self._seam_environment(seam, dsn, temporary, probe)
        no_conftest = (
            ["--noconftest"] if package in self.plan["without_conftest"] else []
        )
        pythonpath = self.plan.get("pythonpath", {}).get(package, "")
        command = [
            *[self.environment.python, "-m", "pytest", *no_conftest],
            *["-p", "release_tester_probe", "-p", "no:cacheprovider", "--no-cov"],
            *["--tb=short", "-v", "-rs", "--basetemp", temporary / "b"],
            *[f"--junitxml={self.out}/junit/{name}.xml", "-o", "junit_family=xunit1"],
            *["-o", f"pythonpath={pythonpath}"],
            *self.plan["package_pytest_args"].get(package, []),
            *seam.get("pytest_args", []),
            *seam["tests"],
        ]
        in_image = bool(seam.get("in_image") and self.image.file)
        if in_image:
            command, env = self.image.wrap(command, env, folder), clean_environment()
        limit = seam.get("timeout", self.plan["seam_timeout"])
        timed_out = False
        with (self.out / f"logs/{name}.log").open("w") as sink:
            process = subprocess.Popen(
                [str(c) for c in command],
                cwd=folder,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=sink,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            self.running.add(process.pid)
            try:
                process.wait(limit)
            except subprocess.TimeoutExpired:
                timed_out = True
                process.send_signal(signal.SIGINT)  # pytest then still writes results
                try:
                    process.wait(20)
                except subprocess.TimeoutExpired:
                    pass
            self._kill(process.pid)
            process.wait()
            self.running.discard(process.pid)
        shutil.rmtree(temporary, ignore_errors=True)
        return process.returncode, timed_out, in_image, probe

    def _seam_environment(self, seam, dsn, temporary, probe):
        env = clean_environment(
            HOME=str(self.home(seam["id"])),
            TMPDIR=str(temporary),
            VIRTUAL_ENV=str(self.environment.folder),
            SCITEX_STORE_DSN=dsn,
            SCITEX_CARDS_DB=dsn,
            SCITEX_TEST_PG_DSN=dsn,
            OMP_NUM_THREADS="2",
            SCITEX_DEV_RELEASE_TESTER_MODULES=json.dumps(
                sorted(self.environment.modules.values())
            ),
            SCITEX_DEV_RELEASE_TESTER_PROBE=str(probe),
        )
        del env["GIT_CONFIG_GLOBAL"]
        env["PATH"] = f"{self.environment.folder / 'bin'}:{env['PATH']}"
        for part in (
            self.plan["env"],
            self.plan["package_env"].get(seam["package"], {}),
            seam.get("env", {}),
        ):
            env.update({k: v.replace("{dsn}", dsn) for k, v in part.items()})
        return env

    @staticmethod
    def _kill(group):
        try:
            os.killpg(group, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def stop(self, *_):
        """Slurm or a person stops the run: end the tests, so that the folders can be deleted."""
        self.stopping = True
        for group in list(self.running):
            self._kill(group)
        raise CouldNotRun("the run was stopped from outside")
