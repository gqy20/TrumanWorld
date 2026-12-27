from copy import deepcopy
from datetime import datetime
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.sim import town_space as space
from app.sim.economic_state_service import EconomicStateService
from app.sim.town import TownTick, seed_town
from app.sim.world import AgentState, LocationState, WorldState
from app.sim.world_map import build_authoritative_world_map
from app.store.models import LedgerEntry
from tests.factories import make_run_with_location_agents

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def ctx(db_session):
    run, cafe, agents = make_run_with_location_agents(
        "town",
        run_kwargs={"scenario_type": "narrative_world"},
        location_kwargs={"location_type": "cafe"},
        agents=[{"agent_id": i} for i in "abc"],
    )
    seed_town(run, agents, [cafe])
    db_session.add_all([run, cafe, *agents])
    await db_session.flush()
    state = deepcopy(run.metadata_json["town_society"])
    world = WorldState(current_time=datetime(2026, 1, 1, 10), town_business=state["businesses"][0])
    world.locations[cafe.id] = LocationState(cafe.id, "Cafe", location_type="cafe")
    for a in agents:
        world.agents[a.id] = AgentState(a.id, a.name, cafe.id)
        await EconomicStateService(db_session).ensure_economic_state(world, a.id, 0, run.id)
    world.agents["a"].workplace_id = cafe.id
    return TownTick(db_session, run, 1, agents, [], world, state)


async def progress(ctx, n):
    for _ in range(n):
        ctx.tick += 1
        await space.advance(ctx)


async def test_access_and_placement_are_enforced_before_payment(ctx):
    place = ctx.business["location_id"]
    for key in ("terrace", "yard", "square"):
        with pytest.raises(ValueError):
            space.propose(ctx, key, place, "b")
    p = space.propose(ctx, "terrace", place, "a")
    assert space.placement_error(p, [p]) == "通道不足 1.5 米"
    await progress(ctx, 1)
    assert p["status"] == "revised" and p["clearance"] == 175
    assert space.placement_error(p, [dict(p)]) == "占地冲突"
    assert space.placement_error(dict(p, x=1000), []) == "超出许可地块"
    ctx.business["arrears"] = 30
    await progress(ctx, 1)
    assert p["status"] == "rejected" and p["oppose"] == 3 and not p["paid"]


async def test_payment_occupancy_overnight_reopen_and_retirement(ctx):
    ctx.business["sales"] = 300
    await space.advance(ctx)
    await progress(ctx, 3)
    p = ctx.state["projects"][0]
    assert p["status"] == "building" and p["labor"] == 240
    assert ctx.business["balance"] == 7300 and ctx.business["costs"] == 1200
    with pytest.raises(ValueError):
        await space.purchase(ctx, p, "b")
    await progress(ctx, 2)
    assert p["users"] == ["b", "c"] and p["visits"] == 2
    ctx.world.agents["b"].activity = SimpleNamespace(
        claimed_resource_ids=("slot:cafe:window-chair:sit",)
    )
    await progress(ctx, 1)
    assert p["users"] == ["c"]
    ctx.world.agents["b"].activity = None
    ctx.world.current_time = ctx.world.current_time.replace(hour=21)
    await progress(ctx, 1)
    assert p["status"] == "stored" and not p["users"]
    ctx.world.current_time = ctx.world.current_time.replace(hour=9)
    await progress(ctx, 1)
    assert p["status"] == "active" and p["visits"] == 4
    ctx.business["arrears"] = 1
    ctx.tick = p["until"]
    await space.advance(ctx)
    assert p["status"] == "removed" and not p["users"]
    rows = (
        await ctx.session.scalars(select(LedgerEntry).where(LedgerEntry.ref_type == "project"))
    ).all()
    assert {r.reason: r.amount_cents for r in rows} == {
        "project_funding": 1200,
        "project_materials": 960,
        "project_labor": 240,
    }
    assert len(rows) == 3


async def test_public_budget_only_charges_supporters(ctx):
    place = ctx.business["location_id"]
    ctx.world.locations[place].location_type = "plaza"
    ctx.residents["c"]["cash"] = 100
    await space.advance(ctx)
    await progress(ctx, 2)
    p = ctx.state["projects"][0]
    assert p["support"] == 2 and p["paid"] == 600
    assert [ctx.residents[k]["spent"] for k in "abc"] == [300, 300, 0]
    assert ctx.residents["c"]["cash"] == 100
    await ctx.refresh_cash()
    assert ctx.residents["a"]["cash"] == 9700
    assert ctx.residents["b"]["cash"] == 9820


async def test_insufficient_operating_capital_and_legacy_world(ctx):
    ctx.business.update(sales=300, balance=10)
    await space.advance(ctx)
    await progress(ctx, 3)
    assert ctx.state["projects"][0]["status"] == "rejected"
    assert ctx.business["balance"] == 10
    del ctx.state["projects"]
    await space.advance(ctx)
    assert "projects" not in ctx.state


async def test_approach_distance_restored_when_packed_away():
    places = [SimpleNamespace(id="run-" + key) for key in ("cafe", "plaza")]

    def distance(phase):
        m = build_authoritative_world_map(
            places,
            run_id="run",
            scenario_id="narrative_world",
            town={
                "projects": [dict(id="terrace", location_id="run-cafe", status=phase, depth=200)]
            },
        )
        return m.route_between_locations("run-cafe", "run-plaza").distance

    assert distance("active") == distance("stored") + 2
    assert distance("stored") == distance("removed")
