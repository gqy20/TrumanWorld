from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

from app.sim.tick_orchestrator import TickOrchestrator
from app.sim.town_population import daily_plan, routine, rota
from app.sim.world import AgentState, LocationState, WorldState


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
