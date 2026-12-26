"""Bounded public claims. Evidence stays in the owner's memory."""

from app.sim.types import RuntimeWorldContext

INVITE = "挺好的。要不要去广场散散步？"
DECLINE = "这次我就不去了，改天再约吧。"
ACCEPT = "好啊，咱们在喷泉旁边碰头吧。"
TEACH = "约熟人散步时，可以直接说去哪儿，也给对方留个拒绝的余地。"
TOMORROW = "明天早上一起去广场散步，好吗？"
CONFIRM = "好，明早在广场见。"
REUNION = "早安！昨天约好一起散步，咱们出发吧。"


def outing(rows):
    return next((r for r in rows if r["kind"] == "outing"), None)


def plaza_id(locations):
    return next((p for p in sorted(locations) if p == "plaza" or p.endswith("-plaza")), None)


INVITE_TOPIC = "invite_to_plaza"


def invite_skill(rows):
    return next((r for r in rows if r["kind"] == "skill" and r["topic"] == INVITE_TOPIC), None)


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
