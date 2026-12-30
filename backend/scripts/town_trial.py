"""Seeded 30-resident comparison with one shared, append-only model budget."""

import argparse
import asyncio
from collections import Counter, defaultdict
from contextlib import closing, contextmanager, nullcontext
import json
import os
from pathlib import Path
import re
import sqlite3
from time import perf_counter

import psutil

from scripts.social_week import offline_settings


def trial_dir(root, name, study=""):
    for label in (name, study) if study else (name,):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", label):
            raise ValueError("Use a simple experiment name")
    base = root / "build" / "town-ai"
    return base / "studies" / study / name if study else base / name


@contextmanager
def registered(output):
    output.mkdir(parents=True, exist_ok=True)
    worker = output / "worker.json"
    proc = psutil.Process()
    with worker.open("x", encoding="utf8") as f:
        json.dump({"pid": proc.pid, "started": proc.create_time()}, f)
    try:
        yield
    finally:
        worker.unlink()


def summarize(folder, action_changes=None):
    pending = dict(action_changes or {})
    outcomes = dict(observed=0, listening=0, encounter=0, other=0)
    receipts = defaultdict(Counter)
    public_matches = {}
    tracking = {}
    visits = {}
    previous_tick = None
    frames = sorted(folder.glob("[0-9]*.json"))
    first = json.loads(frames[0].read_bytes())
    opening = {s["id"]: s["balance"] for s in first["town_society"]["businesses"]}
    events = Counter()
    seen = set()
    days = []
    start = first
    work = 0
    lines = Counter()
    speakers = defaultdict(set)
    dialogues = defaultdict(Counter)
    last_opening = {}
    all_lines = set()
    repeat_opportunities = repeat_starts = unthreaded = 0
    for path in frames:
        frame = json.loads(path.read_bytes())
        # The next public frame may be many clock steps later after sleep.
        if previous_tick is not None and previous_tick in pending:
            actors = {a["config_id"]: a["id"] for a in frame["agents"]}
            for change in pending.pop(previous_tick):
                actor = actors[change.role]
                actions = [
                    e
                    for e in frame["recent_events"]
                    if e["tick_no"] == frame["tick"] and e["actor_agent_id"] == actor
                ]
                kinds = {e["event_type"] for e in actions}
                log = receipts[change.kind]
                log["chosen"] += 1
                public = next((event for event in actions if change.matches(event)), None)
                if public:
                    status = "observed"
                    verbatim = bool(
                        change.message and public["payload"].get("message") == change.message
                    )
                    if verbatim:
                        log["verbatim"] += 1
                    public_matches[public["id"]] = [change.kind, verbatim]
                    field = {"move": "movement_id", "start_activity": "activity_id"}.get(
                        change.action
                    )
                    if field and (link := public["payload"].get(field)):
                        tracking[actor, field, link] = change
                elif "listen" in kinds:
                    status = "listening"
                elif "encounter_resolved" in kinds:
                    status = "encounter"
                else:
                    status = "other"
                log[status] += 1
                if change.action == "talk" and status in ("other", "encounter"):
                    peer_events = {
                        e["event_type"]
                        for e in frame["recent_events"]
                        if e["tick_no"] == frame["tick"] and e["actor_agent_id"] == change.peer
                    }
                    if peer_events.intersection({"move", "work", "activity_started"}):
                        log["peer_acted"] += 1
                if change.type_changed:
                    outcomes[status] += 1
        previous_tick = frame["tick"]
        shops = frame["town_society"]["businesses"]
        for shop in shops:
            balance = opening[shop["id"]] + shop["sales"] - shop["costs"] - shop["wages"]
            if shop["balance"] != balance:
                raise ValueError(f"Business balance mismatch at tick {frame['tick']}")
        for item in frame["recent_events"]:
            if item["id"] in seen:
                continue
            seen.add(item["id"])
            kind = item["event_type"]
            events[kind] += 1
            if kind in ("movement_paused", "activity_interrupted"):
                field = "movement_id" if kind == "movement_paused" else "activity_id"
                link = (item["actor_agent_id"], field, item["payload"].get(field))
                if interrupted := tracking.get(link):
                    receipts[interrupted.kind][kind] += 1
                    if kind == "activity_interrupted":
                        tracking.pop(link)
            if kind in ("move_arrived", "activity_completed"):
                field = "movement_id" if kind == "move_arrived" else "activity_id"
                actor = item["actor_agent_id"]
                change = tracking.get((actor, field, item["payload"].get(field)))
                if change and (
                    change.target == item["payload"].get("to_location_id")
                    if kind == "move_arrived"
                    else change.activity == item["payload"].get("activity_type")
                ):
                    tracking.pop((actor, field, item["payload"][field]))
                    receipts[change.kind]["completed"] += 1
                    if change.kind == "visit":
                        visits[actor] = (change.peer, change.target, item["tick_no"], {})
            if kind == "work":
                work += 1
            elif kind == "speech":
                payload = item["payload"]
                message = payload["message"]
                actor = item["actor_agent_id"]
                peer = item.get("target_agent_id")
                # Older archives can contain a line without a session. Never pair such lines.
                conversation = payload.get("conversation_id")
                if not conversation:
                    conversation = ("speech", item["id"])
                    unthreaded += 1
                for visitor, other in ((actor, peer), (peer, actor)):
                    if visitor in visits:
                        wanted, place, arrival, chats = visits[visitor]
                        if (
                            other == wanted
                            and item.get("location_id") == place
                            and 0 <= item["tick_no"] - arrival <= 12
                        ):
                            if not chats:
                                receipts["visit"]["met_within_hour"] += 1
                            speakers_here = chats.setdefault(conversation, set())
                            speakers_here.add(actor)
                            if len(speakers_here) == 2:
                                receipts["visit"]["two_way_within_hour"] += 1
                                visits.pop(visitor)
                lines[message] += 1
                all_lines.add(message)
                speakers[conversation].add(actor)
                # A conversation may cross the 06:00 daily cut.
                turns = dialogues[conversation]
                if not turns and item.get("target_agent_id") and item.get("location_id"):
                    key = (actor, item["target_agent_id"], item["location_id"])
                    if key in last_opening:
                        repeat_opportunities += 1
                        repeat_starts += last_opening[key] == message
                    last_opening[key] = message
                turns[actor] += 1
        if frame["tick"] and (frame["tick"] % 288 == 0 or path == frames[-1]):
            previous = {s["id"]: s["sales"] for s in start["town_society"]["businesses"]}
            days.append(
                dict(
                    start=start["world_time"],
                    end=frame["world_time"],
                    work=work,
                    speech=lines.total(),
                    unique_lines=len(lines),
                    conversations=len(speakers),
                    two_way=sum(len(group) > 1 for group in speakers.values()),
                    sales={s["name"]: s["sales"] - previous[s["id"]] for s in shops},
                )
            )
            start = frame
            work = 0
            lines.clear()
            speakers.clear()
    if pending:
        raise ValueError("Missing public frames for changed actions")
    return dict(
        unthreaded=unthreaded,
        action_outcomes=outcomes,
        receipts=receipts,
        public_matches=public_matches,
        start=first["world_time"],
        end=frame["world_time"],
        tick=frame["tick"],
        frames=len(frames),
        days=days,
        dialogue=dict(
            unique_lines=len(all_lines),
            conversations=len(dialogues),
            two_way=sum(len(turns) > 1 for turns in dialogues.values()),
            three_plus=sum(len(turns) > 1 and turns.total() >= 3 for turns in dialogues.values()),
            repeat_opportunities=repeat_opportunities,
            repeat_starts=repeat_starts,
        ),
        residents=dict(Counter(a["tier"] for a in first["town_society"]["residents"])),
        events=dict(events),
        shops=[
            {
                k: shop[k]
                for k in ("sales", "served", "wages", "lost", "stock", "arrears", "balance")
            }
            for shop in shops
        ],
    )


