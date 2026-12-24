"""Install the newest SciTeX releases together and run the tests that cross package borders.

Usage: uv run --no-project --python 3.12 --with pyyaml --with scitex-logging python -m release_tester [--out out] [--guards guards]

Writes OUT/result.json (made for a reader that judges), OUT/junit/*.xml, OUT/logs/*.log and OUT/installed.txt.
Exit code: 0 no seam failed and all could run, 1 at least one seam failed, 3 something could not run.
"Not tested" does not change the exit code; result.json lists every such test with its reason.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import resource
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import yaml

from ._judge import STATES, judge_run
from ._run import Tester
from ._shell import CouldNotRun, say


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    here = Path(__file__).resolve().parent
    parser.add_argument("--seams", type=Path, default=here / "seams.yaml")
    parser.add_argument("--out", type=Path, default=Path("out"))
    parser.add_argument("--guards", type=Path, default=Path("guards"))
    args = parser.parse_args()
    plan = yaml.safe_load(args.seams.read_text())
    out, work = args.out.resolve(), Path(plan["work"]).expanduser().resolve()
    work.parent.mkdir(parents=True, exist_ok=True)
    lock = (work.parent / "lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        say("another run is active on this machine")
        return 3
    for folder in (out, work):
        shutil.rmtree(folder, ignore_errors=True)
    for folder in (out / "junit", out / "logs", work / "exports"):
        folder.mkdir(parents=True)
    begin = time.time()
    result = {
        "schema": 2,
        "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "machine": os.uname().nodename,
        "exit_code": 3,
        "verdict": "could not run",
        "reason": None,
        "seconds": {},
    }
    tester = Tester(plan, out, work, args.guards.resolve())
    signal.signal(signal.SIGTERM, tester.stop)
    try:
        free = shutil.disk_usage(work).free / 1e9
        if free < plan["free_gb"]:
            raise CouldNotRun(f"only {free:.1f} GB free at {work}")
        for name, action in tester.steps():
            start = time.monotonic()
            say(name)
            try:
                result[name] = action()
            finally:
                result["seconds"][name] = round(time.monotonic() - start)
        states = [s["state"] for s in result["seams"]]
        result["totals"] = {state: states.count(state) for state in STATES}
        result["exit_code"], result["verdict"] = judge_run(result["seams"])
    except (CouldNotRun, OSError, subprocess.SubprocessError) as error:
        result["reason"] = f"{type(error).__name__}: {error}"
        say(result["reason"])
    finally:
        tester.image.stop()
        tester.postgres.stop()
        shutil.rmtree(work, ignore_errors=True)  # several GB
        used = [
            resource.getrusage(who)
            for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)
        ]
        result["seconds"]["total"] = round(time.time() - begin)
        result["cpu_seconds"] = round(sum(u.ru_utime + u.ru_stime for u in used))
        text = json.dumps(result, indent=1, ensure_ascii=False)
        (out / "result.json").write_text(text + "\n")
        total = f"{result['seconds']['total']} s"
        say(result["verdict"], result["exit_code"], result.get("totals"), total)
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
