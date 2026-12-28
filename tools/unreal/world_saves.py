"""Offline SQLite world library. All mutations run under the launcher's host.lock."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing, contextmanager
from datetime import datetime
from functools import cache
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
LIVE = "live.sqlite"


@contextmanager
def locked(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "host.lock").open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _backend(*args):
    # Never bind the launcher's cached engine or settings to a temporary library.
    flags = "-EsSB" if (ROOT / "dependencies").is_dir() else "-EB"
    result = subprocess.run(
        [sys.executable, flags, "-X", "utf8", __file__, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise ValueError("无法校验或复制此版本的存档，原存档未替换。")
    return json.loads(result.stdout.splitlines()[-1])


def _worker():
    import asyncio

    sys.path[:0] = [str(ROOT / "dependencies"), str(ROOT / "backend")]
    for key in list(os.environ):
        if key.startswith("TRUMANWORLD_"):
            del os.environ[key]
    from app.infra.settings import Settings

    Settings.model_config["env_file"] = None
    os.environ["TRUMANWORLD_DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
    from app.store.models import SimulationRun
    from sqlalchemy import create_engine

    if sys.argv[1] == "schema":
        engine = create_engine("sqlite://")
        SimulationRun.metadata.create_all(engine)
        with engine.connect() as conn:
            print(
                json.dumps(
                    dict(
                        conn.exec_driver_sql(
                            "SELECT name,sql FROM sqlite_schema WHERE sql IS NOT NULL"
                        ).all()
                    )
                )
            )
        return
    from app.experiments.checkpoint import capture, fork
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy import URL

    async def copy():
        engine = create_async_engine(
            URL.create("sqlite+aiosqlite", database=sys.argv[2])
        )
        try:
            branch = await fork(
                engine, await capture(engine, sys.argv[3]), label="copy"
            )
            return branch.run_id
        finally:
            await engine.dispose()

    print(json.dumps(asyncio.run(copy())))


@cache
def schema():
    return _backend("schema")


def connect(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0)
    db.execute("PRAGMA trusted_schema=OFF")
    return closing(db)


def validate(db):
    expected = schema()
    tables = []
    for kind, name, sql in db.execute(
        "SELECT type,name,sql FROM sqlite_schema WHERE sql IS NOT NULL"
    ):
        if name in ("sqlite_stat1", "sqlite_stat4"):
            continue
        if name not in expected or sql != expected[name]:
            raise ValueError("存档结构不兼容，请使用原版本打开。")
        if kind == "table":
            tables.append(name)
    if not {"simulation_runs", "agents", "locations", "events"} <= set(tables):
        raise ValueError("不是完整的小镇存档。")
    if (
        db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise ValueError("存档损坏或关联数据不完整。")
    for table in tables:
        for _, col, kind, *_ in db.execute(f'PRAGMA table_info("{table}")'):
            if (
                kind == "JSON"
                and db.execute(
                    f'SELECT 1 FROM "{table}" WHERE "{col}" IS NOT NULL AND NOT json_valid("{col}") LIMIT 1'
                ).fetchone()
            ):
                raise ValueError("存档包含损坏的世界数据。")
    for scenario, seed, minutes, raw in db.execute(
        "SELECT scenario_type,world_seed,tick_minutes,metadata FROM simulation_runs"
    ):
        metadata = json.loads(raw)
        if not isinstance(metadata, dict):
            raise ValueError("世界数据不完整。")
        if "run_snapshot" not in metadata:
            continue
        snapshot = metadata["run_snapshot"]
        data = snapshot.get("data") if isinstance(snapshot, dict) else None
        if (
            not isinstance(data, dict)
            or data.get("version") != 1
            or data.get("scenario_type") != scenario
            or data.get("world_seed") != (seed or 0)
            or data.get("tick_minutes") != minutes
            or not isinstance(data.get("models"), dict)
            or not isinstance(data.get("files"), dict)
            or hashlib.sha256(
                json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
            ).hexdigest()
            != snapshot.get("digest")
        ):
            raise ValueError("世界配置损坏或版本不兼容。")
    return tables


def worlds(folder, *, playable=False):
    path = folder / LIVE
    if not path.exists():
        return []
    condition = "WHERE status IN ('running','paused','created')" if playable else ""
    with connect(path) as db:
        validate(db)
        return db.execute(
            "SELECT id,name,current_tick,(SELECT count(*) FROM agents WHERE run_id=r.id) "
            f"FROM simulation_runs r {condition} ORDER BY created_at DESC"
        ).fetchall()


def snapshot(source, target):
    if target.exists() or target.is_symlink():
        raise ValueError("请选择新的文件名，不能覆盖现有文件。")
    with connect(source) as src:
        validate(src)
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            staged = Path(tmp) / LIVE
            with closing(sqlite3.connect(staged)) as dest:
                src.backup(dest)
                validate(dest)
            # Exclusive creation also works on removable drives without hard links.
            with target.open("xb") as out, staged.open("rb") as inp:
                shutil.copyfileobj(inp, out)
                out.flush()
                os.fsync(out.fileno())


def backup(folder):
    directory = folder / "Backups"
    directory.mkdir(exist_ok=True)
    path = directory / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".sqlite")
    snapshot(folder / LIVE, path)
    return path


def protect(folder):
    """Called before host startup with host.lock already held."""
    manifest = ROOT.parent / "Release.json"
    version = (
        json.loads(manifest.read_text(encoding="utf8"))["version"]
        if manifest.exists()
        else "dev"
    )
    marker = folder / "save-version.txt"
    changed = not marker.exists() or marker.read_text(encoding="utf8") != version
    if (folder / LIVE).exists():
        if changed:
            backup(folder)
    rows = worlds(folder, playable=True)
    if changed:
        tmp = marker.with_suffix(".tmp")
        tmp.write_text(version, encoding="utf8")
        tmp.replace(marker)
    return rows


def change(folder, key, name=None, *, duplicate=False):
    if name is not None:
        name = name.strip()
        if not name or len(name) > 100 or not name.isprintable():
            raise ValueError("名称需要 1 至 100 个可显示字符。")
    path = folder / LIVE
    backup(folder)
    if duplicate:
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            staged = Path(tmp) / LIVE
            snapshot(path, staged)
            new = _backend("copy", str(staged), key)
            with closing(sqlite3.connect(staged)) as db, db:
                db.execute(
                    "UPDATE simulation_runs SET name=?, created_at=CURRENT_TIMESTAMP WHERE id=?",
                    (name, new),
                )
            replace(folder, staged)
        return
    with closing(sqlite3.connect(path, timeout=0)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN EXCLUSIVE")
        tables = validate(db)
        if name is None:
            db.execute("PRAGMA defer_foreign_keys=ON")
            for table in tables:
                if table != "simulation_runs":
                    db.execute(f'DELETE FROM "{table}" WHERE run_id=?', (key,))
            result = db.execute("DELETE FROM simulation_runs WHERE id=?", (key,))
        else:
            result = db.execute(
                "UPDATE simulation_runs SET name=? WHERE id=?", (name, key)
            )
        if result.rowcount != 1:
            raise ValueError("找不到选定的世界。")


def replace(folder, staged):
    path = folder / LIVE
    with connect(staged) as db:
        validate(db)
    if any((folder / (LIVE + s)).exists() for s in ("-wal", "-shm", "-journal")):
        raise ValueError("数据库日志尚未关闭，请先退出宿主。")
    if path.exists():
        with closing(sqlite3.connect(path, timeout=0)) as db:
            try:
                db.execute("BEGIN EXCLUSIVE")
                db.rollback()
            except sqlite3.DatabaseError as exc:
                # A quarantined damaged file may have no readable SQLite header.
                if exc.sqlite_errorcode not in (
                    sqlite3.SQLITE_NOTADB,
                    sqlite3.SQLITE_CORRUPT,
                ):
                    raise
    staged.replace(path)


def restore(folder, source):
    path = folder / LIVE
    if path.exists() and path.samefile(source):
        raise ValueError("不能将当前存档导入自身。")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        staged = Path(tmp) / LIVE
        snapshot(source, staged)
        with closing(sqlite3.connect(staged)) as db, db:
            if "play_sessions" in validate(db):
                db.execute("DELETE FROM play_sessions")
        if path.exists():
            try:
                backup(folder)
            except (ValueError, sqlite3.DatabaseError) as error:
                if isinstance(error, sqlite3.OperationalError):
                    raise
                shutil.copyfile(path, folder / "Backups" / f"{uuid4().hex}.damaged")
        replace(folder, staged)


def manage(folder):
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk

    root = tk.Tk()
    root.withdraw()
    root.title("小镇 · 世界存档")
    root.minsize(650, 330)
    frame = ttk.Frame(root, padding=18)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="本地世界", font=("Microsoft YaHei UI", 15, "bold")).pack(
        anchor="w"
    )
    table = ttk.Treeview(
        frame, columns=("name", "people", "tick"), show="headings", selectmode="browse"
    )
    for col, label, width in (
        ("name", "世界名称", 320),
        ("people", "居民", 100),
        ("tick", "进度（步）", 110),
    ):
        table.heading(col, text=label)
        table.column(col, width=width)
    table.pack(fill="both", expand=True, pady=12)
    status = tk.StringVar()
    bar = ttk.Frame(frame)
    bar.pack(fill="x")
    ttk.Label(frame, textvariable=status, wraplength=610).pack(anchor="w", pady=(12, 0))

    def refresh():
        table.delete(*table.get_children())
        try:
            rows = worlds(folder)
            for key, name, tick, count in rows:
                table.insert("", "end", iid=key, values=(name, count, tick))
            status.set(
                f"共 {len(rows)} 个世界。修改前会自动备份。导出包含全部私人记录，请妥善保管。"
            )
        except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError):
            status.set("存档损坏、占用或版本不兼容。可选择恢复备份。")

    def click(action):
        try:
            if action in ("复制", "重命名", "删除"):
                if not table.selection():
                    status.set("请先选择一个世界。")
                    return
                key = table.selection()[0]
                old = table.set(key, "name")
                if action == "删除":
                    if not messagebox.askyesno(
                        action,
                        f"删除世界「{old}」及其全部记录？",
                        default="no",
                        parent=root,
                    ):
                        return
                    change(folder, key)
                else:
                    name = simpledialog.askstring(
                        action,
                        "世界名称",
                        initialvalue=old + (" 副本" if action == "复制" else ""),
                        parent=root,
                    )
                    if name is None:
                        return
                    change(folder, key, name, duplicate=action == "复制")
            elif action == "导出全部":
                dest = filedialog.asksaveasfilename(
                    parent=root,
                    title="另存为新文件",
                    defaultextension=".sqlite",
                    initialfile="小镇世界库.sqlite",
                )
                if not dest:
                    return
                snapshot(folder / LIVE, Path(dest))
            else:
                source = filedialog.askopenfilename(
                    parent=root,
                    title=action,
                    initialdir=str(folder / "Backups")
                    if action == "恢复备份"
                    else None,
                    filetypes=[("世界库", "*.sqlite")],
                )
                if not source or not messagebox.askyesno(
                    action,
                    "将替换整个世界库，包括所有世界的私人记录。仅导入可信来源。继续吗？",
                    parent=root,
                    default="no",
                ):
                    return
                restore(folder, Path(source))
            refresh()
            status.set(action + "完成。")
        except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
            messagebox.showerror(
                "操作未完成",
                str(exc)
                if isinstance(exc, ValueError)
                else "请检查存档是否完整、被占用，以及磁盘空间。",
                parent=root,
            )

    for action in ("重命名", "复制", "删除", "导出全部", "导入全部", "恢复备份"):
        ttk.Button(bar, text=action, command=lambda a=action: click(a)).pack(
            side="left", padx=2
        )
    ttk.Button(bar, text="返回", command=root.quit).pack(side="right")
    root.protocol("WM_DELETE_WINDOW", root.quit)
    try:
        with locked(folder):
            refresh()
            root.deiconify()
            root.mainloop()
    except OSError:
        messagebox.showerror(
            "无法管理存档",
            "存档正在使用或目录不可写，请先关闭其他游戏窗口。",
            parent=root,
        )
    finally:
        root.destroy()


if __name__ == "__main__":
    _worker()
