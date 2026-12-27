"""Standalone Win64 launcher. Only the packaged game writes session evidence."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import package_demo as demo

ROOT = Path(__file__).resolve().parents[3]
RELEASE = "Release.json"


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def version(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:12]


def verify(root):
    root = root.resolve()
    release = demo.read(root / RELEASE)
    files = release["files"]
    if "Launch.cmd" not in files or version(files) != release["version"]:
        raise ValueError("Invalid release manifest")
    for name, expected in files.items():
        path = root / name
        if (
            path.resolve() != path
            or not path.is_relative_to(root)
            or path.relative_to(root).as_posix() != name
            or not path.is_file()
            or checksum(path) != expected
        ):
            raise ValueError(f"Missing or damaged release file: {name}")
    return files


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
        for name in (*verify(source), RELEASE):
            dest = staging / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / name, dest)
        verify(staging)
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
    build = demo.read(ROOT / RELEASE)["version"]
    app.title(f"Truman World  ·  海湾小镇  ·  {build}")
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
    mode = tk.StringVar(value="town")
    for value, label in (
        ("town", "本机游戏"),
        ("story", "离线演示"),
        ("director", "自由导演"),
        ("live", "Live 连接"),
    ):
        ttk.Radiobutton(modes, text=label, variable=mode, value=value).pack(
            side="left", padx=8
        )
    from packaged_play import QUALITY, RESOLUTIONS

    display = ttk.Frame(panel)
    display.pack(fill="x", pady=(0, 12))
    controls = []
    for label, choices, default in (
        ("分辨率", RESOLUTIONS, 0),
        ("画质", ("低", "中", "高", "极高"), 1),
        ("帧率上限", ("30", "60"), 1),
    ):
        ttk.Label(display, text=label).pack(side="left")
        control = ttk.Combobox(display, values=choices, state="readonly", width=11)
        control.current(default)
        control.pack(side="left", padx=(4, 10))
        controls.append(control)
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
        for control in controls:
            control.configure(state="readonly" if mode.get() == "town" else "disabled")
        for field in fields:
            field.configure(state="normal" if mode.get() == "live" else "disabled")
        status.set(
            {
                "town": "本机存档，选择观察者、楚门或导演。无需联网。",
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
            if mode.get() == "town":
                cmd = [
                    ROOT / "Client/Python/python.exe",
                    "-EsSB",
                    "-X",
                    "utf8",
                    ROOT / "Client/tools/unreal/packaged_play.py",
                    "--resolution",
                    controls[0].get(),
                    "--quality",
                    QUALITY[controls[1].current()],
                    "--fps",
                    controls[2].get(),
                ]
                task = pool.submit(
                    subprocess.run,
                    cmd,
                    cwd=ROOT,
                    check=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            else:
                opts = options(mode.get(), fields[0].get(), fields[1].get())
                task = pool.submit(demo.launch, opts)
        except ValueError:
            status.set("请检查 API 地址和运行 UUID，不要填写凭据或查询参数。")
            return
        start.configure(state="disabled")
        status.set("正在启动小镇…")
        app.iconify()
        app.after(300, finish, task)

    def evidence():
        path = demo.user_dir() / "Saved/Automation/runs"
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
            verify(ROOT)
            if not (ROOT / "TrumanWorldUE/Binaries/Win64/TrumanWorldUE.exe").is_file():
                raise FileNotFoundError("Missing game binary")
            demo.read(ROOT / "scene.json")
            demo.read(ROOT / "bridge.json")
            demo.read(demo.snapshot.MAP)
            demo.snapshot.town_layout()
        window("--check" in sys.argv)
