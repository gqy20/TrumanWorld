import pytest

from app.agent.social_motives import maintenance


@pytest.mark.parametrize("minutes", [5, 60])
def test_contact_history_and_need_are_personal_and_bounded(minutes):
    world = dict(
        current_tick=72 * 60 // minutes,
        tick_minutes=minutes,
        recent_memories=[dict(related_agent_id="peer", tick_no=0, event_type="talk")],
    )
    close = dict(relationship_level="close_friend")
    distant = dict(relationship_level="acquaintance")
    assert maintenance(world, "other", close) == 0
    assert maintenance(dict(world, agreeableness=0), "peer", close) == 10
    assert maintenance(dict(world, agreeableness=1), "peer", close) == 14
    assert maintenance(world, "peer", distant) < maintenance(world, "peer", close) == 12
    world["self_mental_state"] = dict(need_pressure=True, dominant_need="belonging")
    assert maintenance(world, "peer", close) == 16
    world["self_mental_state"]["dominant_need"] = "physiological"
    assert maintenance(world, "peer", close) == 0


def test_latest_known_contact_resets_maintenance_and_future_contacts_do_not_count():
    world = dict(
        current_tick=36,
        tick_minutes=60,
        last_outing=dict(related_agent_id="peer", tick_no=0),
        recent_memories=[
            dict(related_agent_id="peer", tick_no=37, event_type="speech"),
            dict(related_agent_id="peer", tick_no=35, event_type="work"),
        ],
    )
    assert maintenance(world, "peer", dict(relationship_level="friend")) == 4
    world["recent_memories"].append(dict(related_agent_id="peer", tick_no=36, event_type="talk"))
    assert maintenance(world, "peer", dict(relationship_level="friend")) == 0
