"""Only resolved, two-party speech can validate a social strategy."""

from uuid import uuid4

from sqlalchemy import select

from app.infra.settings import get_settings
from app.sim.growth import latest_growth
from app.sim.social import ACCEPT, DECLINE, INVITE, INVITE_TOPIC, TEACH, invite_skill
from app.store.models import AgentGrowth, Event


async def record_social_growth(session, run_id, events):
    if not get_settings().agent_learning_enabled:
        return
    for e in events:
        if e.run_id != run_id or e.event_type != "speech" or e.visibility != "public":
            continue
        msg = e.payload.get("message")
        actor, peer = e.actor_agent_id, e.target_agent_id
        cid = e.payload.get("conversation_id")
        if (
            msg not in (ACCEPT, DECLINE, TEACH)
            or not actor
            or not peer
            or actor == peer
            or not cid
            or set(e.payload.get("participant_ids", [])) != {actor, peer}
        ):
            continue
        history = await latest_growth(session, run_id, [actor, peer])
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
                or previous.payload.get("message") != INVITE
            ):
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
