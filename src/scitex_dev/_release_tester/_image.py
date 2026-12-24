"""Run commands inside the image of the agents, which has TeX.

One container is started for the whole run, and every command joins it. Starting one per
command would mount the image each time, which can block a machine.

The Python environment of the run is bound into the container, together with the Python that
uv installed. The Python packages of the image are not on any path; of the programs in its
own environment only those named in the plan (``image.programs``) are, by links in one folder.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from ._shell import CouldNotRun, run


class Image:
    def __init__(self, plan, uv, work, out):
        self.plan, self.uv, self.work, self.out = plan["image"], uv, work, out
        pattern = Path(self.plan["file"]).expanduser()
        found = sorted(pattern.parent.glob(pattern.name))
        self.file = found[-1] if found and shutil.which("apptainer") else None
        self.name = f"release-tester-{os.getpid()}"
        self.running = False
        self.tools = work / "image-programs"

    def start(self):
        """Start the one container. It sees nothing of this machine but the folders named here."""
        self.tools.mkdir()
        for program in self.plan["programs"]:
            (self.tools / Path(program).name).symlink_to(program)
        pythons = run([self.uv, "python", "dir", "--no-config"]).stdout.strip()
        # The temporary folder also holds the socket of the private PostgreSQL.
        folders = [self.work, self.out, tempfile.gettempdir()]
        folders = [f"{Path(pythons).resolve()}:{pythons}:ro", *folders]
        # Agents see the operator's home beside their own. Guards know it by its .dotfiles,
        # which is an empty folder here: the real one is not for the tests.
        home, marker = Path.home(), self.work / "empty-dotfiles"
        marker.mkdir()
        folders.append(f"{marker}:{home / '.dotfiles'}:ro")
        for name in self.plan["from_operator_home"]:
            if (home / name).is_dir():
                folders.append(f"{(home / name).resolve()}:{home / name}:ro")
        binds = [x for folder in folders for x in ("--bind", folder)]
        self.running = True
        run(
            ["apptainer", "-q", "instance", "start", "--containall", "--no-home"]
            + [*binds, self.file, self.name],
            timeout=600,
        )

    def stop(self):
        if self.running:
            self.running = False
            stop = ["apptainer", "-q", "instance", "stop", "--timeout", "5", self.name]
            run(stop, check=False, timeout=60)

    def join(self, cwd):
        """Beginning of a command that runs in the container, with the environment of the image."""
        if not self.running:
            raise CouldNotRun("the container is not running")
        where = ["--cleanenv", "--pwd", str(cwd)]
        return ["apptainer", "-q", "exec", *where, f"instance://{self.name}"]

    def wrap(self, command, env, cwd):
        """The command for the container, with exactly this environment (but the PATH of the image)."""
        path = env["PATH"].split(":")
        path = [p for p in path if p.startswith(str(self.work))]
        path = [*path, str(self.tools), "/usr/local/bin", "/usr/bin", "/bin"]
        inside = {**env, "PATH": ":".join(path)}
        given = [f"{k}={v}" for k, v in inside.items()]
        command = [str(c) for c in command]
        return [*self.join(cwd), "/usr/bin/env", "-i", *given, *command]

    def programs(self, names):
        """Where the container has these programs, as the tests see them."""
        ask = 'for p in "$@"; do echo "$p=$(command -v "$p")"; done'
        env = {"PATH": "", "HOME": str(self.work)}
        command = self.wrap(["bash", "-c", ask, "-", *names], env, self.work)
        lines = run(command).stdout.splitlines()
        return dict(line.split("=", 1) for line in lines if "=" in line)
