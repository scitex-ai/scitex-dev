"""A PostgreSQL server of our own: a socket in a temporary folder, no network, no shared store."""

from __future__ import annotations

import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from ._shell import CouldNotRun, clean_environment, run

SETTINGS = {
    "listen_addresses": "",
    "port": "5432",
    "fsync": "off",
    "full_page_writes": "off",
    "synchronous_commit": "off",
    "max_connections": "300",
}


class Postgres:
    def __init__(self):
        self.folder = self.server = None

    def start(self, log):
        found = Path("/usr/lib/postgresql").glob("*/bin/initdb")
        found = sorted(found, key=lambda p: int(p.parts[4]))
        if not found:
            raise CouldNotRun("no PostgreSQL server programs under /usr/lib/postgresql")
        self.programs = found[-1].parent
        self.folder = Path(tempfile.mkdtemp(prefix="pg-"))
        self.socket = self.folder / "s"
        self.socket.mkdir(mode=0o700)
        if len(str(self.socket / ".s.PGSQL.5432")) > 105:
            raise CouldNotRun(f"path too long for a socket: {self.socket}")
        data = self.folder / "data"
        run(
            [self.programs / "initdb", "-D", data, "-U", "postgres"]
            + ["-A", "trust", "-E", "UTF8", "--no-sync"]
        )
        settings = [x for k, v in SETTINGS.items() for x in ("-c", f"{k}={v}")]
        self.server = subprocess.Popen(
            [self.programs / "postgres", "-D", data, "-k", self.socket, *settings],
            env=clean_environment(),
            stdin=subprocess.DEVNULL,
            stdout=log.open("w"),
            stderr=subprocess.STDOUT,
        )
        for _ in range(60):
            if self.ask("select 1", check=False).returncode == 0:
                return self.ask("show server_version").stdout.strip()
            time.sleep(0.5)
        raise CouldNotRun("the private PostgreSQL does not answer")

    def ask(self, sql, check=True):
        psql = [self.programs / "psql", "-h", self.socket, "-U", "postgres"]
        return run([*psql, "-Atc", sql, "postgres"], check=check)

    def new_database(self, name):
        """The address of an empty database."""
        self.ask(f"create database {name}")
        return f"postgresql://postgres@/{name}?host={self.socket}&port=5432"

    def stop(self):
        if self.server:
            self.server.send_signal(signal.SIGINT)
            try:
                self.server.wait(30)
            except subprocess.TimeoutExpired:
                self.server.kill()
                self.server.wait()
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)
