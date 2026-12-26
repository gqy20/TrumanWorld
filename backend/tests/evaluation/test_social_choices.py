"""Deterministic supporting-cast decisions, without a subject or director."""

import pytest
from sqlalchemy import select

from app.sim.service import SimulationService
from app.store.models import Agent, Event, Location
from tests.factories import make_run

from app.scenario.bundle_world.heuristics import (
    _ACCEPT,
    _DECLINE,
    _INVITE,
    build_bundle_world_decision,
)
from app.sim.tick_orchestrator import TickOrchestrator
from app.sim.action_resolver import ActionIntent


def choose(peer, *, last=None, trust=0.6, memories=(), blocked=(), tick=5):
    return build_bundle_world_decision(
        scenario_id="narrative_world",
        nearby_agent_id=peer,
        current_location_id="cafe",
        home_location_id="home",
        world={
            "current_tick": tick,
            "current_location_id": "cafe",
            "world_role": "cast",
            "social_location_ids": ["plaza"],
            "unavailable_location_ids": list(blocked),
            "nearby_relationship": {"trust": trust, "relationship_level": "friend"},
            "recent_memories": list(memories),
            "conversation_state": {
                "participant_ids": ["alice", "neighbor"],
                "active_speaker_id": peer,
                "last_message_summary": last,
            }
            if last
            else {},
        },
    )


@pytest.mark.parametrize(
    "trust,blocked,reply", [(0.6, [], _ACCEPT), (0.1, [], _DECLINE), (0.9, ["plaza"], _DECLINE)]
)
def test_cast_outing(trust, blocked, reply):
    greeting = choose("neighbor")
    assert greeting.action_type == "talk"
    invitation = choose("alice", last=greeting.message)
    assert invitation.message == _INVITE
    answer = choose("neighbor", last=invitation.message, trust=trust, blocked=blocked)
    assert answer.message == reply
    followup = choose("alice", last=answer.message)
    if reply == _ACCEPT:
        assert followup.action_type == "move" and followup.target_location_id == "plaza"
    else:
        intent = ActionIntent(
            agent_id="neighbor", action_type=followup.action_type, payload=followup.payload
        )
        assert (
            TickOrchestrator._apply_pending_reply_bias(
                intent, {"pending_reply": {"from_agent_id": "alice"}}
            ).action_type
            == "rest"
        )


def test_cooldown_only_for_same_pair_and_place():
    memories = [
        {
            "tick_no": 4,
            "event_type": "speech",
            "related_agent_id": "neighbor",
            "location_id": "cafe",
        }
    ]
    assert choose("neighbor", memories=memories).action_type == "rest"
    assert choose("bob", memories=memories).action_type == "talk"
    assert choose("neighbor", memories=memories, tick=8).action_type == "talk"


@pytest.fixture
async def residents(db_session, archive_inserted_test_runs):
    run = make_run(
        "cast",
        scenario_type="narrative_world",
        metadata_json={"world_start_time": "2026-03-02T06:00:00+00:00"},
    )
    run.world_seed = 42
    db_session.add(run)
    await db_session.commit()
    service = SimulationService(db_session)
    await service.seed_demo_run(run.id)
    places = {loc.location_type: loc.id for loc in await db_session.scalars(select(Location))}
    pair = {"cast-alice", "cast-neighbor"}
    for agent in await db_session.scalars(select(Agent)):
        agent.current_location_id = places["cafe" if agent.id in pair else "office"]
        agent.current_goal = "talk"
    await db_session.commit()
    return service, pair, places["cafe"]


@pytest.mark.asyncio
async def test_autonomous_cast_events(db_session, residents):
    service, pair, cafe = residents
    for _ in range(4):
        await service.run_tick("cast")
    events = list(
        await db_session.scalars(
            select(Event).where(Event.actor_agent_id.in_(pair)).order_by(Event.tick_no)
        )
    )
    speeches = [e for e in events if e.event_type == "speech" and e.target_agent_id in pair]
    messages = [e.payload["message"] for e in speeches]
    assert _INVITE in messages and _ACCEPT in messages, [
        (e.tick_no, e.event_type, e.payload.get("message")) for e in events
    ]
    assert messages.index(_INVITE) < messages.index(_ACCEPT)
    assert {e.actor_agent_id for e in speeches} == pair
    assert {e.actor_agent_id for e in events if e.event_type == "move"} == pair
