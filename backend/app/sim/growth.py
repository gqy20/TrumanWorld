"""Turn evidence from a personal day review into private, revisable records."""

from datetime import date
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select

from app.store.models import AgentGrowth

STATES = {
    "belief": {"uncertain", "believed", "disputed", "withdrawn"},
    "commitment": {"open", "fulfilled", "cancelled"},
    "issue": {"open", "resolved"},
    "experience": {"candidate", "discarded"},
}
CLOSED = {"withdrawn", "fulfilled", "cancelled", "resolved", "discarded", "disabled"}


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    kind: Literal["belief", "commitment", "issue", "experience"]
    topic: str = Field(min_length=1, max_length=64)
    content: str = Field(min_length=1, max_length=180)
    source_event_id: str = Field(min_length=1, max_length=64)
    state: str = Field(max_length=16)
    due: str | None = Field(default=None, max_length=10)
    confidence: float = Field(default=0.5, ge=0, le=1)


async def latest_growth(session, run_id, agent_ids):
    if not agent_ids:
        return {}
    g = AgentGrowth
    ranked = (
        select(
            g.id,
            func.row_number()
            .over(partition_by=(g.agent_id, g.kind, g.topic), order_by=g.tick_no.desc())
            .label("rn"),
        )
        .where(g.run_id == run_id, g.agent_id.in_(agent_ids))
        .subquery()
    )
    rows = await session.scalars(
        select(g)
        .join(ranked, ranked.c.id == g.id)
        .where(ranked.c.rn == 1)
        .order_by(g.tick_no.desc(), g.topic, g.kind)
    )
    result = {}
    for row in rows:
        result.setdefault(row.agent_id, []).append(
            dict(
                id=row.id,
                kind=row.kind,
                topic=row.topic,
                tick_no=row.tick_no,
                source_event_id=row.source_event_id,
                **row.details,
            )
        )
    return result


def focus(rows):
    # Stable order retains newest revisions for equal priority.
    active = [r for r in rows if r["state"] not in CLOSED and r.get("kind") != "shared_topic"]
    return sorted(active, key=lambda r: (r["state"] != "open", r.get("due") or "9999-12-31"))[:8]


def revisions(run_id, agent_id, tick, events, prior, proposals):
    if not isinstance(proposals, list):
        return []
    allowed = {e["event_id"]: e for e in events}
    known = {(r["kind"], r["topic"]): r for r in prior}
    added = []
    seen = set()
    for raw in proposals[:4]:
        try:
            p = Revision.model_validate(raw)
            if p.due is not None:
                if (
                    p.kind not in {"commitment", "issue"}
                    or date.fromisoformat(p.due).isoformat() != p.due
                ):
                    continue
        except (ValidationError, ValueError):
            continue
        event = allowed.get(p.source_event_id)
        key = p.kind, p.topic
        if not event or p.state not in STATES[p.kind] or key in seen:
            continue
        old = known.get(key)
        if old and event["tick_no"] <= old["tick_no"]:
            continue
        if not old and p.state in CLOSED:
            continue
        if p.kind == "commitment" and (not old or old["state"] in CLOSED):
            if (
                event["actor_agent_id"] != agent_id
                or event["event_type"] not in {"talk", "speech"}
                or not event.get("message", "").strip()
            ):
                continue
        other = (
            event["target_agent_id"]
            if event["actor_agent_id"] == agent_id
            else event["actor_agent_id"]
        )
        if (
            p.kind == "commitment"
            and old
            and old.get("related_agent_id")
            and old["related_agent_id"] != other
        ):
            continue
        details = dict(
            content=p.content,
            state=p.state,
            related_agent_id=other or (old or {}).get("related_agent_id"),
        )
        if p.kind == "belief":
            details["confidence"] = p.confidence
        if p.kind in {"issue", "commitment"}:
            details["due"] = p.due or (old or {}).get("due")
        added.append(
            AgentGrowth(
                id=str(uuid4()),
                run_id=run_id,
                agent_id=agent_id,
                tick_no=tick,
                kind=p.kind,
                topic=p.topic,
                source_event_id=p.source_event_id,
                previous_id=old["id"] if old else None,
                details=details,
            )
        )
        seen.add(key)
    return added
