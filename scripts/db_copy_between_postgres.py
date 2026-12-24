"""Copy all public tables from one PostgreSQL database to another via COPY.

Schema must already exist on the target (run alembic upgrade head first).
Foreign keys are bypassed with session_replication_role=replica during load.

Usage:
    uv run python scripts/db_copy_between_postgres.py --source <url> --target <url>
"""

from __future__ import annotations

import argparse
import io

import psycopg


def tables(conn) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(
            "select tablename from pg_tables where schemaname='public' order by tablename"
        )
        return [row[0] for row in cur.fetchall()]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--target", required=True)
    args = parser.parse_args()

    with psycopg.connect(args.source, connect_timeout=30) as src, psycopg.connect(
        args.target, connect_timeout=30
    ) as dst:
        names = tables(src)
        with dst.cursor() as cur:
            cur.execute("set session_replication_role = replica")
            # 一次性清空全部表：逐表 truncate cascade 会在父表后清时 wipe 已导入的子表
            cur.execute(
                "truncate " + ", ".join(f'"{name}"' for name in names) + " cascade"
            )
        dst.commit()
        total = 0
        for name in names:
            buf = io.BytesIO()
            with src.cursor() as cur:
                with cur.copy(f'copy "{name}" to stdout with (format csv)') as copy:
                    for chunk in copy:
                        buf.write(chunk)
            rows = buf.getvalue().count(b"\n")
            buf.seek(0)
            with dst.cursor() as cur:
                with cur.copy(f'copy "{name}" from stdin with (format csv)') as copy:
                    while chunk := buf.read(1 << 20):
                        copy.write(chunk)
            dst.commit()
            total += rows
            print(f"{name}: {rows} rows")
        with dst.cursor() as cur:
            cur.execute("set session_replication_role = default")
            cur.execute(
                """select sequencename from pg_sequences where schemaname='public'"""
            )
            seqs = [row[0] for row in cur.fetchall()]
            for seq in seqs:
                cur.execute(f"select setval('{seq}', coalesce((select last_value from {seq}), 1))")
            cur.execute("analyze")
        dst.commit()
        print(f"done: {len(names)} tables, {total} rows, {len(seqs)} sequences reset")


if __name__ == "__main__":
    main()
