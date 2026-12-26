"""Derive relationship maintenance from personal contacts in simulation time."""

from app.sim.types import RuntimeWorldContext


def maintenance(world: RuntimeWorldContext, peer: str, relationship: dict) -> int:
    """Reward overdue contact, without assuming missing memories mean long absence."""
    now = world.get("current_tick", 0)
    contacts = [
        m for m in world.get("recent_memories", []) if m.get("event_type") in ("speech", "talk")
    ]
    contacts.append(world.get("last_outing") or {})
    latest = max(
        (
            m["tick_no"]
            for m in contacts
            if m.get("related_agent_id") == peer and 0 <= m.get("tick_no", -1) <= now
        ),
        default=None,
    )
    if latest is None:
        return 0
    mental = world.get("self_mental_state") or {}
    pressure = mental.get("dominant_need") if mental.get("need_pressure") else None
    if pressure in ("physiological", "safety"):
        return 0
    elapsed = (now - latest) * world.get("tick_minutes", 5)
    closeness = relationship.get("relationship_level")
    strength = {"family": 12, "close_friend": 12, "friend": 9, "acquaintance": 5}.get(closeness, 3)
    # Agreeableness adjusts relationship maintenance only, never consent or trust.
    strength += round(4 * (min(1, max(0, world.get("agreeableness", 0.5))) - 0.5))
    if pressure == "belonging" or mental.get("mood_label") == "lonely":
        strength += 4
    return round(min(16, strength) * min(1, max(0, elapsed - 720) / 3600))
