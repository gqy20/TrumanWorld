"""Behavior ranking under fixed commitments, context and elapsed world time."""

import pytest

from app.agent.goals import rank_goals
from app.agent.memory_cache import MemoryCache
from app.scenario.bundle_world.heuristics import build_bundle_world_decision
from app.sim.agent_snapshot_builder import build_agent_memory_cache
from app.sim.social import CONFIRM, GOODBYE, INVITE, INVITE_TOPIC, TOMORROW
from app.store.models import AgentGrowth
from tests.factories import make_event, make_run_with_location_agents


def evening(**overrides):
    return {
        "current_location_id": "cafe",
        "self_id": "alice",
        "world_role": "cast",
        "social_location_ids": ["plaza", "cafe"],
        "current_time": "2026-03-03T18:00:00+00:00",
        "hour": 18,
        "current_tick": 24,
        "tick_minutes": 60,
        "nearby_relationship": {"relationship_level": "friend", "trust": 0.6},
        "growth": [{"kind": "skill", "topic": INVITE_TOPIC, "state": "enabled"}],
        "last_outing": {
            "related_agent_id": "neighbor",
            "tick_no": 17,
            "location_id": "plaza",
            "due": "2026-03-03",
        },
        **overrides,
    }


def decide(world, peer="neighbor"):
    return build_bundle_world_decision(
        world=world,
        scenario_id="narrative_world",
        nearby_agent_id=peer,
        current_location_id=world["current_location_id"],
        home_location_id="home",
    )


@pytest.mark.parametrize("goal", ["work", "commute"])
def test_alone_at_home_does_not_require_a_greeting_or_memory_to_commute(goal):
    world = evening(
        hour=8,
        current_goal=goal,
        current_location_id="home",
        workplace_location_id="office",
        recent_memories=[],
    )
    move = decide(world, peer=None)
    assert (move.action_type, move.target_location_id) == ("move", "office")
    assert decide(dict(world, unavailable_location_ids=["office"]), peer=None).action_type == "rest"


def test_solo_commute_checks_the_residents_own_shift():
    world = evening(
        current_goal="work",
        current_location_id="home",
        home_location_id="home",
        workplace_location_id="office",
        weekday_name="Monday",
        tick_minutes=5,
        work_schedule=dict(start_hour=9, end_hour=17, work_days=["monday"]),
    )
    assert decide(dict(world, hour=6), None).action_type == "rest"
    assert decide(dict(world, hour=8, minute=45), None).target_location_id == "office"
    assert decide(dict(world, hour=9, weekday_name="Sunday"), None).action_type == "rest"
    assert decide(dict(world, hour=17), None).action_type == "rest"


def test_working_resident_keeps_shift_but_can_make_plans_for_tomorrow():
    work = evening(current_goal="work", workplace_location_id="cafe", hour=10)
    assert decide(work).message != INVITE
    question = dict(
        active_speaker_id="neighbor",
        participant_ids=["alice", "neighbor"],
        last_message_summary=INVITE,
    )
    assert decide(dict(work, conversation_state=question)).message == GOODBYE
    early = dict(work, hour=6, work_schedule=dict(start_hour=7, end_hour=15))
    assert decide(dict(early, conversation_state=question)).message != GOODBYE
    question["last_message_summary"] = TOMORROW
    assert decide(dict(work, conversation_state=question)).message == CONFIRM


def test_home_greeting_pause_does_not_block_replies_or_plans():
    speech = dict(tick_no=21, related_agent_id="bob", location_id="home", event_type="speech")
    home = evening(
        current_location_id="home",
        tick_minutes=5,
        recent_memories=[speech],
        growth=[],
        last_outing=None,
    )
    assert decide(home).payload["intent_source"] == "social_pause"
    assert decide(dict(home, current_tick=25)).action_type == "talk"
    assert decide(dict(home, message_hint="hello")).message == "hello"
    assert decide(dict(home, pending_reply={"from_agent_id": "neighbor"})).action_type == "talk"
    active = {
        "participant_ids": ["alice", "neighbor"],
        "active_speaker_id": "neighbor",
        "last_message_summary": TOMORROW,
    }
    assert decide(dict(home, conversation_state=active)).message == CONFIRM
    assert decide(dict(home, growth=evening()["growth"])).message == TOMORROW
    cafe = dict(
        home, current_location_id="cafe", recent_memories=[dict(speech, location_id="cafe")]
    )
    assert decide(cafe).action_type == "talk"


