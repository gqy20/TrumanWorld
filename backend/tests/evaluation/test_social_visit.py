import pytest

from app.agent.social_visit import visit


def evening(**changes):
    return dict(
        {
            "self_id": "resident",
            "current_location_id": "home",
            "current_goal": "talk",
            "current_tick": 80,
            "hour": 18,
            "social_location_ids": ["plaza", "cafe"],
            "recent_memories": [
                dict(
                    event_type="speech", related_agent_id="friend", location_id="cafe", tick_no=60
                ),
                dict(event_type="talk", related_agent_id="peer", location_id="plaza", tick_no=55),
            ],
        },
        **changes,
    )


def test_new_resident_can_carry_out_a_plan_without_knowing_anyone():
    world = evening(
        home_location_id="home",
        hour=9,
        recent_memories=[],
        public_destinations={"cafe": "cafe", "plaza": "plaza"},
    )
    assert visit(world, None).target_location_id == "cafe"
    world["current_goal"] = "wander"
    walk = visit(world, None)
    assert walk.target_location_id == "plaza" and walk.payload["intent_source"] == "self_walk"
    assert not visit(dict(world, unavailable_location_ids=["cafe", "plaza"]), None)
    assert not visit(dict(world, growth=[dict(kind="outing", state="open")]), None)
    assert not visit(dict(world, hour=22), None)
    world.update(recent_memories=[dict(event_type="move", tick_no=79)])
    assert not visit(world, None)
    world.update(current_location_id="plaza", public_destinations={"cafe": "cafe"})
    assert visit(world, None).action_type == "rest"
    assert visit(world, "friend") is None


def test_seeks_remembered_place_and_prioritizes_unfinished_business():
    world = evening()
    decision = visit(world, None)
    assert decision.action_type == "move"
    assert decision.target_location_id == "cafe"
    assert not decision.target_agent_id and not decision.payload
    world["growth"] = [dict(kind="issue", state="open", related_agent_id="peer")]
    assert visit(world, None).target_location_id == "plaza"
    world["unavailable_location_ids"] = ["plaza"]
    assert visit(world, None).target_location_id == "cafe"
    assert visit(world, "friend") is None


@pytest.mark.parametrize(
    "changes",
    [
        dict(hour=22),
        dict(current_goal="work"),
        dict(current_goal="rest"),
        dict(location_occupants=[dict(id="other")]),
        dict(world_rules_summary={"available_actions": ["talk"]}),
        dict(conversation_state={"active_speaker_id": "peer"}),
        dict(pending_reply={"agent_id": "peer"}),
        dict(director_directives=[{"id": "request"}]),
        dict(self_mental_state=dict(need_pressure=True, dominant_need="physiological")),
        dict(growth=[dict(kind="commitment", state="open")]),
        dict(growth=[dict(kind="outing", state="open")]),
        dict(recent_memories=[]),
        dict(current_tick=50),
        dict(current_tick=9000),
        dict(social_location_ids=["other"]),
    ],
)
def test_no_speculative_or_conflicting_visit(changes):
    assert visit(evening(**changes), None) is None


def test_waits_briefly_then_leaves_without_repeated_travel():
    world = evening(current_location_id="cafe")
    world["recent_memories"].insert(0, dict(event_type="move", tick_no=79))
    assert visit(world, None).action_type == "rest"
    world["current_tick"] = 83
    assert visit(world, None) is None
    world["current_location_id"] = "home"
    assert visit(world, None) is None
    world["tick_minutes"] = 60
    assert visit(world, None).target_location_id == "cafe"


def test_newer_contact_at_private_place_invalidates_old_lead():
    world = evening(
        current_goal="rest", self_mental_state=dict(need_pressure=True, dominant_need="belonging")
    )
    assert visit(world, None).target_location_id == "cafe"
    world["recent_memories"].append(
        dict(event_type="speech", related_agent_id="friend", location_id="house", tick_no=75)
    )
    assert visit(world, None).target_location_id == "plaza"
