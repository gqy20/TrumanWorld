"""Standalone Win64 launcher. Only the packaged game writes session evidence."""

import os
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import package_demo as demo

ROOT = Path(__file__).resolve().parents[3]


def options(mode, api, run_id):
    args = ["launch", "--package", str(ROOT)]
    if mode == "live":
        url = urlsplit(api.strip())
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or url.port == 0
            or any(c.isspace() or c == "\\" for c in api.strip())
        ):
            raise ValueError("请输入无凭据、查询参数或片段的 HTTP(S) 地址。")
        args.extend(["--run-id", str(UUID(run_id.strip())), "--api", api.strip()])
    args.append("--story" if mode == "story" else "--director")
    return demo.parse_args(args)


def install(source, programs, menu):
    target = programs / "TrumanWorld"
    shortcut = menu / "Truman World.cmd"
    if target.exists() or shortcut.exists():
        raise FileExistsError(
            f"Existing install or shortcut. Check {target} and {shortcut}"
        )
    if source.resolve() in target.resolve().parents:
        raise ValueError("Move the installer outside the installation directory first")
    programs.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=programs) as folder:
        staging = Path(folder)
        for name in ("Client", "Engine", "TrumanWorldUE"):
            shutil.copytree(
                source / name,
                staging / name,
                ignore=shutil.ignore_patterns("*.pdb", "Saved"),
            )
        for name in (
            "Launch.cmd",
            "StartDemo.cmd",
            "Director.cmd",
            "TrumanWorldUE.exe",
            "scene.json",
            "bridge.json",
            "NOTICES.txt",
        ):
            if name != "NOTICES.txt" or (source / name).exists():
                shutil.copy2(source / name, staging)
        staging.rename(target)
    menu.mkdir(parents=True, exist_ok=True)
    with shortcut.open("x", encoding="ascii") as out:
        out.write('@call "%LOCALAPPDATA%\\Programs\\TrumanWorld\\Launch.cmd"\n')
    print(f"Installed: {target}\nStart menu: {shortcut}")


def window(check=False):
    import tkinter as tk
    from tkinter import ttk

    app = tk.Tk()
    if check:
        app.withdraw()
    app.title("Truman World  ·  海湾小镇")
    app.resizable(False, False)
    panel = ttk.Frame(app, padding=(30, 22))
    panel.pack()
    ttk.Label(panel, text="海湾小镇", font=("Microsoft YaHei UI", 20, "bold")).pack(
        anchor="w"
    )
    ttk.Label(panel, text="TRUMAN WORLD    /    WIN64", foreground="#366869").pack(
        anchor="w"
    )
    modes = ttk.Frame(panel)
    modes.pack(fill="x", pady=18)
    mode = tk.StringVar(value="story")
    for value, label in (
        ("story", "离线演示"),
        ("director", "自由导演"),
        ("live", "Live 连接"),
    ):
        ttk.Radiobutton(modes, text=label, variable=mode, value=value).pack(
            side="left", padx=8
        )
    fields = []
    for label, value in (
        ("后端 API 地址", "http://127.0.0.1:18080/api"),
        ("运行 ID（UUID）", ""),
    ):
        ttk.Label(panel, text=label).pack(anchor="w")
        entry = ttk.Entry(panel, width=52)
        entry.insert(0, value)
        entry.pack(fill="x", pady=(4, 12))
        fields.append(entry)
    status = tk.StringVar()
    ttk.Label(panel, textvariable=status, wraplength=390).pack(anchor="w", pady=6)
    pool = ThreadPoolExecutor(max_workers=1)

    def selection(*_):
        for field in fields:
            field.configure(state="normal" if mode.get() == "live" else "disabled")
        status.set(
            {
                "story": "10 分钟演示，无需后端。",
                "director": "离线自由探索，H 切换界面。",
                "live": "只读连接现有世界。配置仅保留到窗口关闭。",
            }[mode.get()]
        )

    def finish(task):
        if not task.done():
            app.after(300, finish, task)
            return
        start.configure(state="normal")
        if task.exception():
            status.set("启动或运行失败，请检查连接、地图与运行日志。")
        else:
            status.set("本次运行已结束。")
        app.deiconify()

    def play():
        try:
            opts = options(mode.get(), fields[0].get(), fields[1].get())
        except ValueError:
            status.set("请检查 API 地址和运行 UUID，不要填写凭据或查询参数。")
            return
        start.configure(state="disabled")
        status.set("正在启动小镇…")
        app.iconify()
        app.after(300, finish, pool.submit(demo.launch, opts))

    def evidence():
        path = Path(os.environ["LOCALAPPDATA"]) / "TrumanWorldUE/Saved/Automation/runs"
        if path.is_dir():
            os.startfile(path)
        else:
            status.set("尚无运行日志。")

    start = ttk.Button(panel, text="进入小镇", command=play)
    start.pack(fill="x", pady=(10, 0), ipady=5)
    ttk.Button(panel, text="打开运行日志目录", command=evidence).pack(pady=(8, 0))
    mode.trace_add("write", selection)
    selection()
    if check:
        app.update_idletasks()
        app.destroy()
        return
    app.mainloop()


if __name__ == "__main__":
    if "--install" in sys.argv:
        install(
            ROOT,
            Path(os.environ["LOCALAPPDATA"]) / "Programs",
            Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs",
        )
    else:
        if "--check" in sys.argv:
            if not (ROOT / "TrumanWorldUE/Binaries/Win64/TrumanWorldUE.exe").is_file():
                raise FileNotFoundError("Missing game binary")
            demo.read(ROOT / "scene.json")
            demo.read(ROOT / "bridge.json")
            demo.read(demo.snapshot.MAP)
            demo.snapshot.town_layout()
        window("--check" in sys.argv)
