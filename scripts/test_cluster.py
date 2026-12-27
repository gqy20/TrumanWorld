"""Run the acceptance target against a private, temporary PostgreSQL cluster."""

import argparse
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path


def main(database_only=False):
    base = Path("build/temp").resolve()
    base.mkdir(parents=True, exist_ok=True)
    bin_dir = os.getenv("PG_BIN")
    with tempfile.TemporaryDirectory(dir=base, prefix="pg-test-") as tmp:
        folder = Path(tmp)
        data = folder / "data"
        password = secrets.token_hex(24)
        key = folder / "password"
        key.write_text(password, encoding="ascii")
        key.chmod(0o600)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        env = dict(
            os.environ,
            PGPASSWORD=password,
            PGHOST="127.0.0.1",
            PGPORT=port,
            PGUSER="postgres",
        )

        def pg(cmd, *args):
            exe = shutil.which(cmd, path=bin_dir)
            if not exe:
                raise SystemExit(
                    f"Missing {cmd}, set PG_BIN to your PostgreSQL bin directory"
                )
            subprocess.run([exe, *args], env=env, check=True)

        pg(
            "initdb",
            "-D",
            data,
            "-U",
            "postgres",
            "-A",
            "scram-sha-256",
            "--pwfile",
            key,
            "--no-locale",
            "-E",
            "UTF8",
        )
        key.unlink()
        pg(
            "pg_ctl",
            "-D",
            data,
            "-l",
            folder / "server.log",
            "-o",
            f"-h 127.0.0.1 -p {port}",
            "-w",
            "start",
        )
        try:
            pg("createdb", "trumanworld_test")
            url = f"postgresql+psycopg://postgres:{password}@127.0.0.1:{port}/"
            subprocess.run(
                ["make", "backend-migration-check", "backend-integration-test"]
                if database_only
                else ["make", "acceptance"],
                env=dict(
                    os.environ,
                    TRUMANWORLD_TEST_DATABASE_URL=url + "trumanworld_test",
                    TRUMANWORLD_TEST_POSTGRES_URL=url + "postgres",
                ),
                check=True,
            )
        finally:
            pg("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    try:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--database-only", action="store_true")
        main(parser.parse_args().database_only)
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from None
