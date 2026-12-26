"""Soft cost of proposing the same voluntary outing again."""

from app.sim.social import plaza_id
from app.sim.types import RuntimeWorldContext


def repetition(world: RuntimeWorldContext, peer: str, *, hours: int, follow_up: bool) -> int:
    """A follow-up or new topic with this person can justify another meeting."""
    last = world.get("last_outing") or {}
    now = world.get("current_tick", 0)
    tick = last.get("tick_no", -1)
    if last.get("related_agent_id") != peer or not 0 <= tick <= now or hours <= 0:
        return 0
    elapsed = (now - tick) * world.get("tick_minutes", 5)
    if elapsed >= hours * 60:
        return 0

    # The current invitation always proposes the plaza, even after an earlier relocation.
    destination = plaza_id(world.get("social_location_ids", []))
    changed = destination and last.get("location_id") and destination != last["location_id"]
    new_topic = follow_up or any(
        m.get("related_agent_id") == peer
        and m.get("work_account")
        and m.get("source_event_id")
        and tick < m.get("tick_no", -1) <= now
        for m in world.get("recent_memories", [])
    )
    peak = 12 if changed or new_topic else 48
    return round(peak * (1 - (elapsed / (hours * 60)) ** 2))
