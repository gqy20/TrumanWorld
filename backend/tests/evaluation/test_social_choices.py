"""Deterministic supporting-cast decisions, without a subject or director."""

from datetime import datetime

import pytest
from sqlalchemy import select

from app.infra.settings import get_settings
from app.scenario.bundle_world.heuristics import (
    build_bundle_world_decision,
)
from app.sim.action_resolver import ActionIntent
from app.sim.agent_snapshot_builder import build_agent_memory_cache
from app.sim.growth import focus, latest_growth
from app.sim.memory_persistence import MemoryPersistence
from app.sim.service import SimulationService
from app.sim.social import (
    ACCEPT,
    CONFIRM,
    DECLINE,
    GOODBYE,
    INVITE,
    REUNION,
    TEACH,
    TOMORROW,
    VERIFY,
    WORK_ACCOUNT,
    WORK_RELAY,
    invite_skill,
)
from app.sim.social_growth import record_social_growth
from app.sim.tick_orchestrator import TickOrchestrator
from app.sim.world import LocationState
from app.store.models import Agent, Event, Location, Memory, Relationship, SimulationRun
from tests.factories import make_event, make_run

RUN = "550e8400-e29b-41d4-a716-446655440000"


def choose(
    peer, *, last=None, trust=0.6, memories=(), blocked=(), tick=5, growth=(), level="friend"
):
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
            "nearby_relationship": {"trust": trust, "relationship_level": level},
            "recent_memories": list(memories),
            "growth": list(growth),
            "conversation_state": {
                "participant_ids": ["alice", "neighbor"],
                "active_speaker_id": peer,
                "last_message_summary": last,
            }
            if last
            else {},
        },
    )


def test_ordinary_farewell_ends_exchange():
    answer = choose("neighbor", last=GOODBYE)
    assert answer.action_type == "rest"
    assert answer.payload["intent_source"] == "social_pause"


@pytest.mark.parametrize(
    "trust,blocked,reply", [(0.6, [], ACCEPT), (0.1, [], DECLINE), (0.9, ["plaza"], DECLINE)]
)
def test_cast_outing(trust, blocked, reply):
    greeting = choose("neighbor")
    assert greeting.action_type == "talk"
    invitation = choose("alice", last=greeting.message)
    assert invitation.message == INVITE
    answer = choose("neighbor", last=invitation.message, trust=trust, blocked=blocked)
    assert answer.message == reply
    followup = choose("alice", last=answer.message)
    if reply == ACCEPT:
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
        RUN,
        scenario_type="narrative_world",
        metadata_json={"world_start_time": "2026-03-02T06:00:00+00:00"},
    )
    run.world_seed = 42
    db_session.add(run)
    await db_session.commit()
    service = SimulationService(db_session)
    await service.seed_demo_run(run.id)
    # The cross-day relay and invitation require a venue open until midnight.
    run = await db_session.get(SimulationRun, RUN)
    town = run.metadata_json["town_society"]
    cafe, office = town["businesses"]
    run.metadata_json = {
        **run.metadata_json,
        "town_society": {**town, "businesses": [{**cafe, "closing_hour": 24}, office]},
    }
    places = {loc.location_type: loc.id for loc in await db_session.scalars(select(Location))}
    pair = {f"{RUN}-alice", f"{RUN}-neighbor"}
    for agent in await db_session.scalars(select(Agent)):
        agent.current_location_id = places["cafe" if agent.id in pair else "office"]
        agent.current_goal = "talk"
    await db_session.commit()
    return service, pair, places["cafe"]


