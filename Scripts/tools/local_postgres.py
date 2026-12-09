"""Manage a real PostgreSQL 17 server for the Local Execution Environment without Docker.

Uses the PostgreSQL server binaries installed in the conda environment (conda-forge
``postgresql=17.12``). The cluster lives in ``.local/pgdata`` (git-ignored), listens only on
127.0.0.1, and uses SCRAM-SHA-256 password authentication. A random password is generated
once and stored in ``.local/pg_password`` (git-ignored), and ``.local/postgres.env``
exposes the connection as ``RETAILIQ_PG_*`` settings.

    python Scripts/tools/local_postgres.py init|start|stop|status
"""

from __future__ import annotations

import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".local"
PGDATA = LOCAL / "pgdata"
PASSWORD_FILE = LOCAL / "pg_password"
ENV_FILE = LOCAL / "postgres.env"
PORT = os.environ.get("RETAILIQ_PG_PORT", "5432")
SUPERUSER = "retailiq_admin"
APP_USER, APP_DB = "retailiq", "retailiq"


def _bin(name: str) -> str:
    exe = shutil.which(name)
    if exe:
        return exe
    candidate = Path(sys.prefix, "Library", "bin", name + (".exe" if os.name == "nt" else ""))
    if candidate.exists():
        return str(candidate)
    candidate = Path(sys.prefix, "bin", name)
    if candidate.exists():
        return str(candidate)
    raise FileNotFoundError(f"{name} not found; install postgresql=17.12 into the environment")


def _run(*args: str, check: bool = True, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, check=check, capture_output=True, text=True, env=env)


def _password() -> str:
    LOCAL.mkdir(exist_ok=True)
    if not PASSWORD_FILE.exists():
        PASSWORD_FILE.write_text(secrets.token_urlsafe(24), encoding="utf-8")
    return PASSWORD_FILE.read_text(encoding="utf-8").strip()


def init() -> None:
    password = _password()
    if (PGDATA / "PG_VERSION").exists():
        print(f"Cluster already initialised at {PGDATA}")
    else:
        pwfile = LOCAL / "initdb_pw.tmp"
        pwfile.write_text(password, encoding="utf-8")
        try:
            _run(
                _bin("initdb"),
                "-D",
                str(PGDATA),
                "-U",
                SUPERUSER,
                "--auth=scram-sha-256",
                f"--pwfile={pwfile}",
                "--encoding=UTF8",
                "--locale=C",
            )
        finally:
            pwfile.unlink(missing_ok=True)
        with (PGDATA / "postgresql.conf").open("a", encoding="utf-8") as conf:
            conf.write(
                f"\nlisten_addresses = '127.0.0.1'\nport = {PORT}\n"
                "shared_buffers = 512MB\nwork_mem = 64MB\nmaintenance_work_mem = 512MB\n"
                "max_wal_size = 4GB\n"
            )
        print(f"Initialised cluster at {PGDATA}")
    start()
    env = {**os.environ, "PGPASSWORD": password}
    psql = _bin("psql")
    base = [psql, "-h", "127.0.0.1", "-p", PORT, "-U", SUPERUSER, "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-tAc"]
    if not _run(*base, f"SELECT 1 FROM pg_roles WHERE rolname='{APP_USER}'", env=env).stdout.strip():
        _run(*base, f"CREATE ROLE {APP_USER} LOGIN PASSWORD '{password}'", env=env)
    if not _run(*base, f"SELECT 1 FROM pg_database WHERE datname='{APP_DB}'", env=env).stdout.strip():
        _run(*base, f"CREATE DATABASE {APP_DB} OWNER {APP_USER}", env=env)
    # btree_gist is a trusted extension, so the database owner can create it.
    # Values are double-quoted so the file can also be sourced by a POSIX shell.
    ENV_FILE.write_text(
        'RETAILIQ_PG_HOST="127.0.0.1"\n'
        f'RETAILIQ_PG_PORT="{PORT}"\n'
        f'RETAILIQ_PG_DATABASE="{APP_DB}"\n'
        f'RETAILIQ_PG_USER="{APP_USER}"\n'
        f'RETAILIQ_PG_PASSWORD_FILE="{PASSWORD_FILE.as_posix()}"\n'
        'RETAILIQ_PG_SSLMODE="disable"\n',
        encoding="utf-8",
    )
    print(f"Database '{APP_DB}' ready; connection settings in {ENV_FILE}")


def status() -> bool:
    result = _run(_bin("pg_ctl"), "-D", str(PGDATA), "status", check=False)
    print(result.stdout.strip() or result.stderr.strip())
    return result.returncode == 0


def start() -> None:
    if _run(_bin("pg_ctl"), "-D", str(PGDATA), "status", check=False).returncode == 0:
        print("Server already running")
        return
    log_file = LOCAL / "postgres.log"
    # pg_ctl detaches the postmaster; Popen avoids waiting on inherited pipes on Windows.
    subprocess.Popen(
        [_bin("pg_ctl"), "-D", str(PGDATA), "-l", str(log_file), "start"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(60):
        ready = _run(_bin("pg_isready"), "-h", "127.0.0.1", "-p", PORT, check=False)
        if ready.returncode == 0:
            print(f"PostgreSQL accepting connections on 127.0.0.1:{PORT}")
            return
        time.sleep(1)
    raise RuntimeError(f"PostgreSQL did not start; see {log_file}")


def stop() -> None:
    _run(_bin("pg_ctl"), "-D", str(PGDATA), "stop", "-m", "fast", check=False)
    print("Server stopped")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "status"
    {"init": init, "start": start, "stop": stop, "status": status}[command]()
