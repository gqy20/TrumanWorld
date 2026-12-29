"""Authoritative work evidence, independent of model-supplied provenance."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.agent.memory_cache import MemoryCache
from app.scenario.bundle_world.heuristics import build_bundle_world_decision
from app.sim.agent_snapshot_builder import build_agent_memory_cache
from app.sim.memory_persistence import MemoryPersistence
from app.sim.social import VERIFY, WORK_ACCOUNT, WORK_RELAY, work_message
from app.store.models import Event, Memory, Relationship
from scripts.social_week import summarize
from tests.factories import make_event, make_run, make_run_with_location_agents


@pytest.fixture
async def people(db_session):
    run, place, agents = make_run_with_location_agents(
        "town", location_id="shop", agents=[dict(agent_id=name) for name in "abcde"]
    )
    db_session.add_all([run, place, *agents])
    for peer, source, trust in [("b", "a", 0.9), ("c", "b", 0.8), ("d", "c", 1.0), ("e", "a", 0.1)]:
        db_session.add(
            Relationship(id=peer, run_id=run.id, agent_id=peer, other_agent_id=source, trust=trust)
        )
    await db_session.commit()
    return agents


async def record(
    db, tick, actor, target=None, message=None, visibility="public", event_type="speech"
):
    event = make_event(
        f"e{tick}",
        run_id="town",
        event_type=event_type,
        tick_no=tick,
        actor_agent_id=actor,
        target_agent_id=target,
        location_id="shop",
        visibility=visibility,
        payload={"message": message} if message else {},
    )
    db.add(event)
    await db.flush()
    await MemoryPersistence(db).persist_tick_memories("town", [event])
    await db.commit()
    return event


async def caches(db, people):
    return {
        name: MemoryCache(data)
        for name, data in (
            await build_agent_memory_cache(session=db, run_id="town", agents=people)
        ).items()
    }


@pytest.mark.asyncio
async def test_three_hops_no_echoes_and_no_hidden_path_in_model_memory(db_session, people):
    await record(db_session, 1, "a", event_type="work")
    for tick in range(2, 9):
        await record(db_session, tick, "a", event_type="plan")
    cache = await caches(db_session, people)
    assert cache["a"].work_tip("shop", "b") == WORK_ACCOUNT
    assert not cache["a"].work_tip("other", "b")
    assert not work_message({"nearby_agent_id": "b", "work_tips": {"b": WORK_ACCOUNT}}, "c")
    await record(db_session, 9, "a", "b", WORK_ACCOUNT)
    cache = await caches(db_session, people)
    assert not cache["a"].work_tip("shop", "b")
    assert not cache["b"].work_tip("shop", "a")
    assert not cache["c"].work_tip("shop", "d")
    assert cache["b"].work_tip("shop", "c") == WORK_RELAY
    await record(db_session, 10, "b", "c", WORK_RELAY)
    cache = await caches(db_session, people)
    assert cache["c"].work_tip("shop", "d") == WORK_RELAY
    assert not cache["c"].work_tip("shop", "a")
    assert not cache["c"].work_tip("shop", "b")
    assert all(
        not {"event_path", "origin_event_id", "speakers"}.intersection(m)
        for m in cache["c"].recall()
    )
    await record(db_session, 11, "c", "d", WORK_RELAY)
    cache = await caches(db_session, people)
    assert not cache["d"].work_tip("shop", "e")
    memories = list(await db_session.scalars(select(Memory)))
    last = next(m for m in memories if m.agent_id == "d")
    assert last.source_event_id == "e11"
    assert last.metadata_json["origin_event_id"] == "e1"
    assert last.metadata_json["event_path"] == ["e9", "e10"]
    assert last.belief_confidence == pytest.approx(0.8 * 0.9**2)
    audit = summarize(list(await db_session.scalars(select(Event))), [], memories, "none")
    assert (audit["reports"], audit["unsupported"], audit["max_hops"]) == (3, 0, 3)


@pytest.mark.asyncio
async def test_later_work_does_not_repeat_the_same_tip_to_the_same_listener(db_session, people):
    await record(db_session, 1, "a", event_type="work")
    await record(db_session, 2, "a", "b", WORK_ACCOUNT)
    await record(db_session, 3, "a", event_type="work")
    cache = (await caches(db_session, people))["a"]
    assert not cache.work_tip("shop", "b")
    assert cache.work_tip("shop", "c") == WORK_ACCOUNT


@pytest.mark.asyncio
async def test_low_trust_private_and_revoked_sources_cannot_grant_proof(db_session, people):
    await record(db_session, 1, "a", event_type="work")
    account = await record(db_session, 2, "a", "b", WORK_ACCOUNT)
    await record(db_session, 3, "b", "c", WORK_RELAY)
    await record(db_session, 4, "a", "e", WORK_ACCOUNT)
    assert (await caches(db_session, people))["e"].work_tip("shop", "c") == VERIFY
    await record(db_session, 5, "e", "d", WORK_RELAY)
    assert not (await caches(db_session, people))["d"].work_tip("shop", "b")
    account.visibility = "private"
    await db_session.commit()
    assert not (await caches(db_session, people))["c"].work_tip("shop", "d")
    await record(db_session, 6, "c", "d", WORK_RELAY)
    assert not (await caches(db_session, people))["d"].work_tip("shop", "a")
    assert all(
        "work_account" not in m.metadata_json
        for m in await db_session.scalars(select(Memory).where(Memory.agent_id == "d"))
    )


@pytest.mark.asyncio
async def test_two_routes_to_same_origin_do_not_increase_belief(db_session, people):
    await record(db_session, 1, "a", event_type="work")
    await record(db_session, 2, "a", "b", WORK_ACCOUNT)
    # No c->a relationship. A higher-trust intermediary must not multiply the evidence.
    await record(db_session, 3, "a", "c", WORK_ACCOUNT)
    await record(db_session, 4, "b", "c", WORK_RELAY)
    cache = await caches(db_session, people)
    assert cache["c"].work_tip("shop", "d") == VERIFY
    assert [m["source_event_id"] for m in cache["c"].recent(6) if m.get("work_account")] == ["e3"]


@pytest.mark.asyncio
async def test_cross_run_or_wrong_addressee_invalidates_chain(db_session, people):
    await record(db_session, 1, "a", event_type="work")
    first = await record(db_session, 2, "a", "b", WORK_ACCOUNT)
    await record(db_session, 3, "b", "c", WORK_RELAY)
    db_session.add(make_run("other"))
    await db_session.flush()
    db_session.add(
        make_event(
            "foreign",
            run_id="other",
            event_type="work",
            tick_no=1,
            actor_agent_id="a",
            location_id="shop",
        )
    )
    last = await db_session.scalar(select(Memory).where(Memory.agent_id == "c"))
    last.metadata_json = {**last.metadata_json, "origin_event_id": "foreign"}
    await db_session.commit()
    assert not (await caches(db_session, people))["c"].work_tip("shop", "d")
    last.metadata_json = {**last.metadata_json, "origin_event_id": "e1"}
    first.target_agent_id = "d"
    await db_session.commit()
    assert not (await caches(db_session, people))["c"].work_tip("shop", "d")


@pytest.mark.asyncio
async def test_speaker_can_initiate_after_evidence_falls_out_of_prompt(db_session, people):
    await record(db_session, 1, "a", event_type="work")
    work = await db_session.scalar(select(Memory).where(Memory.agent_id == "a"))
    work.created_at = datetime(2024, 1, 1, tzinfo=UTC)
    for tick in range(2, 9):
        await record(db_session, tick, "a", event_type="plan")
    cache = (await caches(db_session, people))["a"]
    assert all(m["event_type"] != "work" for m in cache.recent(6))
    decision = build_bundle_world_decision(
        world={
            "nearby_agent_id": "b",
            "current_location_id": "shop",
            "current_tick": 9,
            "recent_memories": cache.recent(6),
            "work_tips": {"b": cache.work_tip("shop", "b")},
        },
        scenario_id="narrative_world",
        nearby_agent_id="b",
        current_location_id="shop",
        home_location_id="home",
        agent_id="a",
    )
    assert (decision.action_type, decision.target_agent_id, decision.message) == (
        "talk",
        "b",
        WORK_ACCOUNT,
    )
