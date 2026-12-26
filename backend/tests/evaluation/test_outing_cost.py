import pytest

from app.agent.outing_cost import repetition


@pytest.mark.parametrize("minutes", [5, 60])
def test_same_outing_decays_by_simulated_time(minutes):
    last = dict(related_agent_id="peer", location_id="plaza", tick_no=5)
    world = dict(tick_minutes=minutes, last_outing=last, social_location_ids=["plaza"])
    costs = []
    for hours in (-1, 0, 6, 12, 18, 24, 48):
        world["current_tick"] = 5 + hours * 60 // minutes
        costs.append(repetition(world, "peer", hours=24, follow_up=False))
    assert costs == [0, 48, 45, 36, 21, 0, 0]


def test_novelty_is_specific_to_the_peer_and_uses_only_known_history():
    last = dict(related_agent_id="peer", location_id="cafe", tick_no=5)
    world = dict(current_tick=5, tick_minutes=60, last_outing=last, social_location_ids=["plaza"])
    assert repetition(world, "other", hours=24, follow_up=False) == 0
    assert repetition(world, "peer", hours=24, follow_up=False) == 12
    last["location_id"] = "plaza"
    assert repetition(world, "peer", hours=24, follow_up=True) == 12
    report = dict(source_event_id="e", work_account={"hops": 1}, related_agent_id="peer", tick_no=6)
    world["recent_memories"] = [report]
    assert repetition(world, "peer", hours=24, follow_up=False) == 48
    world["current_tick"] = 6
    assert repetition(world, "peer", hours=24, follow_up=False) == 12
    report["related_agent_id"] = "other"
    assert repetition(world, "peer", hours=24, follow_up=False) == 48
    assert repetition(world, "peer", hours=0, follow_up=False) == 0
