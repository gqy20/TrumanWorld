from dataclasses import replace

from app.agent.social_policy import observe, policy
from app.sim.social import TOMORROW, WORK_ACCOUNT
from tests.evaluation.test_goals import decide, evening


def group(**kwargs):
    return evening(
        location_occupants=[{"id": i} for i in ("alice", "neighbor", "bob", "charlie")],
        peer_relationships={
            "bob": {"relationship_level": "friend", "trust": 0.1},
            "charlie": {"relationship_level": "friend", "trust": 0.8},
            "absent": {"relationship_level": "friend", "trust": 1.0},
        },
        **kwargs,
    )


def test_joint_target_uses_each_visible_peers_trust_and_respects_pending_reply():
    world = group()
    with observe() as counts:
        choice = decide(world)
    assert (choice.target_agent_id, choice.message) == ("charlie", TOMORROW)
    assert counts["candidate_peers"] == 3
    assert counts["invite_eligible"] == 2
    assert counts["low_trust"] == counts["choice_invite"] == 1
    world["pending_reply"] = {"from_agent_id": "neighbor"}
    assert decide(world).target_agent_id == "neighbor"


def test_cooldown_is_local_to_peer_and_reports_do_not_borrow_proof():
    world = group(
        recent_memories=[
            {
                "related_agent_id": "neighbor",
                "location_id": "cafe",
                "event_type": "speech",
                "tick_no": 24,
            }
        ]
    )
    assert decide(world).target_agent_id == "charlie"
    world["growth"] = []
    world["work_tips"] = {"bob": WORK_ACCOUNT}
    decision = decide(world)
    assert (decision.target_agent_id, decision.message) == ("bob", WORK_ACCOUNT)
    assert not decision.payload


def test_report_competes_with_invitation_and_ablation_is_scoped():
    world = group(work_tips={"neighbor": WORK_ACCOUNT})
    token = policy.set(replace(policy.get(), rank_reports=True))
    try:
        assert decide(world).message == TOMORROW
    finally:
        policy.reset(token)
    token = policy.set(replace(policy.get(), rank_reports=False))
    try:
        assert decide(world).message == WORK_ACCOUNT
    finally:
        policy.reset(token)
    token = policy.set(replace(policy.get(), multi_peer=False, rank_reports=True))
    try:
        assert decide(world).target_agent_id == "neighbor"
    finally:
        policy.reset(token)


def test_directed_activity_precedes_voluntary_conversation():
    world = group(scene_goal="activity", location_hint="plaza", message_hint="market")
    choice = decide(world)
    assert choice.action_type == "move" and choice.target_location_id == "plaza"
    waiting = group(scene_goal="activity", location_hint="cafe")
    waiting["location_occupants"] = []
    assert decide(waiting, peer=None).action_type == "rest"
    world["unavailable_location_ids"] = ["plaza"]
    assert decide(world).action_type == "rest"
