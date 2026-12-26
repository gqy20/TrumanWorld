"""Only resolved, two-party speech can validate a social strategy."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from app.infra.settings import get_settings
from app.sim.growth import latest_growth
from app.sim.social import (
    ACCEPT,
    CONFIRM,
    DECLINE,
    INVITE,
    INVITE_TOPIC,
    REUNION,
    TEACH,
    TOMORROW,
    invite_skill,
    outing,
    plaza_id,
)
from app.store.models import AgentGrowth, Event


def _record_outing(session, e, history, plaza):
    if not e.world_time or not plaza:
        return
    today = e.world_time.date()
    meeting = e.payload["message"] == REUNION
    pair = [e.actor_agent_id, e.target_agent_id]
    plans = [outing(history.get(owner, [])) for owner in pair]
    for old, other in zip(plans, reversed(pair), strict=True):
        if old and old["tick_no"] >= e.tick_no:
            return
        if meeting:
            if (
                not old
                or old["state"] != "open"
                or old["due"] != today.isoformat()
                or old["related_agent_id"] != other
                or e.location_id != old["location_id"]
                or e.location_id != plaza
                or e.world_time.hour >= 12
            ):
                return
        elif old and old["state"] == "open" and old["due"] >= today.isoformat():
            return
    if meeting and plans[0]["source_event_id"] != plans[1]["source_event_id"]:
        return
    for owner, other, old in zip(pair, reversed(pair), plans, strict=True):
        session.add(
            AgentGrowth(
                id=str(uuid4()),
                run_id=e.run_id,
                agent_id=owner,
                kind="outing",
                topic="morning_walk",
                source_event_id=e.id,
                tick_no=e.tick_no,
                previous_id=old["id"] if old else None,
                details=dict(
                    state="fulfilled" if meeting else "open",
                    content=REUNION if meeting else CONFIRM,
                    related_agent_id=other,
                    location_id=plaza,
                    due=(today if meeting else today + timedelta(days=1)).isoformat(),
                ),
            )
        )


async def record_social_growth(session, run_id, events, locations):
    if not get_settings().agent_learning_enabled:
        return
    for e in events:
        if e.run_id != run_id or e.event_type != "speech" or e.visibility != "public":
            continue
        msg = e.payload.get("message")
        actor, peer = e.actor_agent_id, e.target_agent_id
        cid = e.payload.get("conversation_id")
        if (
            msg not in (ACCEPT, DECLINE, TEACH, CONFIRM, REUNION)
            or not actor
            or not peer
            or actor == peer
            or not cid
            or set(e.payload.get("participant_ids", [])) != {actor, peer}
        ):
            continue
        history = await latest_growth(session, run_id, [actor, peer])
        if msg == REUNION:
            # Spatial encounters can connect different places. Check occupancy, not the tag.
            plaza = plaza_id(locations)
            if plaza and {actor, peer} <= locations[plaza].occupants:
                _record_outing(session, e, history, plaza)
            continue
        old = invite_skill(history.get(peer, []))
        if old and old["tick_no"] >= e.tick_no:
            continue
        attempts = (old or {}).get("attempts", 0)
        wins = (old or {}).get("accepted", 0)
        if msg == TEACH:
            teacher = invite_skill(history.get(actor, []))
            if (
                old
                or not teacher
                or teacher["state"] != "enabled"
                or teacher["tick_no"] >= e.tick_no
            ):
                continue
            state = "trial"
        else:
            previous = await session.scalar(
                select(Event)
                .where(
                    Event.run_id == run_id,
                    Event.event_type == "speech",
                    Event.tick_no < e.tick_no,
                    Event.payload["conversation_id"].as_string() == cid,
                )
                .order_by(Event.tick_no.desc())
                .limit(1)
            )
            if (
                not previous
                or previous.visibility != "public"
                or previous.actor_agent_id != peer
                or previous.target_agent_id != actor
                or set(previous.payload.get("participant_ids", [])) != {actor, peer}
                or previous.payload.get("message") != (TOMORROW if msg == CONFIRM else INVITE)
            ):
                continue
            if msg == CONFIRM:
                if (
                    previous.world_time
                    and e.world_time
                    and previous.world_time.date() == e.world_time.date()
                ):
                    _record_outing(session, e, history, plaza_id(locations))
                continue
            attempts += 1
            wins += int(msg == ACCEPT)
            if msg == DECLINE:
                state = "disabled"
            elif old and old["state"] in ("trial", "enabled"):
                state = "enabled"
            elif old and old["state"] == "candidate":
                state = "trial"
            else:
                state = "candidate"
        session.add(
            AgentGrowth(
                id=str(uuid4()),
                run_id=run_id,
                agent_id=peer,
                kind="skill",
                topic=INVITE_TOPIC,
                source_event_id=e.id,
                tick_no=e.tick_no,
                previous_id=old["id"] if old else None,
                details=dict(
                    state=state,
                    content=TEACH,
                    attempts=attempts,
                    accepted=wins,
                    related_agent_id=actor,
                ),
            )
        )
