"""INT-017. Tokens only grant access to explicitly projected play endpoints."""

from hashlib import sha256
from secrets import token_urlsafe
from time import time
from typing import Literal, Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel, ConfigDict, FiniteFloat, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import require_demo_admin_access
from app.api.errors import api_error
from app.api.routes.run_world import resolve_subject_agent_id
from app.sim.play_social import panel, journal, save
from app.sim.play import walk, map_points, close_enough, point, profile
from app.infra.read_cache import invalidate_world_reads
from app.sim.context import get_run_world_time
from app.sim.movement import AgentMovementState
from app.sim.world_map import build_authoritative_world_map, resolve_movement_position
from app.sim.investigation import (
    findings,
    onsite,
    ACTIONS,
    owned_clue,
    dialogue_action,
    recent_topics,
)
from app.api.routes.runs import get_required_run
from app.api.routes.run_director import queue_director_event
from app.api.schemas.simulation import DirectorEventRequest
from app.infra.db import get_db_session
from app.infra.settings import get_settings
from app.sim.tick_lock import acquire_run_tick_lock
from app.sim.errors import TickInProgressError
from app.store.models import Agent, Location, PlaySession, SimulationRun

TTL = 60
Session = Annotated[AsyncSession, Depends(get_db_session)]


def error(code, status):
    return api_error(status_code=status, detail=code, code=code)


