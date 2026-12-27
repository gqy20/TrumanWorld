"""Offline INT-006 next-day comparison. Persist only public replay data."""

import argparse
import asyncio
import json
from pathlib import Path
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from scripts.social_week import offline_settings, start_town
from scripts.social_matrix import database


async def prepare(engine):
    from app.experiments.checkpoint import capture
    from app.sim.action_resolver import ActionIntent
    from app.sim.social import TOMORROW, CONFIRM
    from app.store.models import Agent

    async with AsyncSession(engine, expire_on_commit=False) as db:
        run, service, places = await start_town(db, 42, tick_minutes=5)
        pair = [run.id + "-" + key for key in ("alice", "neighbor")]
        for owner in pair:
            agent = await db.get(Agent, owner)
            agent.current_location_id = places["home"]
        run.current_tick = 55
        await db.commit()
        # Only the prior evening exchange is fixed. The simulation advances through sleep.
        for a, b, message in [(*pair, TOMORROW), (*reversed(pair), CONFIRM)]:
            await service.run_tick(
                run.id, [ActionIntent(a, "talk", target_agent_id=b, payload={"message": message})]
            )
        for _ in range(3):
            result = await service.run_tick(run.id, [])
        assert result.tick_no == 144
        return await capture(engine, run.id), pair, places


async def replay(engine, fixture, label, duration, output):
    from app.experiments.checkpoint import fork
    from app.api.routes.run_world import get_world_snapshot, get_public_events
    from app.director.service import DirectorEventService
    from app.sim.service import SimulationService
    from app.sim.growth import latest_growth
    from app.sim.social import outing
    from app.store.models import SimulationRun

    from app.api.schemas.simulation import WorldSnapshotResponse
    from app.agent.replanning import CHANGE, AGREE_CHANGE, CAFE_MEETING
    from app.sim.social import TOMORROW, CONFIRM, REUNION

    cp, pair, places = fixture
    branch = await fork(engine, cp, label=label)
    key = branch.run_id
    people = [branch.ids[a] for a in pair]
    plaza = branch.ids[places["plaza"]]
    frames = []
    async with AsyncSession(engine, expire_on_commit=False) as db:
        run = await db.get(SimulationRun, key)
        initial = run.current_tick
        service = SimulationService(db)
        if duration:
            await DirectorEventService(db).inject_event(
                run_id=key,
                event_type="power_outage",
                location_id=plaza,
                payload={"duration_ticks": duration},
            )
        for step in range(9):
            if step:
                await service.run_tick(key)
                db.expire_all()
            snapshot = await get_world_snapshot(UUID(key), db)
            frame = snapshot.model_dump(
                mode="json",
                include={
                    "tick",
                    "scenario_id",
                    "map_id",
                    "map_content_hash",
                    "world_time",
                    "world_clock",
                    "run_status",
                    "navigation",
                    "run",
                    "subject_agent_id",
                    "object_states",
                },
            )
            frame["locations"] = [
                loc.model_dump(mode="json", exclude={"occupants"}) for loc in snapshot.locations
            ]
            frame["agents"] = [
                a.model_dump(mode="json", exclude={"status", "profile", "current_goal"})
                for a in snapshot.agents
            ]
            events = await get_public_events(UUID(key), 0, snapshot.tick, 500, db)
            assert not events.truncated
            frame["recent_events"] = [e.model_dump(mode="json") for e in reversed(events.events)]
            WorldSnapshotResponse.model_validate(frame)
            frames.append(frame)
        history = await latest_growth(db, key, people)
        plans = [outing(history[p]) for p in people]
        relocated = label == "outage"
        venue = branch.ids[places["cafe"]] if relocated else plaza
        speeches = [
            e
            for e in events.events
            if e.event_type == "speech" and {e.actor_agent_id, e.target_agent_id} == set(people)
        ]

        def turns(text):
            return [e for e in speeches if e.payload.get("message") == text]

        (invite,) = turns(TOMORROW)
        (confirmation,) = turns(CONFIRM)
        (meeting,) = turns(CAFE_MEETING if relocated else REUNION)
        assert invite.tick_no < confirmation.tick_no < initial < meeting.tick_no
        assert meeting.location_id == venue
        assert all(
            p
            and p["state"] == "fulfilled"
            and p["source_event_id"] == meeting.id
            and p["location_id"] == venue
            for p in plans
        )
        assert len(turns(CHANGE)) == int(bool(duration)) and len(turns(AGREE_CHANGE)) == int(
            relocated
        )
        if relocated:
            assert turns(CHANGE)[0].tick_no < turns(AGREE_CHANGE)[0].tick_no < meeting.tick_no
        moves = []
        for person in people:
            before = [
                e
                for e in events.events
                if e.actor_agent_id == person and initial < e.tick_no < meeting.tick_no
            ]
            (move,) = [e for e in before if e.event_type == "move"]
            (arrived,) = [e for e in before if e.event_type == "move_arrived"]
            assert (
                move.payload["movement_id"] == arrived.payload["movement_id"]
                and arrived.location_id == venue
            )
            assert move.tick_no <= arrived.tick_no
            moves.append((move.tick_no, arrived.tick_no))
        blocked = [
            f["tick"]
            for f in frames
            if any(loc["id"] == plaza and loc["power_outage"] for loc in f["locations"])
        ]
        assert blocked == [f["tick"] for f in frames if f["tick"] < initial + duration]
        assert all(departure not in blocked for departure, _ in moves) or relocated
        print(label, cp.digest[:12], moves, meeting.tick_no, blocked, flush=True)
        if output:
            directory = output / label
            directory.mkdir(parents=True, exist_ok=False)
            for frame in frames:
                (directory / f"{frame['tick']:04d}.json").write_text(
                    json.dumps(frame, ensure_ascii=False), encoding="utf-8"
                )


async def main(output):
    from app.store import models  # noqa: F401

    engine = await database()
    try:
        fixture = await prepare(engine)
        for label, duration in (("control", 0), ("outage", 10), ("recovery", 1)):
            await replay(engine, fixture, label, duration, output)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    offline_settings()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    asyncio.run(main(parser.parse_args().output))
