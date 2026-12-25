"""TrumanWorld 单机版启动器：起 FastAPI 服务并自动打开浏览器。

数据（SQLite 数据库）写入 %LOCALAPPDATA%/TrumanWorld；
agents/scenarios/webui 等只读资源随包分发在 exe 旁。
"""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _bundle_root() -> Path:
    if getattr(sys, "frozen", False):
        # onedir 模式：agents/scenarios/webui 等 datas 由 PyInstaller 放进 _internal
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def main() -> None:
    root = _bundle_root()
    data_dir = Path(os.environ.get("LOCALAPPDATA") or root) / "TrumanWorld"
    data_dir.mkdir(parents=True, exist_ok=True)

    defaults = {
        "TRUMANWORLD_APP_ENV": "development",
        "TRUMANWORLD_PROJECT_ROOT": str(root),
        "TRUMANWORLD_DATABASE_URL": f"sqlite+aiosqlite:///{(data_dir / 'trumanworld.db').as_posix()}",
        "TRUMANWORLD_STATIC_DIR": str(root / "webui"),
        "TRUMANWORLD_LOG_LEVEL": "INFO",
    }
    for key, value in defaults.items():
        os.environ.setdefault(key, value)

    # 设置界面保存的配置注入环境变量（优先级高于 .env，低于系统环境变量）
    settings_file = data_dir / "settings.json"
    os.environ.setdefault("TRUMANWORLD_APP_SETTINGS_FILE", str(settings_file))
    if settings_file.is_file():
        try:
            saved = json.loads(settings_file.read_text(encoding="utf-8"))
            for key, value in saved.items():
                if isinstance(value, (str, int, float)) and str(value) != "":
                    os.environ.setdefault(f"TRUMANWORLD_{key.upper()}", str(value))
        except (OSError, ValueError):
            pass

    port = int(os.environ.get("TRUMANWORLD_PORT") or _free_port())

    import uvicorn

    from app.main import app  # env 就绪后再导入，settings 只读一次

    url = f"http://127.0.0.1:{port}/"
    threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    print(f"楚门世界正在运行: {url}  （关闭此窗口即退出）")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
