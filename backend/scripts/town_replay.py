"""Capture public /world projections with a local SQLite engine and no network."""

import argparse
import asyncio
import json
from datetime import datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from scripts.social_matrix import database
from scripts.social_week import offline_settings


async def frame(db, key):
    from app.api.routes.run_world import get_world_snapshot, get_public_events
    from app.api.schemas.simulation import WorldSnapshotResponse

    snapshot = await get_world_snapshot(UUID(key), db)
    data = snapshot.model_dump(
        mode="json",
        include={
            "run",
            "world_clock",
            "world_time",
            "tick",
            "run_status",
            "simulation_speed",
            "scenario_id",
            "map_id",
            "map_content_hash",
            "subject_agent_id",
            "navigation",
            "object_states",
            "town_society",
        },
    )
    data["agents"] = [
        a.model_dump(mode="json", exclude={"profile", "current_goal", "status"})
        for a in snapshot.agents
    ]
    data["locations"] = [
        p.model_dump(mode="json", exclude={"occupants"}) for p in snapshot.locations
    ]
    events = await get_public_events(UUID(key), max(0, snapshot.tick - 6), snapshot.tick, 2000, db)
    if events.truncated:
        raise ValueError("Incomplete replay window")
    data["recent_events"] = [e.model_dump(mode="json") for e in reversed(events.events)]
    WorldSnapshotResponse.model_validate(data)
    return data


async def run(
    output, steps, controlled=False, tick_minutes=5, *, without_projects=False, ordinary=0
):
    if controlled:
        from unittest.mock import patch
        from app.sim import town_org
        from scripts.town_control import control

        advance = town_org.advance

        async def with_control(ctx):
            await advance(ctx)
            await control(ctx)

        with patch.object(town_org, "advance", with_control):
            return await capture(
                output,
                steps,
                tick_minutes,
                controlled=True,
                without_projects=without_projects,
                ordinary=ordinary,
            )
    return await capture(
        output,
        steps,
        tick_minutes,
        controlled=False,
        without_projects=without_projects,
        ordinary=ordinary,
    )


async def capture(
    output,
    steps,
    tick_minutes,
    *,
    controlled,
    without_projects=False,
    ask=None,
    through=None,
    ordinary=0,
    isolated=False,
):
    from app.sim.town_deliberation import consult, pending
    from app.store.models import SimulationRun

    seen = set()
    from app.api.routes.runs import create_run
    from app.api.schemas.simulation import RunCreateRequest
    from app.sim.service import SimulationService

    engine = await database()
    try:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            created = await create_run(
                RunCreateRequest(
                    name="Town",
                    ordinary_residents=ordinary,
                    scenario_type="narrative_world",
                    auto_start=False,
                    tick_minutes=tick_minutes,
                ),
                session=db,
            )
            key = str(created.id)
            if controlled or without_projects:
                from copy import deepcopy

                run = await db.get(SimulationRun, key)
                meta = deepcopy(run.metadata_json)
                # Start without working capital to exercise arrears and opposition.
                if controlled:
                    meta["town_society"]["businesses"][0]["balance"] = 0
                if without_projects:
                    meta["town_society"].pop("projects")
                run.metadata_json = meta
                await db.commit()
            service = SimulationService(db)
            output.mkdir(parents=True, exist_ok=False)
            data = None
            for step in range(steps + 1):
                if step:
                    observation = None
                    if ask and data:
                        now = datetime.fromisoformat(data["world_time"])
                        close = data["town_society"]["businesses"][0]["closing_hour"]
                        if close > 21 and now.hour == close - 1 and now.minute + tick_minutes == 60:
                            run = await db.get(SimulationRun, key)
                            review = run.metadata_json["town_society"].get("hours_review", {})
                            if review.get("nights") == 2 and "petition" not in review:
                                observation = dict(day=review["day"], buyers=len(review["buyers"]))
                    await db.commit()
                    advice = (
                        await consult(data, ask, seen, observation=observation)
                        if ask and data
                        else None
                    )
                    token = pending.set(advice)
                    try:
                        if isolated:
                            await service.run_tick_isolated(key, engine)
                        else:
                            await service.run_tick(key)
                    finally:
                        pending.reset(token)
                    db.expire_all()
                data = await frame(db, key)
                if through is not None and data["tick"] > through:
                    raise RuntimeError("Clock jumped over requested end tick")
                (output / f"{data['tick']:04d}.json").write_text(
                    json.dumps(data, ensure_ascii=False), encoding="utf8"
                )
                if data["tick"] == through:
                    break
            if through is not None and data["tick"] != through:
                raise RuntimeError("Insufficient steps")
            if isolated:
                return await daily_counts(db, key)
            print(json.dumps(data["town_society"], ensure_ascii=False))
    finally:
        await engine.dispose()


