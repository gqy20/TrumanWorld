from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.sim.tick_orchestrator import TickOrchestrator
from app.sim.town_population import assign_closing_shift, daily_plan, routine, rota
from app.sim.world import AgentState, LocationState, WorldState


@pytest.mark.parametrize("closing", [22, 23])
def test_late_shift_replaces_daytime_work_and_expires_with_the_contract(closing):
    profile = dict(
        tier="ordinary",
        number=13,
        workplace_location_id="cafe",
        cafe="cafe",
        plaza="plaza",
        shop="mall",
    )
    barista = SimpleNamespace(id="a", profile=profile)
    shop = dict(id="store", location_id="cafe", closing_hour=closing, price=150)
    job = dict(kind="employment", from_id="store", to_id="a", status="active", due=10)
    now = datetime(2026, 3, 3, 6)
    person = AgentState(id="a", name="Mia", location_id="home", workplace_id="cafe")
    world = WorldState(
        current_time=now,
        agents={"a": person},
        town_business=shop,
        locations={key: LocationState(id=key, name=key) for key in ("home", "cafe")},
    )
    ctx = SimpleNamespace(
        agents=[barista],
        world=world,
        tick=1,
        business=shop,
        state=dict(contracts=[job], hours_review={"base": 21}),
    )
    assign_closing_shift(ctx)
    assert f"{closing - 4}:00–{closing}:00" in barista.current_plan["evening"]
    world.current_time = now.replace(hour=12)
    assert routine(world, "a", profile, "home").action_type == "rest"
    world.current_time = now.replace(hour=closing - 4)
    assert routine(world, "a", profile, "home").target_location_id == "cafe"
    person.location_id = "cafe"
    world.current_time = now.replace(hour=closing - 1)
    assert routine(world, "a", profile, "home").action_type == "work"
    world.current_time = now.replace(hour=closing)
    assert routine(world, "a", profile, "home").target_location_id == "home"
    world.current_time = now + timedelta(days=1)
    assert rota(profile, world.current_time.date(), shop)[0] == 11
    ctx.tick = 11
    assign_closing_shift(ctx)
    assert "closing_shift" not in shop
    assert barista.current_plan == daily_plan(profile, world.current_time.date())


@pytest.mark.asyncio
async def test_ordinary_day_skips_reactor_and_adapts_to_cash_capacity_and_shutdown():
    profile = dict(
        tier="ordinary",
        number=1,
        workplace_location_id="office",
        cafe="cafe",
        plaza="plaza",
        shop="mall",
    )
    person = AgentState(id="a", name="Emma", location_id="home")
    world = WorldState(
        current_time=datetime(2026, 3, 2, 12),
        agents={"a": person},
        locations={
            key: LocationState(id=key, name=key)
            for key in ["cafe", "home", "office", "plaza", "mall"]
        },
        economic_balances={"a": 500},
        town_business={"location_id": "cafe", "price": 150, "closing_hour": 21},
    )
    today = world.current_time.date()
    assert daily_plan(profile, today) != daily_plan(profile, today + timedelta(days=1))
    engine = Mock()
    action = await TickOrchestrator.decide_intent_for_agent(
        engine,
        agent_id="a",
        runtime_agent_id="resident-02",
        world=world,
        current_goal=None,
        current_location_id="home",
        home_location_id="home",
        current_status={},
        profile=profile,
        recent_events=[],
    )
    engine.agent_runtime.react.assert_not_called()
    assert action.target_location_id == "office"
    person.location_id = "office"
    assert routine(world, "a", profile, "home").action_type == "work"
    person.location_id = "home"
    world.current_time = world.current_time.replace(hour=rota(profile, today)[1], minute=30)
    assert routine(world, "a", profile, "home").target_location_id == "cafe"
    world.economic_balances["a"] = 0
    assert routine(world, "a", profile, "home").action_type == "rest"
    world.economic_balances["a"] = 500
    world.locations["cafe"].capacity = 0
    assert routine(world, "a", profile, "home").action_type == "rest"
    world.locations["cafe"].capacity = 6
    world.town_business["closing_hour"] = 7
    assert routine(world, "a", profile, "home").action_type == "rest"