@pytest.mark.asyncio
async def test_autonomous_cast_events(db_session, residents):
    service, pair, _ = residents
    for _ in range(4):
        await service.run_tick(RUN)
    events = list(
        await db_session.scalars(
            select(Event).where(Event.actor_agent_id.in_(pair)).order_by(Event.tick_no)
        )
    )
    speeches = [e for e in events if e.event_type == "speech" and e.target_agent_id in pair]
    messages = [e.payload["message"] for e in speeches]
    assert INVITE in messages and ACCEPT in messages, [
        (e.tick_no, e.event_type, e.payload.get("message")) for e in events
    ]
    assert messages.index(INVITE) < messages.index(ACCEPT)
    assert {e.actor_agent_id for e in speeches} == pair
    inviter = next(e.actor_agent_id for e in speeches if e.payload["message"] == INVITE)
    assert (
        invite_skill((await latest_growth(db_session, RUN, [inviter]))[inviter])["state"]
        == "candidate"
    )
    assert {e.actor_agent_id for e in events if e.event_type == "move"} == pair


@pytest.mark.asyncio
@pytest.mark.parametrize("trust,expected", [(0.8, WORK_RELAY), (0.1, VERIFY)])
async def test_midnight_work_account(db_session, client, residents, trust, expected):
    service, _, cafe = residents
    run = await db_session.get(SimulationRun, RUN)
    run.current_tick = 201
    speaker, listener, third = f"{RUN}-alice", f"{RUN}-neighbor", f"{RUN}-bob"
    relation = await db_session.scalar(
        select(Relationship).where(
            Relationship.agent_id == listener, Relationship.other_agent_id == speaker
        )
    )
    relation.trust = trust
    await db_session.commit()
    await service.run_tick(RUN, intents=[ActionIntent(agent_id=speaker, action_type="work")])
    evening = await service.run_tick(RUN)
    # Other residents may still be walking home at the start of the sleep window.
    wake = await service.run_tick(RUN, intents=[])
    if wake.world_time[:10] == evening.world_time[:10]:
        wake = await service.run_tick(RUN, intents=[])
    assert wake.world_time.startswith("2026-03-03T06:00:")
    db_session.expire_all()
    agents = list(await db_session.scalars(select(Agent)))
    cache = await build_agent_memory_cache(session=db_session, run_id=RUN, agents=agents)
    direct = [m for m in cache[speaker]["all"] if m.get("work_account") == "direct"]
    heard = [m for m in cache[listener]["all"] if m.get("work_account") == "heard"]
    assert len(direct) == len(heard) == 1, [
        (m["event_type"], m["content"]) for m in cache[speaker]["all"]
    ]
    assert heard[0]["related_agent_id"] == speaker
    assert heard[0]["source_event_id"] != direct[0]["source_event_id"]
    memory = await db_session.get(Memory, heard[0]["id"])
    assert memory.metadata_json["origin_event_id"] == direct[0]["source_event_id"]
    assert all(not m.get("work_account") for m in cache[third]["all"])
    assert choose(listener, memories=cache[third]["all"]).message not in (WORK_RELAY, WORK_ACCOUNT)
    # Change the audience after midnight, without handing the new listener the old conversation.
    by_id = {a.id: a for a in agents}
    by_id[speaker].current_location_id, by_id[third].current_location_id = (
        by_id[third].current_location_id,
        cafe,
    )
    await db_session.commit()
    await service.run_tick(RUN)
    await service.run_tick(RUN)
    speech = list(
        await db_session.scalars(
            select(Event).where(
                Event.actor_agent_id == listener,
                Event.target_agent_id == third,
                Event.event_type == "speech",
            )
        )
    )
    assert [e.payload["message"] for e in speech] == [expected]
    public = (await client.get(f"/api/runs/{RUN}/world")).raise_for_status().json()
    relay = next(e for e in public["recent_events"] if e["id"] == speech[0].id)
    assert relay["payload"]["message"] == expected
    assert relay["target_agent_id"] == third and relay["actor_agent_id"] == listener
    assert not {
        "origin_event_id",
        "source_event_id",
        "belief_confidence",
        "work_account",
        "perspective",
    }.intersection(relay["payload"])
    assert (
        speech[0].world_time.date()
        > (await db_session.get(Event, heard[0]["source_event_id"])).world_time.date()
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "visibility,actor", [("private", f"{RUN}-alice"), ("public", f"{RUN}-bob")]
)
async def test_unverified_statement_cannot_authorize_relay(
    db_session, residents, visibility, actor
):
    _, _, cafe = residents
    work = make_event(
        "work",
        run_id=RUN,
        event_type="work",
        actor_agent_id=actor,
        location_id=cafe,
        visibility=visibility,
    )
    claim = make_event(
        "claim",
        run_id=RUN,
        event_type="speech",
        tick_no=2,
        actor_agent_id=f"{RUN}-alice",
        target_agent_id=f"{RUN}-neighbor",
        location_id=cafe,
        payload={"message": WORK_ACCOUNT, "origin_event_id": "work"},
    )
    for event in (work, claim):
        db_session.add(event)
        await db_session.flush()
        await MemoryPersistence(db_session).persist_tick_memories(RUN, [event])
    await db_session.flush()
    memories = list(
        await db_session.scalars(select(Memory).where(Memory.agent_id == f"{RUN}-neighbor"))
    )
    assert len(memories) == 1 and memories[0].metadata_json["perspective"] == "heard"
    assert "work_account" not in memories[0].metadata_json


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"message": WORK_RELAY},
        {"message": WORK_ACCOUNT},
        {"message": "claim", "source_event_id": "invented"},
    ],
)
async def test_model_cannot_publish_unsupported_claims(db_session, residents, monkeypatch, payload):
    service, pair, _ = residents
    attempted = []

    async def forged(agent_id, **kwargs):
        peer = kwargs["world"].get("nearby_agent_id")
        if peer in pair:
            attempted.append(agent_id)
            return ActionIntent(
                agent_id=agent_id, action_type="talk", target_agent_id=peer, payload=dict(payload)
            )
        return ActionIntent(agent_id=agent_id, action_type="rest")

    monkeypatch.setattr(service.agent_runtime, "react", forged)
    await service.run_tick(RUN)
    assert len(attempted) == 2
    assert not await db_session.scalar(select(Event).where(Event.event_type == "speech"))