async def daily_counts(db, key):
    """Check committed day boundaries without exporting personal memory."""
    from sqlalchemy import func, select

    from app.sim.day_boundary import MEMORY_TYPE_DAILY_PLAN, MEMORY_TYPE_DAILY_REFLECTION
    from app.store.models import Agent, Event, Memory

    day = Memory.metadata_json["day"].as_string()
    tier = func.coalesce(Agent.profile["tier"].as_string(), "core")
    rows = await db.execute(
        select(day, tier, Memory.memory_type, func.count(), func.count(Memory.agent_id.distinct()))
        .join(Agent, Agent.id == Memory.agent_id)
        .where(
            Memory.run_id == key,
            Agent.run_id == key,
            Memory.memory_type.in_((MEMORY_TYPE_DAILY_PLAN, MEMORY_TYPE_DAILY_REFLECTION)),
        )
        .group_by(day, tier, Memory.memory_type)
        .order_by(day, tier, Memory.memory_type)
    )
    counts = [
        dict(day=date, tier=kind, type=task, records=count, residents=distinct)
        for date, kind, task, count, distinct in rows
    ]
    if not any(row["type"] == MEMORY_TYPE_DAILY_REFLECTION for row in counts):
        return counts

    from app.sim.social import REUNION

    # Match committed days locally. Never export individual preferences or memory text.
    memories = await db.execute(
        select(
            day,
            Memory.agent_id,
            Memory.memory_type,
            Memory.metadata_json["plan"],
            Memory.metadata_json["tomorrow_intention"].as_string(),
            Memory.tick_no,
        )
        .join(Agent, Agent.id == Memory.agent_id)
        .where(
            Memory.run_id == key,
            Agent.run_id == key,
            tier == "core",
            Memory.memory_type.in_((MEMORY_TYPE_DAILY_PLAN, MEMORY_TYPE_DAILY_REFLECTION)),
        )
    )
    walks = Event.payload["outing_id"].as_string().is_not(None) & (
        Event.payload["message"].as_string() == REUNION
    )
    # A voluntary walk needs both an accepted departure and a matching public arrival.
    from sqlalchemy.orm import aliased

    departure = aliased(Event)
    arrived = (
        select(departure.id)
        .where(
            departure.run_id == key,
            departure.visibility == "public",
            departure.event_type == "move",
            departure.actor_agent_id == Event.actor_agent_id,
            departure.tick_no < Event.tick_no,
            departure.payload["intent_source"].as_string() == "self_walk",
            departure.payload["movement_id"].as_string()
            == Event.payload["movement_id"].as_string(),
            departure.payload["to_location_id"].as_string()
            == Event.payload["to_location_id"].as_string(),
        )
        .exists()
    )
    actions = await db.execute(
        select(
            Event.world_time,
            Event.actor_agent_id,
            Event.target_agent_id,
            Event.event_type,
            walks,
            Event.tick_no,
        ).where(
            Event.run_id == key,
            Event.visibility == "public",
            Event.world_time.is_not(None),
            Event.event_type.in_(("rest", "speech"))
            | ((Event.event_type == "move_arrived") & arrived),
        )
    )
    evidence = focus_evidence(memories, actions)
    for row in counts:
        if (
            row["tier"] == "core"
            and row["type"] == MEMORY_TYPE_DAILY_PLAN
            and row["day"] in evidence
        ):
            row["focus"] = evidence[row["day"]]
    return counts


