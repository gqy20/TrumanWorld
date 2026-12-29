"""Only resolved, two-party speech can validate a social strategy."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from app.agent.replanning import AGREE_CHANGE, AGREE_LATER, ANSWERS, CAFE_MEETING, KEEP, alternative
from app.infra.settings import get_settings
from app.sim.growth import latest_growth
from app.sim.shared_topics import consume_topic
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


def _record_outing(session, e, history, locations, blocked, previous=None):
    plaza = plaza_id(locations)
    if not e.world_time or not plaza:
        return
    today = e.world_time.date()
    msg = e.payload["message"]
    pair = [e.actor_agent_id, e.target_agent_id]
    plans = [outing(history.get(owner, [])) for owner in pair]
    if any(old and old["tick_no"] >= e.tick_no for old in plans):
        return

    details = dict(
        state="open", content=msg, location_id=plaza, due=(today + timedelta(days=1)).isoformat()
    )
    if msg == CONFIRM:
        if (
            previous.location_id != e.location_id
            or plaza in blocked
            or any(
                old and old["state"] == "open" and old["due"] >= today.isoformat() for old in plans
            )
        ):
            return
        # The confirmed public invitation is the only root, never a private growth ID.
        details["outing_id"] = previous.id
        previous.payload = {**previous.payload, "outing_id": previous.id}
    else:
        if (
            e.world_time.hour >= 12
            or e.location_id not in locations
            or e.location_id in blocked
            or not set(pair) <= locations[e.location_id].occupants
        ):
            return
        for old, other in zip(plans, reversed(pair), strict=True):
            if (
                not old
                or old["state"] != "open"
                or old["due"] != today.isoformat()
                or old["related_agent_id"] != other
            ):
                return
        plan, partner_plan = plans
        if (
            plan["source_event_id"] != partner_plan["source_event_id"]
            or plan["location_id"] != partner_plan["location_id"]
        ):
            return
        root = plan.get("outing_id")
        if root and root == partner_plan.get("outing_id"):
            details["outing_id"] = root
        venue = plan["location_id"]
        details.update(location_id=venue, due=plan["due"])
        if msg in ANSWERS:
            if venue in blocked and not plan.get("adjustment") and details.get("outing_id"):
                e.payload = {**e.payload, "outing_id": details["outing_id"]}
            return
        if msg in (REUNION, CAFE_MEETING):
            expected = CAFE_MEETING if plan.get("adjustment") == "relocated" else REUNION
            if venue != e.location_id or msg != expected:
                return
            details.update(state="fulfilled")
        else:
            if (
                venue not in blocked
                or plan.get("adjustment")
                or previous.tick_no <= plan["tick_no"]
                or previous.location_id != e.location_id
            ):
                return
            social = [
                key for key, loc in locations.items() if loc.location_type in ("cafe", "plaza")
            ]
            cafe = alternative(social, blocked)
            if msg == AGREE_CHANGE and cafe:
                details.update(location_id=cafe, adjustment="relocated")
            elif msg == AGREE_LATER and not cafe:
                details.update(due=(today + timedelta(days=1)).isoformat(), adjustment="postponed")
            elif msg == KEEP:
                details.update(adjustment="declined")
            else:
                return
            details.update(obstacle="location_unavailable", proposal_event_id=previous.id)
    if details.get("outing_id"):
        e.payload = {**e.payload, "outing_id": details["outing_id"]}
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
                details=dict(related_agent_id=other, **details),
            )
        )


async def record_social_growth(session, run_id, events, locations, *, blocked=frozenset()):
    if not get_settings().agent_learning_enabled:
        return
    for e in events:
        if e.run_id != run_id or e.event_type != "speech" or e.visibility != "public":
            continue
        await consume_topic(session, e)
        msg = e.payload.get("message")
        actor, peer = e.actor_agent_id, e.target_agent_id
        cid = e.payload.get("conversation_id")
        if (
            msg
            not in (
                *ANSWERS,
                ACCEPT,
                DECLINE,
                TEACH,
                CONFIRM,
                REUNION,
                CAFE_MEETING,
                AGREE_CHANGE,
                AGREE_LATER,
                KEEP,
            )
            or not actor
            or not peer
            or actor == peer
            or not cid
            or set(e.payload.get("participant_ids", [])) != {actor, peer}
        ):
            continue
        history = await latest_growth(session, run_id, [actor, peer])
        if msg in (*ANSWERS, REUNION, CAFE_MEETING):
            _record_outing(session, e, history, locations, blocked)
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
            ):
                continue
            proposal = previous.payload.get("message")
            if msg in (CONFIRM, AGREE_CHANGE, AGREE_LATER, KEEP):
                expected = (
                    proposal == TOMORROW
                    if msg == CONFIRM
                    else isinstance(proposal, str)
                    and proposal in ANSWERS
                    and msg in (KEEP, ANSWERS[proposal])
                )
                if (
                    expected
                    and previous.world_time
                    and e.world_time
                    and previous.world_time.date() == e.world_time.date()
                ):
                    _record_outing(session, e, history, locations, blocked, previous)
                continue
            if proposal != INVITE:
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
