"""Paired seven-day simulation. Run as python -m scripts.social_week from backend."""

import asyncio
import hashlib
import json
import logging
import os
import subprocess
from pathlib import Path
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

DATABASE = "sqlite+aiosqlite:///:memory:"
START = "2026-03-02T18:00:00+00:00"
HOURS = 7 * 24


def summarize(events, growth, memories, subject):
    from app.experiments.metrics import disclosure_audit

    by_id = {e.id: e for e in events}
    prior = {r.id: r for r in growth}
    conversations = set()
    for e in events:
        if e.visibility != "public" or e.event_type != "speech":
            continue
        if (
            e.actor_agent_id
            and e.target_agent_id
            and subject not in (e.actor_agent_id, e.target_agent_id)
            and subject not in e.payload.get("participant_ids", [])
        ):
            if cid := e.payload.get("conversation_id"):
                conversations.add(cid)
    chains = {}
    for r in growth:
        if r.kind != "outing" or r.details["state"] != "fulfilled":
            continue
        agreed = prior[r.previous_id]
        while agreed.details.get("adjustment"):
            agreed = prior[agreed.previous_id]
        confirmation = by_id[agreed.source_event_id]
        meeting = by_id[r.source_event_id]
        if subject in (meeting.actor_agent_id, meeting.target_agent_id):
            continue
        if confirmation.world_time.date() >= meeting.world_time.date():
            raise ValueError("Expected a later meeting date")
        chains[meeting.id] = dict(
            confirmed=confirmation.tick_no,
            met=meeting.tick_no,
            actors=sorted([meeting.actor_agent_id, meeting.target_agent_id]),
            location=meeting.location_id,
        )
    return dict(
        conversations=len(conversations),
        chains=sorted(chains.values(), key=lambda r: r["met"]),
        **disclosure_audit(events, memories),
        confirmations=len(
            {
                r.source_event_id
                for r in growth
                if r.kind == "outing"
                and r.details["state"] == "open"
                and not r.details.get("adjustment")
                and subject not in (r.agent_id, r.details.get("related_agent_id"))
            }
        ),
        skill_revisions=sum(r.kind == "skill" for r in growth),
    )


async def start_town(db, seed, *, tick_minutes=60, ordinary=0):
    from app.scenario.bundle_registry import get_scenario_bundle
    from app.scenario.run_snapshot import freeze_configuration
    from app.sim.service import SimulationService
    from app.store.models import Agent, Location, SimulationRun

    run = SimulationRun(
        id=f"week-{seed}",
        name="social week",
        status="running",
        scenario_type="narrative_world",
        world_seed=seed,
        current_tick=0,
        tick_minutes=tick_minutes,
        metadata_json={"world_start_time": START, "ordinary_residents": ordinary},
    )
    freeze_configuration(run, get_scenario_bundle(run.scenario_type).root)
    db.add(run)
    await db.commit()
    service = SimulationService(db)
    await service.seed_demo_run(run.id)
    places = {
        p.location_type: p.id
        for p in await db.scalars(select(Location).where(Location.run_id == run.id))
    }
    for a in await db.scalars(select(Agent).where(Agent.run_id == run.id)):
        a.current_location_id = places[
            "cafe" if a.id in (f"{run.id}-alice", f"{run.id}-neighbor") else "office"
        ]
        a.current_goal = "talk"
    await db.commit()

    return run, service, places


async def trial(seed, arm):
    from app.director.service import DirectorEventService
    from app.infra.db import Base
    from app.store.models import AgentGrowth, Event, Memory, SimulationRun

    engine = create_async_engine(DATABASE)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with AsyncSession(engine, expire_on_commit=False) as db:
            run, service, places = await start_town(db, seed)
            digest = run.metadata_json["run_snapshot"]["digest"]
            start = perf_counter()
            if arm != "none":
                await DirectorEventService(db).inject_event(
                    run_id=run.id,
                    event_type=arm,
                    location_id=places["plaza" if arm == "shutdown" else "cafe"],
                    payload={"duration_ticks": 4},
                )
            steps = 0
            while run.current_tick < HOURS:
                before = run.current_tick
                result = await service.run_tick_isolated(run.id, engine)
                run = await db.get(SimulationRun, run.id, populate_existing=True)
                if run.current_tick != result.tick_no or result.tick_no <= before:
                    raise RuntimeError(
                        f"Clock mismatch {before=} result={result.tick_no} stored={run.current_tick} time={result.world_time}"
                    )
                steps += 1
            elapsed = perf_counter() - start
            if run.current_tick != HOURS:
                raise RuntimeError("Trial overran the seven-day window")
            result = summarize(
                list(await db.scalars(select(Event))),
                list(await db.scalars(select(AgentGrowth))),
                list(await db.scalars(select(Memory))),
                subject=f"{run.id}-truman",
            )
            return dict(
                seed=seed,
                arm=arm,
                snapshot=digest,
                steps=steps,
                hours=run.current_tick,
                seconds=round(elapsed, 2),
                **result,
            )
    finally:
        await engine.dispose()


def offline_settings():
    os.environ.update(
        TRUMANWORLD_DATABASE_URL=DATABASE,
        TRUMANWORLD_AGENT_BACKEND="heuristic",
        TRUMANWORLD_DIRECTOR_BACKEND="heuristic",
        TRUMANWORLD_DIRECTOR_AUTO_INTERVENTION_ENABLED="false",
        TRUMANWORLD_DYNAMIC_RULE_PROPOSALS_ENABLED="false",
        TRUMANWORLD_DYNAMIC_RULE_AUTO_REVIEW_ENABLED="false",
        TRUMANWORLD_DYNAMIC_RULE_LLM_REVIEW_ENABLED="false",
        TRUMANWORLD_AGENT_LEARNING_ENABLED="true",
        LANGCHAIN_TRACING_V2="false",
        LANGSMITH_TRACING="false",
    )
    logging.disable(logging.WARNING)


async def main():
    offline_settings()
    root = Path(__file__).resolve().parents[1]
    source = hashlib.sha256()
    for path in [*sorted((root / "app").rglob("*.py")), Path(__file__)]:
        source.update(path.relative_to(root).as_posix().encode())
        source.update(path.read_text(encoding="utf-8").encode())
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    print(
        json.dumps(
            dict(
                revision=revision,
                source_sha256=source.hexdigest(),
                start=START,
                tick_minutes=60,
                backend="heuristic",
                render_seconds=None,
            )
        ),
        flush=True,
    )
    missing = []
    for seed in (42, 73):
        for arm in ("none", "shutdown", "power_outage"):
            row = await trial(seed, arm)
            print(json.dumps(row), flush=True)
            if not row["chains"]:
                missing.append([seed, arm])
    print(json.dumps(dict(no_chain=missing)))


if __name__ == "__main__":
    asyncio.run(main())
