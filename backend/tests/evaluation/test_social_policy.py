from app.agent.social_policy import observe, trace, cooling_down


def test_pause_uses_simulated_minutes_and_same_place():
    memory = dict(tick_no=1, related_agent_id="b", location_id="here", event_type="speech")
    world = dict(
        current_tick=4, tick_minutes=5, current_location_id="here", recent_memories=[memory]
    )
    assert cooling_down(world, "b")
    assert not cooling_down(world, "c")
    assert not cooling_down(dict(world, current_tick=5), "b")
    assert not cooling_down(dict(world, tick_minutes=60), "b")


def test_nested_diagnostics_are_isolated():
    with observe() as outer:
        trace("alone")
        with observe() as inner:
            trace("nearby", 2)
    trace("ignored")
    assert outer == {"alone": 1}
    assert inner == {"nearby": 2}
