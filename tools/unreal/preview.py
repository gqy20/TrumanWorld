"""Desktop entry for the offline Windows preview."""

import ctypes
from uuid import UUID
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import client
import packaged_play as game
import package_demo as demo


def display(value):
    if not re.fullmatch("[0-2][0-3][01]", value):
        raise ValueError("显示配置无效")
    size, quality, fps = map(int, value)
    return [
        "--resolution",
        game.RESOLUTIONS[size],
        "--quality",
        game.QUALITY[quality],
        "--fps",
        ("30", "60")[fps],
    ]


def preset():
    class Memory(ctypes.Structure):
        _fields_ = [
            ("size", ctypes.c_ulong),
            ("used", ctypes.c_ulong),
            ("total", ctypes.c_uint64),
            ("remaining", ctypes.c_uint64 * 6),
        ]

    mem = Memory()
    mem.size = ctypes.sizeof(mem)
    low = (
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
        and mem.total < 12 * 2**30
    )
    return "000" if low else "011"


def preflight(saved):
    saved.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(saved).free < 512 * 1024**2:
        raise ValueError("存档盘可用空间不足，请至少留出 512 MB。")
    if not demo.game_executable(game.ROOT).is_file():
        raise ValueError("找不到游戏程序。请完整解压发行包。")
    # Probe a hardware device at D3D feature level 11.0 without retaining it.
    iid = UUID("189819f1-1db6-4b57-be54-1821339b85f7").bytes_le
    if ctypes.WinDLL("d3d12").D3D12CreateDevice(None, 0xB000, iid, None) < 0:
        raise ValueError("未能创建 D3D12 设备。请检查显卡驱动。")
    ctypes.WinDLL("vcruntime140_1")


def launch(saved, prefs, mode):
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("Truman World")
    root.overrideredirect(True)
    root.geometry(
        "540x206+%d+%d"
        % (
            (root.winfo_screenwidth() - 540) // 2,
            (root.winfo_screenheight() - 206) // 2,
        )
    )
    root.configure(bg="#102e35")

    def line(text, size, color, top):
        label = tk.Label(
            root, text=text, fg=color, bg="#102e35", font=("Microsoft YaHei UI", size)
        )
        label.pack(anchor="w", padx=35, pady=(top, 0))
        return label

    line("T R U M A N    /    W O R L D       +       0.1.0-alpha.1", 10, "#ffda75", 24)
    line("海滨小镇", 24, "#f9f4dc", 6)
    status = line("正在打开本地世界…", 12, "#b5d5cd", 10)
    bar = ttk.Progressbar(root, length=468, mode="indeterminate")
    bar.pack(pady=16)
    bar.start(18)
    root.update()
    with tempfile.TemporaryDirectory(dir=saved) as folder:
        request = Path(folder) / "request"
        env = dict(os.environ, TW_PREVIEW=folder, TW_DISPLAY=prefs)
        script = Path(__file__).with_name("packaged_play.py")
        args = [
            game.ROOT / "Client/Python/python.exe",
            "-EsSB",
            "-X",
            "utf8",
            script,
            *display(prefs),
        ]
        if mode == "story":
            args = [*args[:4], Path(__file__), "story"]
        try:
            with (saved / "startup.log").open("wb") as stream:
                proc = subprocess.Popen(
                    args,
                    env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                )

                def update():
                    if proc.poll() is not None:
                        root.quit()
                        return
                    marker = Path(folder) / "stage"
                    if marker.exists():
                        try:
                            current = Path(marker.read_text(encoding="utf8"))
                            if (current / "choice.txt").exists() or (
                                current / "return.txt"
                            ).exists():
                                status.configure(text="正在切换场景…")
                                if root.state() == "withdrawn":
                                    root.deiconify()
                            elif (current / "ready.txt").exists():
                                root.withdraw()
                            else:
                                status.configure(
                                    text="正在进入小镇…"
                                    if (current / "scene.json").exists()
                                    and not (current / "slots.txt").exists()
                                    else "正在加载海岛与居民…"
                                )
                                if root.state() == "withdrawn":
                                    root.deiconify()
                        except OSError:
                            pass
                    elif root.state() == "withdrawn":
                        status.configure(text="正在切换场景…")
                        root.deiconify()
                    root.after(200, update)

                root.after(200, update)
                root.mainloop()
            if proc.returncode:
                raise RuntimeError(
                    "本机世界启动或运行失败。请检查存档占用、运行库及显卡驱动。"
                )
            return request.read_text(encoding="ascii") if request.exists() else "quit"
        finally:
            root.destroy()


def main():
    from tkinter import messagebox
    from world_saves import manage

    saved = demo.user_dir() / "Saved"
    prefs = saved / "display.txt"
    mode = "town"
    while True:
        try:
            preflight(saved)
            if mode == "manage":
                manage(saved / "LocalWorlds")
            request = launch(
                saved,
                prefs.read_text(encoding="ascii") if prefs.exists() else preset(),
                mode,
            )
            if request == "story" or request == "manage":
                mode = request
            elif request.startswith("display "):
                value = request[8:]
                display(value)
                tmp = prefs.with_suffix(".tmp")
                tmp.write_text(value, encoding="ascii")
                tmp.replace(prefs)
                mode = "town"
            elif mode == "story":
                mode = "town"
            else:
                return
        except (OSError, ValueError, RuntimeError) as exc:
            mode = "town"
            answer = messagebox.askyesnocancel(
                "Truman World",
                f"{exc}\\n诊断目录  {saved}\\n\\n是 · 低画质重试    否 · 管理备份    取消 · 退出",
            )
            if answer is None:
                return
            if answer:
                if not saved.is_dir():
                    return
                prefs.write_text("000", encoding="ascii")
            else:
                manage(saved / "LocalWorlds")


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["story"]:
        demo.launch(client.options("story", "", ""))
    else:
        main()
