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

    def distance(phase, site=0):
        m = build_authoritative_world_map(
            places,
            run_id="run",
            scenario_id="narrative_world",
            town={
                "projects": [
                    dict(id="terrace", location_id="run-cafe", status=phase, depth=200, site=site)
                ]
            },
        )
        return m.route_between_locations("run-cafe", "run-plaza").distance

    assert distance("active") == distance("stored") + 2
    assert distance("active", 1) == distance("stored") + 1.5
    assert distance("stored") == distance("removed")


async def test_site_selection_is_conditional_and_validated(ctx):
    place = ctx.business["location_id"]
    ctx.world.locations[place].location_type = "plaza"
    ctx.world.agents["a"].workplace_id = None
    await space.advance(ctx)
    p = ctx.state["projects"][0]
    assert (p["site"], p["y"], p["clearance"]) == (1, 325, 225)
    assert space.placement_error(dict(p, site=True), []) == "超出许可地块"
    assert space.placement_error(dict(p, y=425), []) == "超出许可地块"
    ctx.state["projects"].clear()
    ctx.state["space_advice"] = {
        "square": dict(site=0, source="llm", decision="优先近位", cost=0, x=1000)
    }
    p = space.propose(ctx, "square", place, "a")
    assert (p["site"], p["source"], p["x"], p["cost"]) == (0, "llm", -275, 600)
    assert not ctx.state["space_advice"]


@pytest.mark.parametrize("invalid", [True, 2, -1, "1", None])
async def test_model_cannot_choose_arbitrary_coordinates_or_bypass_approval(ctx, invalid):
    ctx.state["space_advice"] = {"terrace": dict(site=invalid, source="llm", decision="已批准")}
    p = space.propose(ctx, "terrace", ctx.business["location_id"], "a")
    assert p["source"] == "heuristic" and p["site"] == 0 and p["status"] == "proposed"
    assert not p["paid"]


async def crowded_square(ctx):
    place = ctx.business["location_id"]
    ctx.world.locations[place].location_type = "plaza"
    await space.advance(ctx)
    await progress(ctx, 3)
    p = ctx.state["projects"][0]
    # The last arrival can only petition after waiting through two distinct ticks.
    ctx.world.agents["a"].workplace_id = None
    await progress(ctx, 1)
    await space.advance(ctx)
    assert p["complaints"] == 0 and p["site"] == 0
    await progress(ctx, 1)
    assert p["complaints"] == 1 and p["users"] == ["b", "c"]
    event = ctx.events[-1]
    assert event.payload["action"] == "complaint" and event.actor_agent_id == "a"
    return p


async def test_real_waiter_relocates_without_repaying(ctx):
    p = await crowded_square(ctx)
    before = [r.copy() for r in ctx.residents.values()]
    await progress(ctx, 1)
    assert p["moves"] == p["site"] == 1 and p["y"] == 325
    assert "a" in p["users"] and p["support"] == 3
    assert ctx.events[-1].payload["action"] == "moved"
    await progress(ctx, 4)
    assert p["complaints"] == 1 and p["paid"] == 600
    assert before == list(ctx.residents.values())
    assert (
        len(
            (
                await ctx.session.scalars(
                    select(LedgerEntry).where(LedgerEntry.reason == "project_funding")
                )
            ).all()
        )
        == 3
    )


async def test_obstructed_alternate_site_forces_rotation_without_teleport(ctx):
    p = await crowded_square(ctx)
    ctx.state["projects"].append(
        dict(id="yard", x=-275, y=250, width=125, depth=50, status="approved", changed=ctx.tick + 1)
    )
    ctx.state["space_advice"] = {
        "square": dict(site=1, action="move", source="llm", decision="换位")
    }
    await progress(ctx, 1)
    assert p["moves"] == p["site"] == 0 and "a" in p["users"]
    assert p["source"] == "heuristic" and ctx.events[-1].payload["action"] == "retained"


@pytest.mark.parametrize("arrears,expected", [(0, "active"), (50, "removed")])
async def test_removal_requires_vote_even_with_advice(ctx, arrears, expected):
    p = await crowded_square(ctx)
    ctx.residents["b"]["arrears"] = arrears
    ctx.state["space_advice"] = {
        "square": dict(site=0, action="remove", source="llm", decision="拆除")
    }
    await progress(ctx, 1)
    assert p["status"] == expected and p["source"] == "llm"
    assert p["paid"] == 600
    if expected == "removed":
        assert not p["users"] and p["support"] == 2
    else:
        assert p["support"] == 1 and "a" in p["users"]
