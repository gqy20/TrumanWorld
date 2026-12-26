"""Seven-day experiment invariants and regression for the first sleep boundary."""

from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.sim.action_resolver import ActionIntent
from app.sim.service import SimulationService
from app.sim.social import WORK_ACCOUNT, WORK_RELAY
from app.store.models import Event, SimulationRun
from scripts.social_week import summarize
from tests.factories import make_event, make_run


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", [True, False])
async def test_evening_tick_is_atomic(db_session, archive_inserted_test_runs, monkeypatch, fail):
    run = make_run(
        "night",
        scenario_type="narrative_world",
        current_tick=3,
        tick_minutes=60,
        metadata_json={"world_start_time": "2026-03-02T18:00:00+00:00"},
    )
    db_session.add(run)
    await db_session.commit()
    service = SimulationService(db_session)
    await service.seed_demo_run("night")
    coordinator = service.day_boundary_coordinator
    reflect = coordinator.run_reflector_if_needed

    async def after(**kwargs):
        await reflect(**kwargs)
        raise RuntimeError("after reflection")

    intents = [ActionIntent(agent_id="night-alice", action_type="rest")]
    if fail:
        monkeypatch.setattr(coordinator, "run_reflector_if_needed", after)
        with pytest.raises(RuntimeError, match="after reflection"):
            await service.run_tick("night", intents)
    else:
        await service.run_tick("night", intents)
    db_session.expire_all()
    stored = await db_session.get(SimulationRun, "night")
    assert stored.current_tick == (3 if fail else 4)
    assert bool(await db_session.scalar(select(Event).where(Event.tick_no == 4))) == (not fail)


def test_week_audit_counts_pairs_once_and_flags_unsupported_speech():
    def speech(key, actor, peer, tick, message):
        event = make_event(
            key,
            run_id="trial",
            event_type="speech",
            tick_no=tick,
            actor_agent_id=actor,
            target_agent_id=peer,
            location_id="cafe",
            payload={"conversation_id": str(tick), "message": message},
        )
        event.world_time = datetime(2026, 3, 1 + tick // 24)
        return event

    events = [
        speech("confirm", "a", "b", 2, "yes"),
        speech("met", "b", "a", 25, "hi"),
        speech("report", "subject", "a", 26, WORK_RELAY),
    ]
    growth = [
        SimpleNamespace(
            id=f"{owner}-{state}",
            agent_id=owner,
            kind="outing",
            source_event_id=source,
            details={"state": state},
            previous_id=f"{owner}-open",
        )
        for owner in ("a", "b")
        for state, source in (("open", "confirm"), ("fulfilled", "met"))
    ]
    result = summarize(events, growth, [], "subject")
    assert result["conversations"] == 2
    assert result["reports"] == result["unsupported"] == 1
    assert result["chains"] == [dict(confirmed=2, met=25, actors=["a", "b"], location="cafe")]
    events.append(speech("revised", "a", "b", 24, "change"))
    for owner in ("a", "b"):
        revised_id = f"{owner}-relocated"
        growth.append(
            SimpleNamespace(
                id=revised_id,
                agent_id=owner,
                kind="outing",
                source_event_id="revised",
                details={"state": "open", "adjustment": "relocated"},
                previous_id=f"{owner}-open",
            )
        )
        next(r for r in growth if r.id == f"{owner}-fulfilled").previous_id = revised_id
    revised = summarize(events, growth, [], "subject")
    assert revised["chains"] == result["chains"]
    assert revised["confirmations"] == 1
    events.insert(0, speech("intro", "b", "subject", 24, WORK_ACCOUNT))
    events.insert(
        0,
        make_event(
            "work", run_id="trial", event_type="work", actor_agent_id="b", location_id="cafe"
        ),
    )
    memories = [
        SimpleNamespace(
            agent_id="b",
            location_id="cafe",
            source_event_id="work",
            metadata_json={"work_account": "direct"},
        ),
        SimpleNamespace(
            agent_id="subject",
            location_id="cafe",
            source_event_id="intro",
            metadata_json={"work_account": "heard", "origin_event_id": "work"},
            belief_confidence=0.7,
        ),
    ]
    assert summarize(events, growth, memories, "subject")["unsupported"] == 0
    events[0].visibility = "private"
    assert summarize(events, growth, memories, "subject")["unsupported"] == 2