def test_short_reply_only_once_to_present_speaker():
    from app.sim.social import GOODBYE
    from app.sim.world import ActiveConversationState

    profile = dict(number=1, workplace_location_id=None, cafe="cafe", plaza="home", shop="home")
    actors = {k: AgentState(id=k, name=k, location_id="home") for k in "ab"}
    chat = ActiveConversationState(
        id="meeting",
        location_id="home",
        participant_ids=["a", "b"],
        active_speaker_id="b",
        last_tick_no=1,
        last_message_summary="喝杯咖啡吗？",
        turn_count=1,
        repeat_count=1,
    )
    world = WorldState(
        current_time=datetime(2026, 3, 2, 21), agents=actors, active_conversations={"meeting": chat}
    )
    reply = routine(world, "a", profile, "home")
    assert reply.target_agent_id == "b" and reply.payload["message"] == "今天先不买了。"
    chat.last_message_summary = GOODBYE
    assert routine(world, "a", profile, "home").action_type == "rest"
    chat.last_message_summary = "喝杯咖啡吗？"
    chat.repeat_count = 2
    assert routine(world, "a", profile, "home").action_type == "rest"
    chat.repeat_count = 1
    chat.turn_count = 2
    assert routine(world, "a", profile, "home").action_type == "rest"
    chat.turn_count = 1
    actors["b"].location_id = "away"
    assert routine(world, "a", profile, "home").action_type == "rest"


def test_yesterday_topic_prefers_trusted_present_partner_and_ends_after_third_turn():
    from app.agent.memory_cache import MemoryCache
    from app.sim.shared_topics import ANSWERS, FOLLOW_UP, QUESTIONS
    from app.sim.world import ActiveConversationState

    now = datetime(2026, 3, 3, 19)
    number = next(i for i in range(24) if rota({"number": i}, now.date())[3] == 0)
    profile = dict(number=number, workplace_location_id=None, cafe="cafe", plaza="p", shop="p")
    actors = {k: AgentState(id=k, name=k, location_id="p") for k in "abcd"}
    world = WorldState(current_time=now, agents=actors)
    memory = MemoryCache(
        dict(
            shared_topics=[
                dict(day="2026-03-03", related_agent_id=k, content="咖啡", location_id="p", name=k)
                for k in "bcd"
            ]
        )
    )
    actors["d"].location_id = "away"

    def decide():
        return routine(
            world,
            "a",
            profile,
            "home",
            memory=memory,
            relationships={"d": {"trust": 1.0}, "c": {"trust": 0.8}},
        )

    opening = decide()
    assert opening.target_agent_id == "c" and opening.payload["message"] == QUESTIONS["咖啡"]
    chat = ActiveConversationState(
        id="chat",
        location_id="p",
        participant_ids=["a", "c"],
        active_speaker_id="c",
        last_tick_no=2,
        last_message_summary=ANSWERS[QUESTIONS["咖啡"]],
        turn_count=2,
    )
    world.active_conversations["chat"] = chat
    assert decide().payload["message"] == FOLLOW_UP[chat.last_message_summary]
    chat.participant_ids.append("b")
    assert decide().action_type == "rest"
    chat.participant_ids.pop()
    chat.turn_count = 3
    assert decide().action_type == "rest"
    world.active_conversations.clear()
    world.current_time += timedelta(days=1, minutes=5)
    assert decide().payload.get("intent_source") != "shared_topic"


def test_idle_regular_resident_can_answer_recent_question_after_session_ends():
    from app.sim.shared_topics import ANSWERS, QUESTIONS

    people = {k: AgentState(id=k, name=k, location_id="home") for k in "ab"}
    world = WorldState(
        current_time=datetime(2026, 3, 3, 7),
        current_tick=9,
        agents=people,
    )
    profile = dict(number=3, workplace_location_id=None, cafe="c", plaza="p", shop="s")
    question = dict(
        event_type="speech",
        actor_agent_id="b",
        target_agent_id="a",
        tick_no=8,
        message=QUESTIONS["工作"],
    )

    def choose(*history):
        return routine(world, "a", profile, "home", recent_events=history)

    answer = choose(question)
    assert (
        answer.target_agent_id == "b" and answer.payload["message"] == ANSWERS[question["message"]]
    )
    assert choose(dict(question, event_type="talk_rejected")).action_type == "rest"
    assert choose(dict(question, tick_no=7)).action_type == "rest"
    assert choose(dict(question, tick_no=10)).action_type == "rest"
    assert choose(dict(question, message="随意输入")).action_type == "rest"
    reply = dict(question, actor_agent_id="a", target_agent_id="b", tick_no=9)
    assert choose(reply, question).action_type == choose(question, reply).action_type == "rest"
    people["b"].location_id = "p"
    assert choose(question).action_type == "rest"
