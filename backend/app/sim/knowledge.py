"""Private evidence for one controlled public topic. Never trust speech payload provenance."""

from sqlalchemy import select

from app.sim.social import VERIFY, WORK_ACCOUNT, WORK_RELAY
from app.store.models import Event, Memory

MAX_HOPS = 3


def event_path(memory):
    data = memory.metadata_json or {}
    if data.get("work_account") == "direct":
        return [memory.source_event_id]
    if data.get("work_account") == "heard":
        return [data.get("origin_event_id"), *data.get("event_path", []), memory.source_event_id]
    return []


def validate_account(memory, events):
    """Follow the origin and each public addressee, without exposing the route to the model."""
    path = event_path(memory)
    if not path or len(path) > MAX_HOPS or not memory.location_id:
        return None
    work = events.get(path[0])
    if (
        not work
        or work.event_type != "work"
        or not work.actor_agent_id
        or work.visibility != "public"
        or work.location_id != memory.location_id
    ):
        return None
    speakers = [work.actor_agent_id]
    previous = work
    for index, key in enumerate(path[1:]):
        event = events.get(key)
        if (
            not event
            or event.run_id != work.run_id
            or event.visibility != "public"
            or event.event_type not in ("speech", "talk")
            or event.tick_no <= previous.tick_no
            or event.location_id != work.location_id
            or event.actor_agent_id != speakers[-1]
            or not event.target_agent_id
            or event.target_agent_id in speakers
            or (event.payload or {}).get("message") != (WORK_ACCOUNT if index == 0 else WORK_RELAY)
        ):
            return None
        speakers.append(event.target_agent_id)
        previous = event
    if speakers[-1] != memory.agent_id:
        return None
    return dict(
        path=path,
        run_id=work.run_id,
        speakers=speakers,
        location_id=work.location_id,
        confidence=memory.belief_confidence if len(path) > 1 else 1.0,
        tick=previous.tick_no,
    )


async def accounts(session, run_id, memories):
    ids = {key for m in memories for key in event_path(m) if key}
    if not ids:
        return {}
    events = {
        e.id: e
        for e in await session.scalars(
            select(Event).where(Event.run_id == run_id, Event.id.in_(ids))
        )
    }
    shared = {}
    for sent in memories:
        if (sent.metadata_json or {}).get("work_sent"):
            # A new shift does not make the same tip at the same venue new to this listener.
            shared.setdefault((sent.agent_id, sent.location_id), []).append(sent.related_agent_id)
    result = {}
    for m in memories:
        if proof := validate_account(m, events):
            proof["shared_with"] = shared.get((m.agent_id, m.location_id), [])
            result.setdefault(m.agent_id, []).append(proof)
    return result


def choose_account(proofs, location_id, peer):
    candidates = [
        p
        for p in proofs
        if p["location_id"] == location_id
        and peer not in p["speakers"]
        and peer not in p["shared_with"]
    ]
    return max(
        candidates, key=lambda p: (len(p["path"]) == 1, p["confidence"], p["tick"]), default=None
    )


def public_tip(proof):
    if not proof:
        return None
    if len(proof["path"]) == 1:
        return WORK_ACCOUNT
    return WORK_RELAY if proof["confidence"] >= 0.5 else VERIFY


async def speech_proof(session, run_id, event):
    message = (event.payload or {}).get("message")
    if (
        event.run_id != run_id
        or event.event_type not in ("speech", "talk")
        or event.visibility != "public"
        or message not in (WORK_ACCOUNT, WORK_RELAY)
        or not event.location_id
        or not event.target_agent_id
    ):
        return None
    from app.sim.agent_snapshot_builder import ALL_MEMORY_LIMIT, recent_memory_order

    rows = list(
        await session.scalars(
            select(Memory)
            .where(
                Memory.run_id == run_id,
                Memory.agent_id == event.actor_agent_id,
                Memory.tick_no < event.tick_no,
            )
            .order_by(*recent_memory_order())
            .limit(ALL_MEMORY_LIMIT)
        )
    )
    by_owner = await accounts(session, run_id, rows)
    proof = choose_account(
        by_owner.get(event.actor_agent_id, []), event.location_id, event.target_agent_id
    )
    if not proof or public_tip(proof) != message or proof["tick"] >= event.tick_no:
        return None
    # A second route to one source is not independent corroboration.
    proof["already_known"] = (
        await session.scalar(
            select(Memory.id)
            .where(
                Memory.run_id == run_id,
                Memory.agent_id == event.target_agent_id,
                Memory.metadata_json["origin_event_id"].as_string() == proof["path"][0],
                Memory.metadata_json["work_account"].as_string() == "heard",
            )
            .limit(1)
        )
        is not None
    )
    return proof
