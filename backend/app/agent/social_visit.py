"""Seek company at a remembered public venue without locating absent residents."""

from app.cognition.claude.decision_utils import RuntimeDecision
from app.sim.types import RuntimeWorldContext


def visit(world: RuntimeWorldContext, nearby_agent_id: str | None) -> RuntimeDecision | None:
    here = world.get("current_location_id")
    owner = world.get("self_id")
    hour = world.get("hour", 0)
    goal = world.get("current_goal")
    destinations = world.get("public_destinations", {})
    free = goal in ("talk", "wander") and 7 <= hour < 21 and bool(destinations)
    mental = world.get("self_mental_state") or {}
    need = mental.get("dominant_need") if mental.get("need_pressure") else None
    if (
        not here
        or not owner
        or not (free or (17 <= hour < 21 and goal in ("talk", "rest")))
        or need == "physiological"
        or nearby_agent_id
        or any(p.get("id") != owner for p in world.get("location_occupants", []))
        or world.get("conversation_state")
        or world.get("pending_reply")
        or world.get("director_directives")
    ):
        return None

    follow_up = set()
    for row in world.get("growth", []):
        if row.get("state") != "open":
            continue
        if row.get("kind") in ("outing", "commitment"):
            return None
        if row.get("kind") == "issue":
            follow_up.add(row.get("related_agent_id"))

    allowed = (world.get("world_rules_summary") or {}).get("available_actions", ("move", "rest"))
    venues = set(world.get("social_location_ids", [])) - set(
        world.get("unavailable_location_ids", [])
    )
    tick = world.get("current_tick", 0)
    step = world.get("tick_minutes", 5)
    last_move = None
    met = {}
    for memory in world.get("recent_memories", []):
        when = memory.get("tick_no")
        if not isinstance(when, int) or not 0 <= when <= tick:
            continue
        age = (tick - when) * step
        event = memory.get("event_type")
        if event == "move":
            last_move = age if last_move is None else min(last_move, age)
        elif event in ("talk", "speech"):
            peer = memory.get("related_agent_id")
            if peer and peer != owner and (peer not in met or age < met[peer][0]):
                met[peer] = age, memory.get("location_id")

    # A memory of meeting someone is a lead, never evidence of their current whereabouts.
    choices = [
        (peer not in follow_up, age, place)
        for peer, (age, place) in met.items()
        if 60 <= age <= 72 * 60
        and place in venues
        and (goal == "talk" or need == "belonging" or peer in follow_up)
    ]
    if choices and 17 <= hour < 21 and goal != "wander":
        target = min(choices)[2]
    elif free and here == world.get("home_location_id"):
        # A resident living alone can meet someone before having any social memories.
        preferred = "plaza" if goal == "wander" else "cafe"
        available = [p for p in destinations if p in venues and p != here]
        if not available:
            return None
        target = min(available, key=lambda p: (destinations[p] != preferred, p))
    elif free and here in venues:
        target = here
    else:
        return None
    if here == target:
        if last_move is not None and last_move < 20 and "rest" in allowed:
            return RuntimeDecision(action_type="rest", payload={"intent_source": "social_pause"})
        return None
    # Never bounce between venues or repeatedly leave home on the same evening.
    if "move" not in allowed or (last_move is not None and last_move < 4 * 60):
        return None
    return RuntimeDecision(
        action_type="move",
        target_location_id=target,
        payload={"intent_source": "self_walk"} if goal == "wander" else {},
    )
