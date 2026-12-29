"""Choose a response to an existing outing without changing either person's plan."""

from app.cognition.claude.decision_utils import RuntimeDecision
from app.sim.social import CONFIRM, REUNION, outing, plaza_id
from app.sim.types import RuntimeWorldContext

CHANGE = "广场暂时去不了，改去咖啡馆聊聊好吗？"
LATER = "今天不方便，明早再见好吗？"
AGREE_CHANGE = "好，我们改在咖啡馆见。"
AGREE_LATER = "好，那就推到明早。"
KEEP = "这次不改了，等原来的地方恢复吧。"
CAFE_MEETING = "早安！还好咱们改在咖啡馆碰头了。"
ANSWERS = {CHANGE: AGREE_CHANGE, LATER: AGREE_LATER}


def alternative(social_ids, blocked):
    """A generic café proposal is unambiguous only with one available café."""
    venues = set(social_ids) - set(blocked) - {plaza_id(social_ids)}
    return next(iter(venues)) if len(venues) == 1 else None


def replan(world: RuntimeWorldContext, nearby_agent_id: str | None) -> RuntimeDecision | None:
    plan = outing(world.get("growth", []))
    if not plan or plan["state"] != "open":
        return None
    today = world.get("current_time", "")[:10]
    partner = plan["related_agent_id"]
    conversation = world.get("conversation_state") or {}
    last = conversation.get("last_message_summary")
    pause = RuntimeDecision(action_type="rest", payload={"intent_source": "social_pause"})
    if today < plan["due"] and nearby_agent_id == partner and last in (CONFIRM, AGREE_LATER):
        return pause
    if today != plan["due"] or world.get("hour", 0) >= 12:
        return None

    venue = plan["location_id"]
    social = world.get("social_location_ids", [])
    blocked = world.get("unavailable_location_ids", [])
    here = world.get("current_location_id")
    present = any(p["id"] == partner for p in world.get("location_occupants", []))
    if venue not in social or here in blocked:
        return None
    if venue not in blocked and here != venue:
        return RuntimeDecision(action_type="move", target_location_id=venue)
    # No commitment can be fulfilled or renegotiated through a bystander.
    members = conversation.get("participant_ids", [])
    if conversation and (
        len(members) != 2
        or partner not in members
        or (world.get("self_id") and world["self_id"] not in members)
    ):
        return pause
    if venue not in blocked:
        if not present:
            return pause
        message = CAFE_MEETING if plan.get("adjustment") == "relocated" else REUNION
    else:
        if not present or nearby_agent_id != partner or plan.get("adjustment"):
            return pause
        proposal = CHANGE if alternative(social, blocked) else LATER
        if last in ANSWERS:
            if conversation.get("active_speaker_id") != partner:
                return pause
            trust = (world.get("nearby_relationship") or {}).get("trust", 0.0)
            message = ANSWERS[last] if last == proposal and trust >= 0.4 else KEEP
        else:
            message = proposal
    return RuntimeDecision(
        action_type="talk",
        target_agent_id=partner,
        message=message,
        payload={"intent_source": "outing"},
    )