async def speak(
    session,
    tick,
    actor,
    peer,
    message,
    cid="pair",
    visibility="public",
    time=None,
    place=None,
    occupants=None,
):
    event = make_event(
        f"speech-{tick}",
        location_id=place,
        run_id=RUN,
        event_type="speech",
        tick_no=tick,
        actor_agent_id=actor,
        target_agent_id=peer,
        visibility=visibility,
        payload={"conversation_id": cid, "participant_ids": [actor, peer], "message": message},
    )
    if occupants is not None:
        event.payload["encounter_id"] = "nearby"
    if time:
        event.world_time = datetime.fromisoformat(time)
    session.add(event)
    await session.flush()
    plaza = f"{RUN}-plaza"
    await record_social_growth(
        session,
        RUN,
        [event],
        {
            plaza: LocationState(
                id=plaza, name="plaza", occupants={actor, peer} if occupants is None else occupants
            )
        },
    )
    await session.flush()
    return event


@pytest.mark.asyncio
async def test_only_public_reciprocal_topics_carry_once_to_the_next_day(db_session, residents):
    from app.agent.memory_cache import MemoryCache
    from app.sim.shared_topics import remember_topics

    _, pair, cafe = residents
    a, b = sorted(pair)
    c = f"{RUN}-bob"
    evening = "2026-03-02T20:00"
    now = datetime.fromisoformat("2026-03-03T06:00")
    await speak(db_session, 168, a, b, "那家咖啡口味如何？", place=cafe, time=evening)
    await speak(db_session, 169, b, a, "有点苦。", time=evening)
    await speak(db_session, 170, a, b, "说说工作。", visibility="private", time=evening)
    await speak(db_session, 171, a, c, "喷泉好看吗？", cid="oneway", time=evening)
    await speak(db_session, 172, c, a, "天气怎么样？", cid="different", time=evening)
    group = await speak(db_session, 173, b, a, "晚饭呢？", time=evening)
    group.payload = {**group.payload, "participant_ids": [a, b, c]}
    await db_session.flush()
    await remember_topics(db_session, RUN, now, 288)
    await db_session.flush()
    agents = list(await db_session.scalars(select(Agent)))
    cache = await build_agent_memory_cache(session=db_session, run_id=RUN, agents=agents)
    assert not MemoryCache(cache[c]).shared_topics("2026-03-03")
    assert not MemoryCache(cache[a]).shared_topics("2026-03-04")
    topics = MemoryCache(cache[a]).shared_topics("2026-03-03")
    assert topics == {
        b: {"topic": "咖啡", "venue": cafe, "name": next(p.name for p in agents if p.id == b)}
    }
    assert not focus((await latest_growth(db_session, RUN, [a]))[a])
    choice = build_bundle_world_decision(
        scenario_id="narrative_world",
        world=dict(self_id=a, shared_topics=topics, current_location_id=cafe),
        nearby_agent_id=b,
        current_location_id=cafe,
        home_location_id="home",
    )
    assert choice.message.startswith("昨天") and "咖啡" in choice.message
    assert choice.payload["intent_source"] == "shared_topic"
    from app.sim.shared_topics import ANSWERS, QUESTIONS

    assert set(QUESTIONS.values()) == set(ANSWERS)
    for question, answer in ANSWERS.items():
        reply = choose("neighbor", last=question)
        assert reply.message == answer and reply.target_agent_id == "neighbor"
        assert reply.payload["intent_source"] == "direct_reply"
    await speak(db_session, 289, a, b, choice.message, time=now.isoformat(), cid="new")
    cache = await build_agent_memory_cache(session=db_session, run_id=RUN, agents=agents)
    for agent in (a, b):
        assert not MemoryCache(cache[agent]).shared_topics("2026-03-03")


