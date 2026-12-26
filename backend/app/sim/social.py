"""Bounded public claims. Evidence stays in the owner's memory."""

from app.sim.types import RuntimeWorldContext

WORK_ACCOUNT = "我在这里工作过，有需要可以问我。"
WORK_RELAY = "听这里工作过的人说，有需要可以请他们帮忙。"
VERIFY = "我还不确定，想先找当事人核实一下。"


def work_message(world: RuntimeWorldContext, peer: str) -> str | None:
    location = world.get("current_location_id")
    if not location:
        return None
    for m in world.get("recent_memories", []):
        if m.get("location_id") != location or not m.get("source_event_id"):
            continue
        if m.get("work_account") == "direct":
            return WORK_ACCOUNT
        if m.get("work_account") == "heard" and m.get("related_agent_id") != peer:
            return WORK_RELAY if m["belief_confidence"] >= 0.5 else VERIFY
    return None