async def run(output, mode, steps, seed, budget_usd, *, shared=False, use_focus=True):
    offline_settings()
    os.environ.update(
        TRUMANWORLD_WORLD_SEED=str(seed),
        TRUMANWORLD_DAY_BOUNDARY_PLANNER_ENABLED="true",
        TRUMANWORLD_DAY_BOUNDARY_PLANNER_FIRST_TICK_ENABLED="true",
    )
    from app.infra.settings import Settings

    Settings.model_config["env_file"] = None
    from app.infra.settings import get_settings

    if get_settings().world_seed != seed:
        raise ValueError("Configured world seed does not match the study")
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

        from scripts.town_api import LIMIT, StudyBudget

        limit = budget_usd * 1_000_000_000
        output.parent.mkdir(parents=True, exist_ok=True)
        path = output.parent / "budget.sqlite"
        with closing(sqlite3.connect(path, timeout=30)) if shared else nullcontext() as db:
            study = StudyBudget(db, limit) if shared else None
            async with session(
                mode, output, limit=LIMIT if shared else limit, study=study, use_focus=use_focus
            ) as brain:
                memories = await capture(folder, steps, 5, ask=brain.calls, **options)
    result = dict(
        mode=mode,
        focus_hint=use_focus and mode != "offline",
        offers={} if mode == "offline" else brain.offers,
        seed=seed,
        memories=memories,
        elapsed_s=round(perf_counter() - started, 2),
        usage={"requests": 0} if mode == "offline" else brain.usage,
        **summarize(folder, None if mode == "offline" else brain.action_changes),
    )
    temporary = folder.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, indent=2), encoding="utf8")
    temporary.replace(folder.with_suffix(".json"))
    result.pop("public_matches")
    result.pop("memories")
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("offline", "hybrid", "full"), default="offline")
    parser.add_argument("--trial", required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--budget-usd", type=int, choices=range(1, 11), default=5)
    parser.add_argument("--study", default="")
    parser.add_argument("--focus", choices=("on", "blind"), default="on")
    parser.add_argument("--steps", type=int, choices=(1, 24, 288, 312, 1440), default=24)
    args = parser.parse_args()
    if args.mode != "offline":
        from scripts.town_api import require_local_run

        require_local_run()
    if not args.study and args.budget_usd > 5:
        parser.error("Single trial budgets cannot exceed 5 USD")
    output = trial_dir(Path(__file__).resolve().parents[2], args.trial, args.study)
    with registered(output) if args.study else nullcontext():
        asyncio.run(
            run(
                output,
                args.mode,
                args.steps,
                args.seed,
                args.budget_usd,
                shared=bool(args.study),
                use_focus=args.focus == "on",
            )
        )
