"""Seeded 30-resident comparison with one shared, append-only model budget."""

import argparse
import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import re
from time import perf_counter

from scripts.social_week import offline_settings


def trial_dir(root, name):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name):
        raise ValueError("Use a simple experiment name")
    return root / "build" / "town-ai" / name


def summarize(folder):
    frames = sorted(folder.glob("[0-9]*.json"))
    first = json.loads(frames[0].read_text(encoding="utf8"))
    last = json.loads(frames[-1].read_text(encoding="utf8"))
    events = {}
    for path in frames:
        for item in json.loads(path.read_text(encoding="utf8"))["recent_events"]:
            events[item["id"]] = item["event_type"]
    return dict(
        start=first["world_time"],
        end=last["world_time"],
        tick=last["tick"],
        residents=dict(Counter(a["tier"] for a in first["town_society"]["residents"])),
        events=dict(Counter(events.values())),
        shops=[
            {k: shop.get(k) for k in ("sales", "served", "wages", "lost", "stock")}
            for shop in last["town_society"]["businesses"]
        ],
    )


async def run(output, mode, steps, seed):
    offline_settings()
    os.environ.update(
        TRUMANWORLD_WORLD_SEED=str(seed),
        TRUMANWORLD_DAY_BOUNDARY_PLANNER_ENABLED="true",
        TRUMANWORLD_DAY_BOUNDARY_PLANNER_FIRST_TICK_ENABLED="true",
    )
    from app.infra.settings import Settings

    Settings.model_config["env_file"] = None
    from scripts.town_replay import capture

    suffix = "" if seed == 42 else f"-seed{seed}"
    folder = output / "isolated" / f"{mode}-{steps}{suffix}"
    started = perf_counter()
    if folder.exists() or folder.with_suffix(".json").exists():
        raise FileExistsError(f"Trial already exists: {folder}")
    # Sleeping can advance many ticks in one call. Stop at the requested world time.
    options = dict(controlled=False, ordinary=24, isolated=True, through=steps)
    if mode == "offline":
        memories = await capture(folder, steps, 5, **options)
    else:
        from scripts.town_ai import session

        async with session(mode, output) as brain:
            memories = await capture(folder, steps, 5, ask=brain.calls, **options)
    result = dict(
        mode=mode,
        seed=seed,
        memories=memories,
        elapsed_s=round(perf_counter() - started, 2),
        usage={"requests": 0} if mode == "offline" else brain.usage,
        **summarize(folder),
    )
    (folder.with_suffix(".json")).write_text(json.dumps(result, indent=2), encoding="utf8")
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("offline", "hybrid", "full"), default="offline")
    parser.add_argument("--trial", required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--steps", type=int, choices=(1, 24, 288, 312, 1440), default=24)
    args = parser.parse_args()
    asyncio.run(
        run(
            trial_dir(Path(__file__).resolve().parents[2], args.trial),
            args.mode,
            args.steps,
            args.seed,
        )
    )
