"""Run a fresh, local heuristic town for the lifetime of the packaged director."""

import argparse
import asyncio
import os
import socket
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[2]


async def run(folder, duration):
    sys.path.insert(0, str(ROOT / "backend"))
    for key in list(os.environ):
        if key.startswith(("TRUMANWORLD_", "ANTHROPIC_", "OPENAI_")):
            del os.environ[key]
    from app.infra.settings import Settings

    # The application resets running worlds on startup. Never load the developer's database.
    Settings.model_config["env_file"] = None
    database = folder / "live.sqlite"
    os.environ.update(
        TRUMANWORLD_DATABASE_URL=f"sqlite+aiosqlite:///{database.as_posix()}",
        TRUMANWORLD_AGENT_BACKEND="heuristic",
        TRUMANWORLD_DIRECTOR_BACKEND="heuristic",
        TRUMANWORLD_SCHEDULER_INTERVAL_SECONDS="7",
        TRUMANWORLD_DAY_BOUNDARY_PLANNER_ENABLED="false",
        TRUMANWORLD_DAY_BOUNDARY_PLANNER_FIRST_TICK_ENABLED="false",
        TRUMANWORLD_APP_SETTINGS_FILE=str(folder / "settings.json"),
        TRUMANWORLD_REDIS_URL="redis://127.0.0.1:1/0",
        TRUMANWORLD_LOG_LEVEL="WARNING",
    )
    from app.infra.db import async_engine
    from app.main import app

    url = async_engine.url
    if url.drivername != "sqlite+aiosqlite" or Path(url.database).resolve() != database:
        raise RuntimeError("Expected an isolated SQLite database")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        api = f"http://127.0.0.1:{sock.getsockname()[1]}/api"
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="warning", access_log=False)
        )
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(45):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("Local simulation failed to start")
                    await asyncio.sleep(0.1)
            async with httpx.AsyncClient(trust_env=False, timeout=60) as client:
                response = await client.post(
                    f"{api}/runs",
                    json={
                        "name": "Live Demo",
                        "scenario_type": "narrative_world",
                        "auto_start": True,
                    },
                )
                run_id = response.raise_for_status().json()["id"]
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                str(Path(__file__).with_name("package_demo.py")),
                "launch",
                "--director",
                "--api",
                api,
                "--run-id",
                run_id,
                "--duration",
                str(duration),
            )
            if await process.wait():
                raise RuntimeError("Packaged Live director failed")
        finally:
            server.should_exit = True
            await task
            await async_engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--duration", type=int, default=0, help="Offscreen smoke test seconds"
    )
    args = parser.parse_args()
    if args.duration < 0:
        parser.error("duration cannot be negative")
    with TemporaryDirectory(prefix="TrumanWorld-") as tmp:
        asyncio.run(run(Path(tmp).resolve(), args.duration))
