"""Shell-independent make targets for the project's PostgreSQL container."""

import os
from pathlib import Path
import re
import subprocess
import sys
import time

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


def test_database(env):
    # Do not load .env or accept libpq query overrides such as dbname or service.
    raw = env.get("TRUMANWORLD_TEST_DATABASE_URL", env.get("TRUMANWORLD_DATABASE_URL", ""))
    try:
        url = make_url(raw)
    except (ArgumentError, ValueError):
        url = None
    if not (
        url
        and url.drivername == "postgresql+psycopg"
        and url.host
        and not url.query
        and re.fullmatch(r"[A-Za-z0-9_]+_test", url.database or "")
    ):
        raise SystemExit(
            "Set TRUMANWORLD_TEST_DATABASE_URL to an explicit postgresql+psycopg database ending in _test"
        )
    return url


def migrate(local):
    env = os.environ.copy()
    if local:
        url = URL.create(
            "postgresql+psycopg",
            username=env["POSTGRES_USER"],
            password=env["POSTGRES_PASSWORD"],
            host="127.0.0.1",
            port=int(env["DB_PORT"]),
            database=env["POSTGRES_DB"],
        )
    else:
        url = test_database(env)
    # Keep passwords out of process arguments, Alembic interpolation and tracebacks.
    if url.password is not None:
        env["PGPASSWORD"] = url.password
    env["TRUMANWORLD_DATABASE_URL"] = url._replace(password=None).render_as_string()
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        env=env,
        cwd=Path(__file__).resolve().parents[1] / "backend",
        check=True,
    )


def docker(*args):
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def container(action):
    name = os.environ["DB_CONTAINER_NAME"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
        raise SystemExit("Invalid DB_CONTAINER_NAME")
    rows = docker("ps", "-a", "--format", "{{.Names}} {{.State}}")
    state = dict(row.split(maxsplit=1) for row in rows.splitlines()).get(name)
    if action == "status":
        print(name, state or "missing")
    elif action == "start":
        if not state:
            docker(
                "run",
                "-d",
                "--name",
                name,
                "-e",
                "POSTGRES_USER",
                "-e",
                "POSTGRES_PASSWORD",
                "-e",
                "POSTGRES_DB",
                "-p",
                f"127.0.0.1:{int(os.environ['DB_PORT'])}:5432",
                "postgres:18.7",
            )
        elif state != "running":
            docker("start", name)
        print(name, "started")
    elif action == "stop" and state and state != "exited":
        docker("stop", name)
    elif action == "clean" and state:
        docker("rm", "-f", name)
    elif action == "wait":
        if state != "running":
            raise SystemExit(f"{name} is not running")
        for _ in range(30):
            try:
                docker(
                    "exec",
                    name,
                    "pg_isready",
                    "-U",
                    os.environ["POSTGRES_USER"],
                    "-d",
                    os.environ["POSTGRES_DB"],
                )
                print(name, "ready")
                return
            except subprocess.CalledProcessError as error:
                if error.returncode not in (1, 2):
                    raise
                time.sleep(2)
        raise SystemExit(f"{name} readiness timed out")


if __name__ == "__main__":
    action = sys.argv[1]
    if action in ("check", "local-migrate"):
        migrate(action == "local-migrate")
    else:
        try:
            container(action)
        except subprocess.CalledProcessError as exc:
            raise SystemExit(exc.stderr or "Docker command failed") from None
