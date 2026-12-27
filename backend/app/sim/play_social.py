"""Private, bounded player journals. Never project these into public simulation events."""

from copy import deepcopy
from uuid import uuid4

from sqlalchemy import select

from app.sim.context import get_run_world_time
from app.sim.play import close_enough, map_points
from app.store.models import Agent, Relationship, Location
from app.store.repositories import RelationshipRepository

DISCLOSURE_TRUST = 0.3
ITEMS = {"take", "gift", "brew", "sit", "use"}


def journal(run):
    return deepcopy((run.metadata_json or {}).get("play", {}))


def save(run, state):
    run.metadata_json = {**(run.metadata_json or {}), "play": state}


def line(state, tick, actor, peer, text, reply):
    rows = state.setdefault("history", {}).setdefault(actor, [])
    rows.append(
        dict(id=str(uuid4()), tick=tick, agent_id=peer.id, name=peer.name, text=text, reply=reply)
    )
    del rows[:-60]


async def panel(session, run, actor, nearby):
    if not actor:
        return dict(history=[], relations=[], inventory=[])
    data = (run.metadata_json or {}).get("play", {})
    history = data.get("history", {}).get(actor, [])
    ids = set(nearby) | {h["agent_id"] for h in history}
    relations = {
        r.other_agent_id: r
        for r in await session.scalars(
            select(Relationship).where(
                Relationship.run_id == run.id,
                Relationship.agent_id == actor,
                Relationship.other_agent_id.in_(ids),
            )
        )
    }
    rows = []
    for key in sorted(ids):
        rel = relations.get(key)
        summary = "初识"
        if rel:
            summary = (
                "亲近" if rel.affinity >= 0.6 else "熟悉" if rel.familiarity >= 0.2 else "认识"
            )
            if rel.affinity < 0 or rel.trust < 0:
                summary = "疏远"
        note = data.get("notes", {}).get(actor, {}).get(key)
        rows.append(dict(id=key, summary=summary + (" · " + note if note else "")))
    return dict(history=history, relations=rows, inventory=data.get("bags", {}).get(actor, []))


def note(state, a, b, value):
    for one, other in ((a, b), (b, a)):
        state.setdefault("notes", {}).setdefault(one, {})[other] = value


async def contact(session, run, a, b, delta):
    repo = RelationshipRepository(session)
    for one, other in ((a, b), (b, a)):
        # A first positive exchange must not revoke a stranger's permission to testify.
        new_pair = delta > 0 and await repo.get_pair(run.id, one, other) is None
        await repo.upsert_interaction(
            run.id,
            one,
            other,
            familiarity_delta=0.03,
            trust_delta=delta + (DISCLOSURE_TRUST if new_pair else 0),
            affinity_delta=delta,
        )


async def item(session, run, state, actor, peer, loc, kind, tick):
    from app.sim.investigation import evidence, satisfy

    person = await session.get(Agent, actor)
    place = await session.get(Location, loc)
    if person.activity:
        return "手头的事还没做完。"
    bag = state.setdefault("bags", {}).setdefault(actor, [])
    if kind == "gift":
        if not bag:
            return "背包里没有可以赠送的物品。"
        target = state["bags"].setdefault(peer, [])
        if len(target) >= 8:
            return "对方的背包已满。"
        obj = bag.pop(0)
        target.append(obj)
        await contact(session, run, actor, peer, 0.06)
        note(state, actor, peer, "赠礼 · " + obj)
        line(state, tick, peer, person, "", f"送你一份{obj}。")
        return f"已送出{obj}。"
    if kind == "use":
        if not bag:
            return "背包为空。"
        if bag[0] == "咖啡豆":
            return "请先在咖啡馆冲泡咖啡豆。"
        obj = bag.pop(0)
        satisfy(person, "physiological", 0.12)
        return f"已享用{obj}。"
    if (await evidence(session, run, loc))[0]:
        return "现场设施暂停使用。"
    if kind == "take":
        obj = {"cafe": "咖啡豆", "plaza": "苹果", "mall": "苹果"}.get(place.location_type)
        if not obj:
            return "这里没有可拿取的物品。"
        day = get_run_world_time(run).date().isoformat()
        supply = state.setdefault("supply", {})
        if len(bag) >= 8 or supply.get(loc) == day:
            return "背包已满或今日的免费样品已领完。"
        supply[loc] = day
        bag.append(obj)
        return f"已拿取{obj}。"
    if kind == "brew":
        if place.location_type != "cafe" or "咖啡豆" not in bag:
            return "需要在咖啡馆使用咖啡豆。"
        bag[bag.index("咖啡豆")] = "手冲咖啡"
        return "已冲好一杯手冲咖啡。"
    if place.location_type not in {"plaza", "cafe", "mall", "office", "home", "park"}:
        return "这里没有座位。"
    person.status = {**person.status, "energy": min(100, person.status.get("energy", 90) + 5)}
    return "坐下休息了一会儿。"


async def neighbors(session, run, actor):
    who = await session.get(Agent, actor)
    _, coords = await map_points(session, run)
    rows = await session.scalars(
        select(Agent)
        .where(
            Agent.run_id == run.id,
            Agent.id != actor,
            Agent.current_location_id == who.current_location_id,
        )
        .order_by(Agent.id)
    )
    return [p for p in rows if not p.activity and close_enough(who, coords, p)]


async def greet(session, run, state, actor, controls, tick):
    history = state.get("history", {}).get(actor, [])
    if history and (tick - history[-1]["tick"]) * run.tick_minutes < 120:
        return
    for peer in await neighbors(session, run, actor):
        if peer.id in controls or state.get("notes", {}).get(actor, {}).get(peer.id) == "保持距离":
            continue
        if any(row["agent_id"] == peer.id and not row["text"] for row in history[-8:]):
            continue
        line(state, tick, actor, peer, "", "今天过得怎么样？要不要一起喝杯咖啡？")
        await contact(session, run, actor, peer.id, 0.01)
        break