@pytest.mark.asyncio
async def test_strategy_trial_transfer_and_disabling(db_session, residents, monkeypatch):
    a, b, c = [f"{RUN}-{name}" for name in ("alice", "neighbor", "bob")]

    async def skills(owner):
        return (await latest_growth(db_session, RUN, [owner])).get(owner, [])

    await speak(db_session, 1, a, c, TEACH)
    assert not await skills(c)
    for i, state in enumerate(["candidate", "trial", "enabled"]):
        await speak(db_session, 2 + i * 2, a, b, INVITE)
        reply = await speak(db_session, 3 + i * 2, b, a, ACCEPT)
        await record_social_growth(db_session, RUN, [reply], [])
        skill = invite_skill(await skills(a))
        assert skill["state"] == state and skill["attempts"] == skill["accepted"] == i + 1
        assert skill["source_event_id"] == reply.id
        assert (choose(b, growth=await skills(a)).message == INVITE) == (i > 0)
    assert choose(c, growth=await skills(a), level="acquaintance").message == TEACH
    await speak(db_session, 8, a, c, TEACH, visibility="private")
    assert not await skills(c)
    await speak(db_session, 9, a, c, TEACH)
    pupil = invite_skill(await skills(c))
    assert pupil["state"] == "trial" and pupil["attempts"] == 0
    await speak(db_session, 10, c, b, INVITE)
    await speak(db_session, 11, b, c, ACCEPT, cid="unrelated")
    assert invite_skill(await skills(c)) == pupil
    await speak(db_session, 12, b, c, DECLINE)
    assert invite_skill(await skills(c))["state"] == "disabled"
    assert not focus(await skills(c))
    assert invite_skill(await skills(a)) == skill
    monkeypatch.setattr(get_settings(), "agent_learning_enabled", False)
    await speak(db_session, 13, a, b, INVITE)
    await speak(db_session, 14, b, a, DECLINE)
    assert invite_skill(await skills(a)) == skill