def enabled(response: Response):
    if not get_settings().play_sessions_enabled or not get_settings().demo_admin_password:
        raise error("PLAY_DISABLED", 404)
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/{run_id}/play", dependencies=[Depends(enabled)])


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Grant(Request):
    role: Literal["truman", "resident", "observer", "director"]
    agent_id: str | None = Field(None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def resident_only(self):
        if (self.role == "resident") != (self.agent_id is not None):
            raise ValueError("Only resident grants specify an agent")
        return self


class Action(Request):
    tick: int = Field(ge=0)
    action: Literal[
        "move",
        "work",
        "rest",
        "investigate",
        "ask",
        "talk",
        "share",
        "buy",
        "gift",
        "take",
        "use",
        "sit",
        "brew",
    ]
    text: str | None = Field(None, min_length=1, max_length=240)
    clue_id: str | None = Field(None, min_length=1, max_length=64)
    agent_id: str | None = Field(None, min_length=1, max_length=64)
    location_id: str | None = Field(None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def target(self):
        if (self.action in {"ask", "talk", "share", "gift"}) != (self.agent_id is not None):
            raise ValueError("Invalid agent target")
        if (self.action == "talk") != (self.text is not None) or (
            self.text and not self.text.strip()
        ):
            raise ValueError("Only talk requires text")
        if self.action != "ask" and (self.action == "share") != (self.clue_id is not None):
            raise ValueError("Only share requires a clue")
        if (self.action == "move") != (self.location_id is not None):
            raise ValueError("Only move requires a location")
        return self


class Position(Request):
    tick: int = Field(ge=0)
    position_meters: list[FiniteFloat] = Field(min_length=3, max_length=3)


class Intervention(Request):
    event_type: Literal["shutdown", "power_outage"]
    location_id: str = Field(min_length=1, max_length=64)
    duration_ticks: int = Field(ge=1, le=144)


def digest(value: str):
    return sha256(value.encode()).hexdigest()


async def locked(run_id: UUID, session: Session):
    try:
        async with acquire_run_tick_lock(session.bind, str(run_id)):
            yield
    except TickInProgressError as exc:
        raise error("RUN_TICK_IN_PROGRESS", 409) from exc


async def authenticate(run_id: UUID, session: Session, authorization: str | None = Header(None)):
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() == "bearer" and token:
        lease = await session.get(PlaySession, digest(token), populate_existing=True)
        if lease and lease.run_id == str(run_id) and lease.expires > time():
            return lease
    raise error("INVALID_PLAY_SESSION", 401)


Lease = Annotated[PlaySession, Depends(authenticate)]


@router.post("/sessions", dependencies=[Depends(require_demo_admin_access), Depends(locked)])
async def create(run_id: UUID, body: Grant, session: Session):
    run = await get_required_run(session, run_id)
    actor = None
    if body.role in ("truman", "resident"):
        agents = list(await session.scalars(select(Agent).where(Agent.run_id == run.id)))
        subject = resolve_subject_agent_id(agents, run.scenario_type)
        actor = subject if body.role == "truman" else body.agent_id
        if not actor or actor not in {a.id for a in agents}:
            raise error("AGENT_NOT_FOUND", 404)
        if body.role == "resident" and actor == subject:
            raise error("ROLE_MISMATCH", 403)
    now = int(time())
    await session.execute(
        delete(PlaySession).where(PlaySession.run_id == run.id, PlaySession.expires <= now)
    )
    if actor and await session.scalar(
        select(PlaySession).where(PlaySession.run_id == run.id, PlaySession.agent_id == actor)
    ):
        raise error("AGENT_CONTROLLED", 409)
    token = token_urlsafe(32)
    session.add(
        PlaySession(
            run_id=run.id,
            agent_id=actor,
            token_hash=digest(token),
            role=body.role,
            expires=now + TTL,
        )
    )
    await session.commit()
    return dict(token=token, role=body.role, agent_id=actor, ttl_seconds=TTL)


@router.get("/view")
async def view(session: Session, lease: Lease):
    run = await session.get(SimulationRun, lease.run_id, populate_existing=True)
    tick = run.current_tick
    places, coords = await map_points(session, run)
    people = await session.scalars(
        select(Agent).where(Agent.run_id == lease.run_id).order_by(Agent.id)
    )
    by_id = {a.id: a for a in people}
    own = by_id.get(lease.agent_id)
    agents = []
    for person in by_id.values():
        if lease.agent_id and person != own and not (own and close_enough(own, coords, person)):
            continue
        row = dict(id=person.id, name=person.name, location_id=person.current_location_id)
        if person == own:
            position = point(person, coords)
            movement = AgentMovementState.from_dict(person.movement)
            if movement:
                topology = build_authoritative_world_map(
                    places,
                    town=(run.metadata_json or {}).get("town_society"),
                    scenario_id=run.scenario_type,
                    run_id=run.id,
                )
                position = resolve_movement_position(
                    movement, topology, movement.progress_at(get_run_world_time(run), tick)
                )
            row["position_meters"] = position
        agents.append(row)
    clues, feedback, reply = await findings(session, lease)
    return dict(
        tick=tick,
        role=lease.role,
        agent_id=lease.agent_id,
        weather=(run.metadata_json or {}).get("play", {}).get("weather", "clear"),
        pending=lease.queued_tick == tick,
        agents=agents,
        clues=clues,
        feedback=feedback,
        profile=await profile(session, run, own) if own else None,
        reply=reply,
        nearby_ids=[p["id"] for p in agents if own and p["id"] != own.id],
        **await panel(
            session, run, lease.agent_id, [p["id"] for p in agents if own and p["id"] != own.id]
        ),
        can_investigate=bool(own and close_enough(own, coords)),
        locations=[
            dict(id=p.id, name=p.name, x=p.x, y=p.y, position_meters=coords[p.id]) for p in places
        ],
    )


@router.post("/position", dependencies=[Depends(locked)])
async def position(body: Position, session: Session, lease: Lease):
    if not lease.agent_id:
        raise error("ROLE_FORBIDDEN", 403)
    run = await session.get(SimulationRun, lease.run_id, populate_existing=True)
    if body.tick != run.current_tick:
        raise error("POSITION_CONFLICT", 409)
    person = await session.get(Agent, lease.agent_id, populate_existing=True)
    _, coords = await map_points(session, run)
    result = walk(person, coords, body.position_meters)
    if result is None:
        raise error("POSITION_CONFLICT", 409)
    await session.commit()
    invalidate_world_reads(lease.run_id)
    return {"position_meters": result}


@router.post("/heartbeat", dependencies=[Depends(locked)])
async def heartbeat(session: Session, lease: Lease):
    lease.expires = int(time()) + TTL
    await session.commit()
    return {"ttl_seconds": TTL}


@router.delete("/sessions/current", dependencies=[Depends(locked)])
async def release(session: Session, lease: Lease):
    await session.delete(lease)
    await session.commit()
    return {"status": "released"}


async def require_place(session, lease, place):
    if not await session.scalar(
        select(Location.id).where(Location.id == place, Location.run_id == lease.run_id)
    ):
        raise error("LOCATION_NOT_FOUND", 404)


@router.post("/actions", dependencies=[Depends(locked)])
async def submit(body: Action, session: Session, lease: Lease):
    if not lease.agent_id:
        raise error("ROLE_FORBIDDEN", 403)
    current = await session.scalar(
        select(SimulationRun.current_tick).where(SimulationRun.id == lease.run_id)
    )
    if body.tick != current or lease.queued_tick == current:
        raise error("ACTION_CONFLICT", 409)
    if body.location_id:
        await require_place(session, lease, body.location_id)
    if body.action in ACTIONS or body.action == "work":
        loc = await onsite(session, lease.run_id, lease.agent_id, body.agent_id)
        if not loc:
            raise error("NOT_ON_SITE", 409)
        if body.action == "buy":
            run = await session.get(SimulationRun, lease.run_id)
            town = (run.metadata_json or {}).get("town_society") or {}
            shops = town.get("businesses", [])
            if (
                not shops
                or shops[0]["location_id"] != loc
                or (await profile(session, run, await session.get(Agent, lease.agent_id)))["cash"]
                is None
            ):
                raise error("SHOP_UNAVAILABLE", 409)
        if body.clue_id and not await owned_clue(
            session, lease.run_id, lease.agent_id, body.clue_id
        ):
            raise error("CLUE_NOT_FOUND", 404)
    if body.text:
        run = await session.get(SimulationRun, lease.run_id)
        state = journal(run)
        draft = token_urlsafe(12)
        state.setdefault("drafts", {})[lease.agent_id] = dict(id=draft, text=body.text.strip())
        save(run, state)
    lease.queued_tick = current
    lease.action = dict(
        action_type=body.action,
        target_location_id=body.location_id,
        target_agent_id=body.agent_id,
        **(
            dict(
                await dialogue_action(
                    body.text, recent_topics(state, lease.agent_id, body.agent_id)
                ),
                draft=draft,
            )
            if body.text
            else {}
        ),
        **({"clue_id": body.clue_id} if body.clue_id else {}),
    )
    await session.commit()
    return {"status": "queued"}


class Environment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tick: int = Field(ge=0)
    action: Literal["clear", "cloudy", "rain", "restock"]


@router.post("/environment", dependencies=[Depends(locked)])
async def environment(body: Environment, session: Session, lease: Lease):
    if lease.role != "director":
        raise error("ROLE_FORBIDDEN", 403)
    run = await session.get(SimulationRun, lease.run_id, populate_existing=True)
    if run.current_tick != body.tick:
        raise error("ACTION_CONFLICT", 409)
    state = journal(run)
    if body.action == "restock":
        day = (run.current_tick * run.tick_minutes) // 1440
        if state.get("refilled") == day or day not in state.get("supply", {}).values():
            raise error("RESTOCK_UNAVAILABLE", 409)
        state["supply"] = {}
        state["refilled"] = day
    else:
        state["weather"] = body.action
    save(run, state)
    await session.commit()
    invalidate_world_reads(lease.run_id)
    return {"status": "applied"}


@router.post("/interventions")
async def intervene(run_id: UUID, body: Intervention, session: Session, lease: Lease):
    if lease.role != "director":
        raise error("ROLE_FORBIDDEN", 403)
    await require_place(session, lease, body.location_id)
    payload = DirectorEventRequest(
        event_type=body.event_type,
        location_id=body.location_id,
        payload={"duration_ticks": body.duration_ticks},
    )
    return await queue_director_event(run_id, payload, session)
