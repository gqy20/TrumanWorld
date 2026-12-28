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
    if not re.fullmatch("[0-3][0-3][01]", value):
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
    if low:
        return "000"
    screen = ctypes.windll.user32.GetSystemMetrics
    if screen(0) >= 1920 and screen(1) >= 1080:
        return "221"
    return "011"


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


def loading_title(current):
    if (current / "return.txt").exists():
        return "正在保存进度，返回主菜单…"
    if (current / "choice.txt").exists():
        return "正在准备本地世界…"
    if (current / "ready.txt").exists():
        return None
    if (current / "slots.txt").exists():
        return "正在加载海岛与主菜单…"
    return "正在进入小镇…" if (current / "scene.json").exists() else "正在安排居民日程…"


def launch(saved, prefs, mode):
    import tkinter as tk

    root = tk.Tk()
    root.title("Truman World")
    root.overrideredirect(True)
    # UE creates a black swap chain before the first scene receipt.
    root.attributes("-topmost", True)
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

    line("T R U M A N    /    W O R L D       +       0.1.0-alpha.3", 10, "#ffda75", 24)
    line("海滨小镇", 24, "#f9f4dc", 6)
    status = line("正在打开本地世界…", 12, "#b5d5cd", 10)
    bar = tk.Canvas(root, width=468, height=4, highlightthickness=0, bg="#245158")
    bar.pack(pady=16)
    light = bar.create_rectangle(0, 0, 82, 4, fill="#ffda75", outline="")

    fading = False

    def animate(step=0):
        if fading and root.state() != "withdrawn":
            alpha = float(root.attributes("-alpha")) - 0.12
            if alpha <= 0:
                root.withdraw()
            else:
                root.attributes("-alpha", alpha)
        if root.state() != "withdrawn":
            x = 386 - abs(step - 386)
            bar.coords(light, x, 0, x + 82, 4)
        root.after(32, animate, (step + 8) % 772)

    animate()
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
                    nonlocal fading
                    if proc.poll() is not None:
                        root.quit()
                        return
                    marker = Path(folder) / "stage"
                    if marker.exists():
                        try:
                            title = loading_title(Path(marker.read_text(encoding="utf8")))
                            fading = title is None
                            if title:
                                root.attributes("-alpha", 1.0)
                                status.configure(text=title)
                                if root.state() == "withdrawn":
                                    root.deiconify()
                                    root.lift()
                        except OSError:
                            pass
                    elif root.state() == "withdrawn":
                        fading = False
                        root.attributes("-alpha", 1.0)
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
