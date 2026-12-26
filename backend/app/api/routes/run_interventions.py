"""Public evidence and early release of temporary location rules."""

from collections.abc import Iterator
from typing import Any, Literal
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import require_demo_admin_access
from app.api.errors import api_error
from app.api.routes.runs import get_required_run
from app.api.schemas.simulation import StatusResponse
from app.infra.db import get_db_session
from app.infra.read_cache import invalidate_world_reads
from app.sim.errors import TickInProgressError
from app.sim.tick_lock import acquire_run_tick_lock
from app.store.models import Event, SimulationRun

router = APIRouter()
PATH = "/{run_id}/director/interventions"
EventKind = Literal["shutdown", "power_outage"]
ReactionKind = Literal["location_closed", "power_outage_restriction", "departed"]
EFFECTS: dict[str, EventKind] = {"location_shutdowns": "shutdown", "power_outages": "power_outage"}


class Reaction(BaseModel):
    actor_id: str
    kind: ReactionKind
    tick: int


class Intervention(BaseModel):
    id: str
    location_id: str
    event_type: EventKind
    start_tick: int
    end_tick: int
    status: Literal["active", "expired", "cancelled"]
    reactions: list[Reaction] = Field(default_factory=list)


class InterventionHistory(BaseModel):
    run_id: str
    items: list[Intervention]


def _effects(run: SimulationRun) -> Iterator[tuple[str, EventKind, str, int, dict[str, Any]]]:
    # The two arrays are append-only, including in saves created before this API.
    effects = (run.metadata_json or {}).get("world_effects") or {}
    for key, kind in EFFECTS.items():
        for index, item in enumerate(effects.get(key, ())):
            identity = uuid5(
                UUID(run.id), f"{key}:{index}:{item['location_id']}:{item['start_tick']}"
            )
            yield identity.hex, kind, key, index, item


@router.get(PATH)
async def history(
    run_id: UUID, session: AsyncSession = Depends(get_db_session)
) -> InterventionHistory:
    run = await get_required_run(session, run_id)
    latest = sorted(_effects(run), key=lambda row: (row[4]["start_tick"], row[3]), reverse=True)[
        :32
    ]
    items = [
        Intervention(
            id=identity,
            location_id=item["location_id"],
            event_type=kind,
            start_tick=item["start_tick"],
            end_tick=item["end_tick"],
            status="cancelled"
            if "cancelled_tick" in item
            else "active"
            if run.current_tick < item["end_tick"]
            else "expired",
        )
        for identity, kind, _, _, item in latest
    ]
    if items:
        rows = await session.scalars(
            select(Event)
            .where(
                Event.run_id == run.id,
                Event.tick_no > items[-1].start_tick,
                Event.tick_no <= min(run.current_tick, max(row.end_tick for row in items)),
                Event.actor_agent_id.is_not(None),
                Event.visibility != "private",
                Event.event_type.in_(("move", "move_rejected", "work_rejected")),
            )
            .order_by(Event.tick_no.desc(), Event.id)
            .limit(1024)
        )
        for event in rows:
            if not event.actor_agent_id:
                continue
            payload = event.payload or {}
            reason: ReactionKind
            restricted_by: EventKind | None = None
            if event.event_type == "move":
                location = payload.get("from_location_id")
                reason = "departed"
            elif event.event_type == "move_rejected":
                location = payload.get("to_location_id")
                if payload.get("reason") != "location_closed":
                    continue
                reason = "location_closed"
                restricted_by = "shutdown"
            else:
                location = event.location_id
                if payload.get("reason") != "power_outage_restriction":
                    continue
                reason = "power_outage_restriction"
                restricted_by = "power_outage"
            for row in items:
                # Rule looked up at step t, action recorded at t+1.
                if (
                    row.location_id == location
                    and len(row.reactions) < 6
                    and row.start_tick < event.tick_no <= row.end_tick
                    and (restricted_by is None or restricted_by == row.event_type)
                ):
                    row.reactions.append(
                        Reaction(actor_id=event.actor_agent_id, tick=event.tick_no, kind=reason)
                    )
    return InterventionHistory(run_id=run.id, items=items)


@router.post(PATH + "/{intervention_id}/cancel")
async def cancel(
    run_id: UUID,
    intervention_id: str,
    _: None = Depends(require_demo_admin_access),
    session: AsyncSession = Depends(get_db_session),
) -> StatusResponse:
    try:
        async with acquire_run_tick_lock(session.bind, str(run_id)):
            run = await get_required_run(session, run_id)
            await session.refresh(run)
            for identity, _kind, key, index, item in _effects(run):
                if identity != intervention_id:
                    continue
                if "cancelled_tick" in item:
                    break
                if run.current_tick >= item["end_tick"]:
                    raise api_error(status_code=409, detail="Intervention expired")
                metadata = dict(run.metadata_json)
                effects = dict(metadata["world_effects"])
                entries = list(effects[key])
                entries[index] = dict(
                    item,
                    cancelled_tick=run.current_tick,
                    end_tick=run.current_tick,
                    planned_end_tick=item["end_tick"],
                )
                effects[key] = entries
                run.metadata_json = {**metadata, "world_effects": effects}
                try:
                    await session.commit()
                except BaseException:
                    await session.rollback()
                    raise
                break
            else:
                raise api_error(status_code=404, detail="Intervention not found")
    except TickInProgressError as exc:
        raise api_error(
            status_code=409,
            detail="A tick is already in progress for this run",
            code="RUN_TICK_IN_PROGRESS",
        ) from exc
    invalidate_world_reads(str(run_id))
    return StatusResponse(run_id=str(run_id), status="cancelled")