def focus_evidence(memories, actions):
    """Count one public match per resident and day, not proof of motivation or completion."""
    from datetime import date, timedelta

    from app.sim.day_boundary import MEMORY_TYPE_DAILY_PLAN, MEMORY_TYPE_DAILY_REFLECTION
    from app.sim.persistence import _TIME_PERIOD_TO_PLAN_KEY
    from app.sim.world import WorldState
    from scripts.town_ai import FOCUS

    memories = list(memories)
    preferred = {
        ((date.fromisoformat(day) + timedelta(days=1)).isoformat(), actor): FOCUS[choice]
        for day, actor, kind, _, choice, _ in memories
        if day and kind == MEMORY_TYPE_DAILY_REFLECTION and choice in FOCUS
    }
    latest = {}
    for when, actor, peer, kind, reunion, tick in actions:
        period = _TIME_PERIOD_TO_PLAN_KEY.get(WorldState(when)._time_period())
        day = when.date().isoformat()
        matches = [(actor, {"rest": "rest", "speech": "socialize", "move_arrived": "wander"}[kind])]
        if reunion:
            matches.extend([(actor, "wander"), (peer, "wander")])
        for person, action in matches:
            key = (day, person, period, action)
            latest[key] = max(tick, latest.get(key, -1))

    result = {}
    for day, actor, kind, plan, _, planned_at in memories:
        goal = preferred.get((day, actor))
        if not goal or kind != MEMORY_TYPE_DAILY_PLAN:
            continue
        slots = [slot for slot, value in (plan or {}).items() if value == goal]
        count = result.setdefault(day, {}).setdefault(goal, dict(plans=0, scheduled=0, observed=0))
        count["plans"] += 1
        count["scheduled"] += bool(slots)
        # The wake-up tick contains overnight results. Planning happens after that snapshot.
        count["observed"] += any(
            latest.get((day, actor, slot, goal), -1) > planned_at for slot in slots
        )
    return result


async def replay_choices(args):
    if args.controlled or args.paid_five_days or args.without_projects:
        raise ValueError("Recorded decisions require an offline autonomous town with projects")
    rows = json.loads(args.decisions.read_text(encoding="utf8"))
    choices = {(row["tick"], row["topic"], row["role"]): row["choice"] for row in rows}
    if len(choices) != len(rows):
        raise ValueError("Duplicate decision key")

    async def lookup(tick, topic, role, facts, allowed):
        choice = choices.pop((tick, topic, role), None)
        if not isinstance(choice, str) or choice not in allowed:
            choice = None
        with (args.output / "offline-decisions.jsonl").open("a", encoding="utf8") as log:
            print(
                json.dumps(
                    dict(
                        tick=tick,
                        topic=topic,
                        role=role,
                        choice=choice,
                        source="replay" if choice else "heuristic",
                    ),
                    ensure_ascii=False,
                ),
                file=log,
            )
        return choice

    await capture(
        args.output, args.steps, args.tick_minutes, controlled=False, ask=lookup, through=120
    )


async def paid_replay(args):
    import httpx
    from scripts.town_api import Decisions, require_local_run

    require_local_run()

    if args.controlled or args.without_projects:
        raise ValueError("Use an autonomous town with projects")
    async with httpx.AsyncClient(timeout=45, trust_env=False, follow_redirects=False) as client:
        ask = Decisions(args.output.parent / "real-budget.jsonl", client)
        await capture(
            args.output, args.steps, args.tick_minutes, controlled=False, ask=ask, through=120
        )


if __name__ == "__main__":
    offline_settings()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--steps", type=int, default=24)
    parser.add_argument("--tick-minutes", type=int, default=5)
    parser.add_argument("--controlled", action="store_true")
    parser.add_argument(
        "--without-projects", action="store_true", help="Replay pre-T4 town for comparison"
    )
    parser.add_argument("--paid-five-days", action="store_true")
    parser.add_argument(
        "--decisions",
        type=Path,
        help="Offline five-day replay of validated choices by tick and role",
    )
    parser.add_argument("--ordinary", type=int, choices=(0, 6, 24), default=0)
    args = parser.parse_args()
    if args.ordinary and (args.decisions or args.paid_five_days):
        parser.error("Population trials are offline only")
    if args.decisions:
        asyncio.run(replay_choices(args))
        raise SystemExit
    if args.paid_five_days:
        asyncio.run(paid_replay(args))
        raise SystemExit
    asyncio.run(
        run(
            args.output,
            args.steps,
            args.controlled,
            args.tick_minutes,
            without_projects=args.without_projects,
            ordinary=args.ordinary,
        )
    )
