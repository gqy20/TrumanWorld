"""Run a fresh, local heuristic town for the lifetime of the packaged director."""

import argparse
import asyncio
import json
import os
import socket
from contextlib import AsyncExitStack
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import uvicorn
from workbench import verify_workbench

ROOT = Path(__file__).resolve().parents[2]


def verify_reconnect(trace):
    disconnected = frozen = resumed = False
    applied = set()
    acknowledged = set()
    for line in trace.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["event"] == "live.disconnected" and row.get("http_status") == 503:
            disconnected = True
        if row.get("code") == "TW_LIVE_CONNECTION":
            if disconnected and row["stale"] == 1:
                frozen = True
            elif frozen and row["stale"] == 0:
                resumed = True
        if resumed and row.get("code") == "TW_LIVE_APPLIED":
            applied.add(row["request_id"])
        if row["event"] == "live.acknowledged" and row.get("recovered"):
            acknowledged.add(row["request_id"])
    if applied & acknowledged:
        return
    raise RuntimeError(
        f"Missing Live disconnect, resume or acknowledged frame in {trace}"
    )


async def run(
    folder, duration, check_reconnect=False, backend_root=ROOT / "backend", check_workbench=False,
    society=None, record=None, play=None, ai_mode="offline", trial=None,
):
    backend_root = backend_root.resolve()
    if not (backend_root / "app/main.py").is_file():
        raise ValueError(f"Missing backend app in {backend_root}")
    sys.path.insert(0, str(backend_root))
    for key in list(os.environ):
        if key.startswith(("TRUMANWORLD_", "ANTHROPIC_", "OPENAI_")):
            del os.environ[key]
    from app.infra.settings import Settings

    # The application resets running worlds on startup. Never load the developer's database.
    Settings.model_config["env_file"] = None
    database = folder / "live.sqlite"
    # The final tick can hold the writer past SQLite's five-second default.
    # Keep the lock wait below the play client's 15-second request deadline.
    os.environ.update(
        TRUMANWORLD_DATABASE_URL=f"sqlite+aiosqlite:///{database.as_posix()}?timeout=12",
        TRUMANWORLD_AGENT_BACKEND="heuristic",
        TRUMANWORLD_DIRECTOR_BACKEND="heuristic",
        TRUMANWORLD_SCHEDULER_INTERVAL_SECONDS="7",
        TRUMANWORLD_DAY_BOUNDARY_PLANNER_ENABLED="false",
        TRUMANWORLD_DAY_BOUNDARY_PLANNER_FIRST_TICK_ENABLED="false",
        TRUMANWORLD_APP_SETTINGS_FILE=str(folder / "settings.json"),
        TRUMANWORLD_REDIS_URL="redis://127.0.0.1:1/0",
        TRUMANWORLD_LOG_LEVEL="WARNING",
    )
    if play:
        import secrets

        password = secrets.token_urlsafe(32)
        os.environ.update(
            TRUMANWORLD_PLAY_SESSIONS_ENABLED="true",
            TRUMANWORLD_DEMO_ADMIN_PASSWORD=password,
        )
    if trial is not None:
        os.environ.update(
            TRUMANWORLD_DAY_BOUNDARY_PLANNER_ENABLED="true",
            TRUMANWORLD_DAY_BOUNDARY_PLANNER_FIRST_TICK_ENABLED="true",
            TRUMANWORLD_WORLD_SEED="42",
        )
    from app.infra.db import async_engine
    from app.main import app
    if Path(sys.modules["app.main"].__file__).resolve() != backend_root / "app/main.py":
        raise RuntimeError("Loaded a different backend worktree")
    print(f"Live backend: {backend_root}", flush=True)

    if check_reconnect:
        # Only the isolated demo server is interrupted. The simulation continues.
        from fastapi.responses import Response

        polls = 0

        @app.middleware("http")
        async def interrupt_world(request, call_next):
            nonlocal polls
            if request.method == "GET" and request.url.path.endswith("/world"):
                polls += 1
                if polls in (2, 3):
                    return Response(status_code=503)
            return await call_next(request)

    url = async_engine.url
    if url.drivername != "sqlite+aiosqlite" or Path(url.database).resolve() != database:
        raise RuntimeError("Expected an isolated SQLite database")
    async with AsyncExitStack() as stack:
        sock = stack.enter_context(socket.socket())
        if ai_mode != "offline":
            from scripts.town_ai import session

            await stack.enter_async_context(session(ai_mode, trial))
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
            if play:
                os.environ.pop("TRUMANWORLD_DEMO_ADMIN_PASSWORD")
                await asyncio.to_thread(play, api, password)
                return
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
                "-X",
                "utf8",
                str(Path(__file__).with_name("package_demo.py")),
                "launch",
                "--director",
                *(["--society", society] if society else []),
                *(["--record", str(record)] if record else []),
                "--api",
                api,
                "--run-id",
                run_id,
                "--duration",
                str(duration),
                env=dict(
                    os.environ,
                    TRUMANWORLD_DEMO_RUN=f"{api}/runs/{run_id}",
                    TRUMANWORLD_VERIFY_WORKBENCH=str(int(check_workbench)),
                ),
                stdout=asyncio.subprocess.PIPE if check_reconnect or check_workbench else None,
            )
            output, _ = await process.communicate()
            if output:
                print(output.decode().strip(), flush=True)
            if process.returncode:
                raise RuntimeError("Packaged Live director failed")
            if check_reconnect or check_workbench:
                trace = Path(output.decode().splitlines()[0]) / "events.jsonl"
                if check_reconnect:
                    verify_reconnect(trace)
                if check_workbench:
                    verify_workbench(trace)
        finally:
            server.should_exit = True
            try:
                await task
            finally:
                await async_engine.dispose()


if __name__ == "__main__":
    from package_demo import SOCIETY_TABS

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--society", choices=SOCIETY_TABS, help="Open a town society tab")
    parser.add_argument("--backend-root", type=Path, default=ROOT / "backend",
                        help="Trusted backend directory in a parallel Git worktree")
    parser.add_argument(
        "--duration", type=int, default=0, help="Offscreen smoke test seconds"
    )
    parser.add_argument(
        "--verify-reconnect",
        action="store_true",
        help="Interrupt two world polls and check the packaged client recovers",
    )
    parser.add_argument(
        "--verify-workbench", action="store_true",
        help="Exercise the isolated director and verify a cafe closure in the world",
    )
    parser.add_argument(
        "--verify-controls", action="store_true",
        help="Verify closure, pause, cancellation, one tick, 2x resume and timeline in a fresh demo",
    )
    parser.add_argument(
        "--record", type=Path, help="New MP4 path for timed UE viewport recording"
    )
    args = parser.parse_args()
    if args.record and args.duration <= 0:
        parser.error("--record requires --duration")
    if args.verify_controls and (args.duration < 35 or args.verify_reconnect):
        parser.error("--verify-controls needs at least 35 seconds without fault injection")
    if args.verify_workbench and args.duration < 15:
        parser.error("--verify-workbench needs --duration of at least 15 seconds")
    if args.verify_reconnect and args.duration < 10:
        parser.error("--verify-reconnect needs --duration of at least 10 seconds")
    if args.duration < 0:
        parser.error("duration cannot be negative")
    temp = ROOT / "build/temp"
    temp.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="TrumanWorld-", dir=temp) as tmp:
        asyncio.run(
            run(
                Path(tmp).resolve(),
                args.duration,
                args.verify_reconnect,
                args.backend_root,
                2 if args.verify_controls else int(args.verify_workbench),
                args.society, args.record,
            )
        )
