"""Read once under the existing run lock. A committed tick consumes its own input."""

from math import dist
from time import time

from app.scenario.spatial_manifest import load_world_map_manifest_for_scenario
from app.sim.location_utils import current_room
from app.sim.mental_state import read_needs
from app.store.models import AgentEconomicState, Location
from sqlalchemy import select
from app.infra.settings import get_settings
from app.store.models import PlaySession


async def load_controls(session, run, world):
    if not get_settings().play_sessions_enabled:
        return
    leases = await session.scalars(
        select(PlaySession)
        .where(
            PlaySession.run_id == run.id,
            PlaySession.agent_id.is_not(None),
            PlaySession.expires > time(),
        )
        .execution_options(populate_existing=True)
    )
    world.player_controls = {
        lease.agent_id: dict(lease.action)
        if lease.queued_tick == run.current_tick and lease.action
        else None
        for lease in leases
    }
    from app.sim.play_plans import plan_visits

    plan_visits(run, world)


RADIUS = 2.5


async def map_points(session, run):
    places = list(
        await session.scalars(
            select(Location).where(Location.run_id == run.id).order_by(Location.id)
        )
    )
    manifest = load_world_map_manifest_for_scenario(run.scenario_type)
    anchors = {p.id: p.position for p in manifest.locations} if manifest else {}
    return places, {
        p.id: anchors.get(p.id.removeprefix(run.id + "-"), (float(p.x), 0.0, float(p.y)))
        for p in places
    }


def point(person, coords):
    saved = (person.status or {}).get("play_position", {})
    if saved.get("location_id") == person.current_location_id and saved.get("xyz"):
        return saved["xyz"]
    return coords.get(person.current_location_id)


def close_enough(person, coords, peer=None):
    loc = person.current_location_id
    if (
        not loc
        or person.movement
        or loc not in coords
        or dist(point(person, coords), coords[loc]) > RADIUS
    ):
        return False
    return peer is None or (
        peer.current_location_id == loc
        and current_room(person) == current_room(peer)
        and close_enough(peer, coords)
        and dist(point(person, coords), point(peer, coords)) <= RADIUS
    )


def walk(person, coords, xyz):
    here = point(person, coords)
    if not here or person.movement or person.activity:
        return None
    now = time()
    saved = (person.status or {}).get("play_position", {})
    limit = min(RADIUS, 0.15 + 6 * max(0, now - saved.get("at", 0)))
    x, _, z = xyz
    if dist(here, (x, here[1], z)) > limit:
        return None
    # UE street bounds in metres (UE Y, -UE X). Building centres omit the waterfront.
    if not (-19.4 <= x <= 19.4 and -17.9 <= z <= 14.7):
        return None
    nearest = min(coords, key=lambda key: dist((x, z), coords[key][::2]))
    anchor = coords[nearest]
    if dist((x, z), anchor[::2]) <= RADIUS:
        person.current_location_id = nearest
    position = [x, coords[person.current_location_id][1], z]
    person.status = {
        **(person.status or {}),
        "play_position": {"location_id": person.current_location_id, "xyz": position, "at": now},
    }
    return position


async def profile(session, run, person):
    cash = await session.scalar(
        select(AgentEconomicState.cash_cents).where(
            AgentEconomicState.run_id == run.id, AgentEconomicState.agent_id == person.id
        )
    )
    town = (run.metadata_json or {}).get("town_society") or {}
    if cash is None:
        cash = town.get("residents", {}).get(person.id, {}).get("cash")
    status = person.status or {}
    needs = read_needs(status.get("mental_state"))
    plan = person.current_plan or {}
    schedule = "，".join(
        label + plan[k]
        for k, label in (("morning", "早上"), ("daytime", "白天"), ("evening", "晚上"))
        if isinstance(plan.get(k), str) and plan[k]
    )
    return dict(
        name=person.name,
        job=person.occupation or "",
        cash=cash,
        energy=max(0, min(100, round(status.get("energy", 90)))),
        hunger=round(100 * (1 - needs["physiological"])),
        social=round(100 * needs["belonging"]),
        schedule=schedule or "暂无日程",
    )
