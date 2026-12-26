"""Personal event views use recipients at occurrence, never today's location."""

import pytest
from sqlalchemy import select

from app.scenario.runtime_config import build_scenario_runtime_config
from app.sim.action_resolver import ActionIntent
from app.sim.agent_snapshot_builder import build_agent_recent_events
from app.sim.context import load_active_conversations
from app.sim.service import SimulationService
from app.store.models import Event, Memory
from app.store.repositories import AgentRepository, EventRepository
from tests.factories import make_agent, make_event, make_location, make_run


async def test_event_audience_filters_before_ranking_and_honors_target_lists(db_session):
    run = make_run("campus", scenario_type="campus_world")
    cafe = make_location("cafe", run_id=run.id)
    agents = [
        make_agent(role, run_id=run.id, location_id=cafe.id, profile={"world_role": role})
        for role in ("student", "friend", "mentor", "cast")
    ]
    db_session.add_all([run, cafe, *agents])
    db_session.add_all(
        [
            make_event(
                "group",
                run_id=run.id,
                actor_agent_id="student",
                target_agent_id="mentor",
                event_type="speech",
                visibility="private",
                location_id=cafe.id,
                payload={"participant_ids": ["student", "mentor", "friend"], "message": "group"},
            ),
            make_event(
                "broadcast",
                run_id=run.id,
                event_type="director_broadcast",
                visibility="system",
                payload={"message": "support"},
            ),
            make_event(
                "targeted",
                run_id=run.id,
                event_type="director_activity",
                visibility="system",
                payload={"message": "targeted", "target_agent_ids": ["mentor"]},
            ),
            make_event(
                "empty",
                run_id=run.id,
                event_type="director_activity",
                visibility="system",
                payload={"message": "empty", "target_agent_ids": []},
            ),
        ]
    )
    for i in range(7):
        db_session.add(
            make_event(
                f"other-{i}",
                run_id=run.id,
                tick_no=i + 2,
                event_type="speech",
                actor_agent_id="student",
                target_agent_id="mentor",
                location_id=cafe.id,
                payload={"message": "unrelated"},
            )
        )
    await db_session.commit()
    roles = build_scenario_runtime_config(run.scenario_type).support_role_set()
    recent = await build_agent_recent_events(
        session=db_session,
        run_id=run.id,
        agents=agents,
        agent_states={},
        location_states={},
        support_roles=roles,
    )
    assert {item["message"] for item in recent["friend"]} == {"group", "support"}
    assert recent["cast"] == []
    repo = AgentRepository(db_session)
    for role in ("student", "friend", "mentor", "cast"):
        events = await repo.list_recent_events(
            run.id,
            role,
            current_location_id=cafe.id,
            include_director_system_events=role in roles,
            limit=20,
        )
        messages = {item.payload["message"] for item in events}
        assert ("targeted" in messages) == (role == "mentor")
        assert ("support" in messages) == (role in roles)
        assert ("group" in messages) == (role != "cast")
        assert "empty" not in messages


async def test_join_does_not_replay_previous_speech_in_summary(db_session):
    run = make_run("join")
    db_session.add(run)
    for tick, kind, members in [
        (1, "speech", ["a", "b"]),
        (2, "conversation_joined", ["a", "b", "c"]),
    ]:
        db_session.add(
            make_event(
                f"e{tick}",
                run_id=run.id,
                tick_no=tick,
                event_type=kind,
                location_id="cafe",
                payload={
                    "conversation_id": "chat",
                    "participant_ids": members,
                    "speaker_agent_id": "a",
                    "message": "original?",
                },
            )
        )
    await db_session.commit()
    conversations = await load_active_conversations(
        event_repo=EventRepository(db_session), run_id=run.id, current_tick=2
    )
    assert not conversations["chat"].last_message_summary
    assert not conversations["chat"].open_question


@pytest.mark.parametrize("isolated", [False, True])
@pytest.mark.parametrize("visibility", ["private", "public"])
@pytest.mark.usefixtures("archive_inserted_test_runs")
async def test_only_public_speech_creates_bystander_memory(db_session, isolated, visibility):
    run = make_run("audience", current_tick=41, scenario_type="narrative_world")
    cafe = make_location("cafe", run_id=run.id)
    other = make_location("other", run_id=run.id)
    db_session.add_all([run, cafe, other])
    for person in ["alice", "bob", "truman", "away"]:
        db_session.add(
            make_agent(
                person,
                run_id=run.id,
                name=person,
                location_id=other.id if person == "away" else cafe.id,
            )
        )
    await db_session.commit()
    service = SimulationService(db_session)
    intents = [
        ActionIntent(
            agent_id="alice",
            action_type="talk",
            target_agent_id="bob",
            payload={
                "message": "TEST_SPEECH",
                "visibility": visibility,
                "participant_ids": ["away"],
                "conversation_id": "forged",
            },
        )
    ]
    if isolated:
        await service.run_tick_isolated(run.id, db_session.bind, intents)
    else:
        await service.run_tick(run.id, intents)
    event = (await db_session.scalars(select(Event).where(Event.event_type == "speech"))).one()
    assert "observer_memories" not in event.payload
    assert "away" not in event.payload.get("participant_ids", [])
    assert event.payload.get("conversation_id") != "forged"
    records = (
        await db_session.scalars(select(Memory).where(Memory.source_event_id == event.id))
    ).all()
    assert {m.agent_id for m in records if m.memory_type == "observation"} == (
        {"truman"} if visibility == "public" else set()
    )
    assert {m.agent_id for m in records if m.memory_type != "observation"} == {"alice", "bob"}
    assert all("TEST_SPEECH" in m.content for m in records)
