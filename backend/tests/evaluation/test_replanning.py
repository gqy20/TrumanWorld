"""Coordinated outing changes require an actual exchange, never a guessed reply."""

from datetime import datetime

import pytest
from sqlalchemy import select

from app.agent.replanning import (
    AGREE_CHANGE,
    AGREE_LATER,
    CAFE_MEETING,
    CHANGE,
    KEEP,
    LATER,
    replan,
)
from app.sim.growth import latest_growth
from app.sim.social import CONFIRM, TOMORROW, outing
from app.sim.social_growth import record_social_growth
from app.sim.world import LocationState
from app.store.models import AgentGrowth, Event, SimulationRun
from tests.evaluation import test_social_choices as social
from tests.factories import make_event

residents = social.residents
RUN = social.RUN
PLAZA = f"{RUN}-plaza"
A, B, C = [f"{RUN}-{name}" for name in ("alice", "neighbor", "bob")]


def test_no_proxy_consent_and_reopening_resumes_original_plan():
    plan = dict(
        kind="outing", state="open", related_agent_id=B, due="2026-03-03", location_id=PLAZA
    )
    world = dict(
        growth=[plan],
        social_location_ids=[PLAZA, "cafe"],
        unavailable_location_ids=[PLAZA],
        current_time="2026-03-03T08:00",
        hour=8,
        current_location_id="home",
        location_occupants=[{"id": C}],
    )
    assert replan(world, C).action_type == "rest"
    world["location_occupants"] = [{"id": B}]
    assert replan(world, B).message == CHANGE
    world["conversation_state"] = {
        "participant_ids": [A, B],
        "active_speaker_id": B,
        "last_message_summary": CHANGE,
    }
    assert replan(world, B).message == KEEP
    world["nearby_relationship"] = {"trust": 0.7}
    assert replan(world, B).message == AGREE_CHANGE
    world["self_id"] = A
    world["conversation_state"]["participant_ids"] = [B, C]
    assert replan(world, B).action_type == "rest"
    world["conversation_state"]["participant_ids"] = [A, B]
    world["conversation_state"]["participant_ids"].append(C)
    assert replan(world, B).action_type == "rest"
    world["conversation_state"] = {}
    world["unavailable_location_ids"] = [PLAZA, "cafe"]
    assert replan(world, B).message == LATER
    world["unavailable_location_ids"] = []
    assert replan(world, B).target_location_id == PLAZA
    world["hour"] = 12
    assert replan(world, B) is None


@pytest.fixture
async def planned(db_session, residents):
    service, _, cafe = residents
    await social.speak(db_session, 198, A, B, TOMORROW, time="2026-03-02T22:30")
    await social.speak(db_session, 199, B, A, CONFIRM, time="2026-03-02T22:35")
    run = await db_session.get(SimulationRun, RUN)
    run.current_tick = 288
    await db_session.commit()
    return service, cafe


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply,outcome", [(AGREE_CHANGE, "relocated"), (AGREE_LATER, "postponed"), (KEEP, "declined")]
)
async def test_revision_requires_same_pair_and_current_obstacle(
    db_session, planned, reply, outcome
):
    _, cafe = planned
    here = f"{RUN}-office"
    locations = {
        key: LocationState(
            id=key, name=name, location_type=name, occupants={A, B} if key == here else set()
        )
        for key, name in ((here, "office"), (PLAZA, "plaza"), (cafe, "cafe"))
    }
    blocked = {PLAZA, cafe} if reply == AGREE_LATER else {PLAZA}
    proposal = LATER if reply == AGREE_LATER else CHANGE

    async def say(tick, actor, target, text, *, unavailable=blocked, visibility="public"):
        event = make_event(
            f"change-{tick}",
            run_id=RUN,
            event_type="speech",
            tick_no=tick,
            actor_agent_id=actor,
            target_agent_id=target,
            location_id=here,
            visibility=visibility,
            payload=dict(message=text, conversation_id="morning", participant_ids=[actor, target]),
        )
        event.world_time = datetime(2026, 3, 3, 7)
        db_session.add(event)
        await db_session.flush()
        await record_social_growth(db_session, RUN, [event], locations, blocked=unavailable)
        await db_session.flush()
        return event

    before = await latest_growth(db_session, RUN, [A, B])
    assert "outing_id" not in (await say(289, B, A, reply)).payload
    await say(290, A, B, proposal)
    assert "outing_id" not in (await say(291, C, A, reply)).payload
    assert "outing_id" not in (await say(292, A, B, proposal, visibility="private")).payload
    await say(293, B, A, reply)
    await say(294, A, B, proposal)
    await say(295, B, A, reply, unavailable=set())
    assert await latest_growth(db_session, RUN, [A, B, C]) == before
    proposed = await say(296, A, B, proposal)
    answer = await say(297, B, A, reply)
    assert (
        proposed.payload["outing_id"]
        == answer.payload["outing_id"]
        == outing(before[A])["outing_id"]
    )
    await record_social_growth(db_session, RUN, [answer], locations, blocked=blocked)
    await db_session.commit()
    db_session.expire_all()
    after = await latest_growth(db_session, RUN, [A, B, C])
    assert set(after) == {A, B}
    for owner in (A, B):
        changed = outing(after[owner])
        assert changed["adjustment"] == outcome
        assert (
            changed["proposal_event_id"] == "change-296"
            and changed["source_event_id"] == "change-297"
        )
        assert changed["location_id"] == (cafe if reply == AGREE_CHANGE else PLAZA)
        assert changed["due"] == ("2026-03-04" if reply == AGREE_LATER else "2026-03-03")
        assert changed["state"] == "open"
        assert (await db_session.get(AgentGrowth, changed["id"])).previous_id == outing(
            before[owner]
        )["id"]


@pytest.mark.asyncio
async def test_autonomous_change_and_meeting_after_shutdown(db_session, planned, client):
    service, cafe = planned
    response = await client.post(
        f"/api/runs/{RUN}/director/events",
        json={"event_type": "shutdown", "location_id": PLAZA, "payload": {"duration_ticks": 6}},
    )
    assert response.raise_for_status().json()["status"] == "queued"
    for _ in range(5):
        await service.run_tick(RUN)
        db_session.expire_all()
        history = await latest_growth(db_session, RUN, [A, B])
        if all(outing(history[p])["state"] == "fulfilled" for p in (A, B)):
            break
    events = list(
        await db_session.scalars(
            select(Event)
            .where(Event.actor_agent_id.in_([A, B]), Event.tick_no > 288)
            .order_by(Event.tick_no)
        )
    )
    speeches = [e.payload["message"] for e in events if e.event_type == "speech"]
    assert speeches == [CHANGE, AGREE_CHANGE, CAFE_MEETING]
    assert all(
        outing(history[p])["state"] == "fulfilled" and outing(history[p])["location_id"] == cafe
        for p in (A, B)
    )
    assert not any(e.payload.get("to_location_id") == PLAZA for e in events)
    assert not any(
        {"proposal_event_id", "obstacle", "adjustment"} & e.payload.keys() for e in events
    )