def test_return_home_before_sleep_instead_of_starting_another_chat():
    late = evening(hour=22, current_goal="rest")
    for world in [late, evening(current_goal="go_home")]:
        decision = decide(world)
        assert decision.action_type == "move" and decision.target_location_id == "home"
    assert decide(evening(hour=21, current_goal="rest")).target_location_id != "home"
    assert decide(dict(late, cafe_offer={"location_id": "cafe"})).target_location_id != "home"
    assert decide(dict(late, unavailable_location_ids=["home"])).target_location_id != "home"
    assert decide(dict(late, location_hint="office"), peer=None).target_location_id == "office"
    active = dict(
        late,
        conversation_state={
            "participant_ids": ["alice", "neighbor"],
            "last_message_summary": TOMORROW,
            "active_speaker_id": "neighbor",
        },
    )
    assert decide(active).action_type == "talk"


@pytest.mark.parametrize("minutes", [5, 60])
def test_same_peer_invitation_decays_by_world_time(minutes):
    week = []
    last = None
    for day in range(7):
        now = day * 1440 // minutes
        world = evening(current_tick=now, tick_minutes=minutes, last_outing=last)
        response = decide(world)
        week.append(response.message == TOMORROW)
        if week[-1]:
            last = {
                "tick_no": now + 17 * 60 // minutes,
                "related_agent_id": "neighbor",
                "location_id": "plaza",
            }
    assert week == [True, False, True, False, True, False, True]
    assert decide(evening(), "different_friend").message == TOMORROW
    ranking = rank_goals(evening(), "neighbor", can_invite=True)
    assert ranking[0].name == "check_in"
    assert next(r for r in ranking if r.name == "invite").factors["repeat"] < 0


def test_visible_alternatives_and_private_topics():
    world = evening(
        location_occupants=[{"id": i} for i in ("alice", "neighbor", "bob", "charlie")],
        recent_memories=[{"related_agent_id": "bob", "event_type": "speech"}],
    )
    assert decide(world).target_agent_id == "charlie"
    world["pending_reply"] = {"from_agent_id": "neighbor"}
    assert decide(world).target_agent_id == "neighbor"
    world.pop("pending_reply")
    world["growth"].append(
        {"kind": "issue", "state": "open", "related_agent_id": "neighbor", "content": "private"}
    )
    followup = decide(world)
    assert followup.target_agent_id == "neighbor" and "private" not in followup.message
    assert not followup.payload


def test_duty_recovery_and_priority():
    world = evening(current_goal="work", workplace_location_id="office")
    assert decide(world).target_location_id == "office"
    world["workplace_location_id"] = "cafe"
    assert decide(world).action_type == "work"
    world["world_rules_summary"] = {"available_actions": ["talk", "rest"]}
    assert decide(world).action_type == "talk"
    world["self_mental_state"] = {"need_pressure": True, "dominant_need": "physiological"}
    assert decide(world).action_type == "rest"
    world["message_hint"] = "director"
    assert decide(world).message == "director"


@pytest.mark.asyncio
async def test_fulfilled_outing_stays_personal_and_out_of_open_tasks(db_session):
    run, loc, agents = make_run_with_location_agents(
        "run", agents=[{"agent_id": "alice"}, {"agent_id": "bob"}]
    )
    event = make_event(
        "reunion", run_id=run.id, event_type="speech", actor_agent_id="alice", target_agent_id="bob"
    )
    db_session.add_all([run, loc, *agents, event])
    await db_session.flush()
    db_session.add(
        AgentGrowth(
            id="done",
            run_id=run.id,
            agent_id="alice",
            kind="outing",
            topic="morning_walk",
            tick_no=17,
            source_event_id=event.id,
            details={
                "related_agent_id": "bob",
                "state": "fulfilled",
                "due": "2026-03-03",
                "location_id": loc.id,
                "content": "private",
            },
        )
    )
    await db_session.flush()
    data = await build_agent_memory_cache(session=db_session, run_id=run.id, agents=agents)
    alice = MemoryCache(data["alice"])
    assert not alice.growth
    assert alice.last_outing == {
        "related_agent_id": "bob",
        "tick_no": 17,
        "due": "2026-03-03",
        "location_id": loc.id,
    }
    assert MemoryCache(data["bob"]).last_outing is None
