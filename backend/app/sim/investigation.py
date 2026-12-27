"""Local evidence only. Inspect pre-movement facts before committing this tick."""

from uuid import uuid4
from sqlalchemy import select
from app.protocol.simulation import build_director_event_type
from app.scenario.runtime.fact_resolver import active_effect_location_ids
from app.sim.context import get_run_world_effects
from app.store.models import Agent, Event, Memory, Relationship, SimulationRun
from app.sim.play import map_points, close_enough

ACTIONS = {"investigate", "ask"}
FACTS = {
    "power_outage": ("power_outages", "现场停电", "灯光熄灭，设备没有供电。"),
    "shutdown": ("location_shutdowns", "地点封闭", "入口已经关闭，暂时无法通行。"),
}
FEEDBACK = {
    "away": "需要双方都在现场才能问话。",
    "none": "现场没有发现异常。",
    "quiet": "对方没有发现异常。",
    "withheld": "对方不愿透露更多情况。",
}


def present(person, location):
    return bool(
        person and location and person.current_location_id == location and not person.movement
    )


async def onsite(session, run_id, actor, peer=None):
    ids = [actor, peer] if peer else [actor]
    rows = await session.execute(
        select(Agent.id, Agent.current_location_id, Agent.movement, Agent.status).where(
            Agent.run_id == run_id, Agent.id.in_(ids)
        )
    )
    people = {a.id: a for a in rows}
    location = people[actor].current_location_id if actor in people else None
    if peer != actor and all(present(people.get(key), location) for key in ids):
        _, coords = await map_points(session, await session.get(SimulationRun, run_id))
        if close_enough(people[actor], coords, people.get(peer)):
            return location
    return None


async def evidence(session, run, location):
    effects = get_run_world_effects(run)
    for kind, (field, _, _) in FACTS.items():
        for effect in reversed(effects.get(field) or []):
            if location not in active_effect_location_ids(run.current_tick, [effect]):
                continue
            event_id = await session.scalar(
                select(Event.id)
                .where(
                    Event.run_id == run.id,
                    Event.event_type == build_director_event_type(kind),
                    Event.location_id == location,
                    Event.tick_no == effect["start_tick"],
                )
                .order_by(Event.id)
                .limit(1)
            )
            if event_id:
                return kind, event_id
    return None, None


def describe(code, heard):
    if code in FACTS:
        _, title, detail = FACTS[code]
        return ("居民转述，" if heard else "调查完成，发现") + title + "。" + detail
    return FEEDBACK.get(code, "")


async def record_inquiries(session, run, controls, new_tick):
    for actor, action in controls.items():
        if not action or action["action_type"] not in ACTIONS:
            continue
        peer = action.get("target_agent_id")
        location = await onsite(session, run.id, actor, peer)
        code, source = await evidence(session, run, location) if location else ("away", None)
        if not code:
            code = "quiet" if peer else "none"
        if peer and source:
            trust = await session.scalar(
                select(Relationship.trust).where(
                    Relationship.run_id == run.id,
                    Relationship.agent_id == peer,
                    Relationship.other_agent_id == actor,
                )
            )
            if trust is not None and trust < 0.3:
                code, source = "withheld", None
        session.add(
            Memory(
                id=str(uuid4()),
                run_id=run.id,
                agent_id=actor,
                tick_no=new_tick,
                memory_type="play_inquiry",
                location_id=location,
                related_agent_id=peer if location else None,
                source_event_id=source,
                content=describe(code, bool(peer)),
                metadata_json={"finding": code},
            )
        )


async def findings(session, lease):
    if not lease.agent_id:
        return [], ""
    rows = await session.scalars(
        select(Memory)
        .where(
            Memory.run_id == lease.run_id,
            Memory.agent_id == lease.agent_id,
            Memory.memory_type == "play_inquiry",
        )
        .order_by(Memory.tick_no.desc(), Memory.id)
        .limit(32)
    )
    clues = {}
    feedback = ""
    for index, row in enumerate(rows):
        code = row.metadata_json.get("finding")
        heard = bool(row.related_agent_id)
        if index == 0:
            feedback = describe(code, heard)
        if code in FACTS and row.source_event_id:
            _, title, detail = FACTS[code]
            key = (row.source_event_id, row.related_agent_id)
            clues[key] = dict(
                id=row.id,
                title=("居民转述 · " if heard else "") + title,
                detail=detail,
                location_id=row.location_id,
            )
    return list(clues.values()), feedback