@pytest.mark.asyncio
async def test_evening_to_morning_walk(db_session, residents, client):
    service, pair, _ = residents
    run = await db_session.get(SimulationRun, RUN)
    run.current_tick = 198
    await db_session.commit()
    for _ in range(3):
        await service.run_tick(RUN)
    plans = await latest_growth(db_session, RUN, list(pair))
    assert all(
        plans[p][0]["state"] == "open" and plans[p][0]["due"] == "2026-03-03" for p in pair
    ), plans
    db_session.expire_all()
    service = SimulationService(db_session)
    for _ in range(10):
        await service.run_tick(RUN)
        current = await latest_growth(db_session, RUN, list(pair))
        if all(current[p][0]["state"] == "fulfilled" for p in pair):
            break
    events = list(
        await db_session.scalars(
            select(Event).where(Event.actor_agent_id.in_(pair)).order_by(Event.tick_no)
        )
    )
    chain = [(e.tick_no, e.event_type, e.payload.get("message")) for e in events]
    assert all(current[p][0]["state"] == "fulfilled" for p in pair), chain
    for p in pair:
        assert current[p][0]["related_agent_id"] in pair - {p}
        assert current[p][0]["location_id"] == plans[p][0]["location_id"]
    speeches = [e for e in events if e.event_type == "speech"]
    assert len(speeches) == 4 and speeches[0].payload["message"] == choose("neighbor").message
    assert speeches[2].world_time.date() < speeches[3].world_time.date()
    assert [e.payload["message"] for e in speeches[1:]] == [
        TOMORROW,
        CONFIRM,
        REUNION,
    ]
    departures = {
        e.payload["movement_id"]: e.actor_agent_id for e in events if e.event_type == "move"
    }
    arrivals = await db_session.scalars(
        select(Event).where(Event.run_id == RUN, Event.event_type == "move_arrived")
    )
    assert {
        departures[e.payload["movement_id"]]
        for e in arrivals
        if e.payload["movement_id"] in departures
        and e.location_id == plans[next(iter(pair))][0]["location_id"]
        and speeches[2].tick_no < e.tick_no < speeches[3].tick_no
    } == pair
    public = (await client.get(f"/api/runs/{RUN}/world")).raise_for_status().json()
    meeting = next(
        e
        for e in public["recent_events"]
        if e["id"] == current[next(iter(pair))][0]["source_event_id"]
    )
    assert meeting["payload"]["message"] == REUNION
    assert "growth" not in meeting["payload"]


@pytest.mark.asyncio
async def test_only_matching_public_meeting_closes_both_records(db_session, residents):
    _, _, cafe = residents
    a, b, c = [f"{RUN}-{name}" for name in ("alice", "neighbor", "bob")]
    plaza = f"{RUN}-plaza"
    evening = "2026-03-02T20:00"
    morning = "2026-03-03T08:00"
    await speak(db_session, 1, a, b, TOMORROW, time=evening)
    await speak(db_session, 2, b, a, DECLINE, time=evening)
    assert not await latest_growth(db_session, RUN, [a, b])
    await speak(db_session, 3, a, b, TOMORROW, time=evening)
    await speak(db_session, 4, b, a, CONFIRM, time=evening)
    original = await latest_growth(db_session, RUN, [a, b])
    assert all(original[p][0]["state"] == "open" for p in (a, b))
    await speak(db_session, 5, b, a, REUNION, time=evening, place=plaza)
    await speak(db_session, 6, b, c, REUNION, time=morning, place=plaza)
    await speak(db_session, 7, b, a, REUNION, time=morning, place=cafe)
    await speak(db_session, 8, b, a, REUNION, time=morning, place=plaza, visibility="private")
    await speak(db_session, 9, b, a, REUNION, time=morning, place=plaza, occupants={b})
    assert await latest_growth(db_session, RUN, [a, b, c]) == original
    event = await speak(db_session, 10, b, a, REUNION, time=morning, place=plaza, occupants={a, b})
    updated = await latest_growth(db_session, RUN, [a, b, c])
    assert set(updated) == {a, b}
    assert all(
        updated[p][0]["source_event_id"] == event.id and not focus(updated[p]) for p in (a, b)
    )
