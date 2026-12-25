# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec：TrumanWorld 单机包（Windows onedir）。"""
from pathlib import Path

REPO = Path(SPECPATH).resolve().parent
BACKEND = REPO / "backend"
FRONTEND_OUT = REPO / "frontend" / "out"

datas = [
    # app 包内的提示词与场景资源（相对 __file__ 加载，必须落到 _internal 对应位置）
    (str(BACKEND / "app" / "agent" / "prompts"), "app/agent/prompts"),
    (str(BACKEND / "app" / "scenario" / "bundle_world"), "app/scenario/bundle_world"),
    # 声明式内容随包分发到 exe 旁（project_root 指向 exe 目录）
    (str(REPO / "agents"), "agents"),
    (str(REPO / "scenarios"), "scenarios"),
    # 静态前端
    (str(FRONTEND_OUT), "webui"),
]

a = Analysis(
    [str(REPO / "packaging" / "launcher.py")],
    pathex=[str(BACKEND)],
    datas=datas,
    hiddenimports=[
        # uvicorn 的动态加载模块
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.loops.asyncio",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.http.h11_impl",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan.on",
        "uvicorn.lifespan.off",
        # SQLAlchemy 方言按字符串动态加载
        "sqlalchemy.dialects.sqlite",
        "aiosqlite",
    ],
    excludes=[
        # 打包版默认 langgraph/heuristic，不需要这些
        "claude_agent_sdk",
        "psycopg",
        "psycopg_binary",
        "redis",
        "pytest",
        "tkinter",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TrumanWorld",
    debug=False,
    console=True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="TrumanWorld",
)
