from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.scenario.embodiment_config import load_embodiment_catalog_for_scenario
from app.sim.action_resolver import ActionIntent, ActionResolver
from app.sim.runtime_context_utils import build_agent_world_context
from app.sim.town import TownTick, seed_town
from app.sim.town_civic import advance
from app.sim.world import AgentState, LocationState, WorldState


@pytest.fixture
def town():
    cafe = LocationState(id="cafe", name="Cafe", location_type="cafe")
    agents = {
        name: AgentState(id=name, name=name, location_id="cafe", workplace_id=job)
        for name, job in (
            ("barista", "cafe"),
            ("customer", "office"),
            ("neighbor", None),
            ("staff", "office"),
        )
    }
    run = SimpleNamespace(
        id="run", scenario_type="narrative_world", metadata_json={}, tick_minutes=5
    )
    seed_town(
        run,
        [
            SimpleNamespace(id=a.id, profile={"workplace_location_id": a.workplace_id})
            for a in agents.values()
        ],
        [cafe],
    )
    state = run.metadata_json["town_society"]
    world = WorldState(
        current_time=datetime(2026, 1, 1, 21),
        agents=agents,
        locations={"cafe": cafe},
        town_business=state["businesses"][0],
        economic_balances={"barista": 500},
        embodiment_catalog=load_embodiment_catalog_for_scenario("narrative_world"),
    )
    return TownTick(Mock(), run, 1, [], [], world, state)


@pytest.mark.asyncio
async def test_compromise_and_majority_change_hours_once(town):
    await advance(town)
    assert not town.state["issues"]
    town.business["sales"] = 150
    town.emit("town_business", actor="customer", business_id=town.business["id"], action="sale")
    town.residents["neighbor"]["spent"] = 5
    await advance(town)
    (issue,) = town.state["issues"]
    assert issue["proposer_id"] == "customer"
    assert issue["status"] == "open"
    assert issue["oppose"] == 1 and issue["support"] == 2
    town.tick += 2
    await advance(town)
    assert issue["status"] == "voting" and issue["support"] == 3
    assert issue["abstain"] == 1 and "一小时" in issue["title"]
    assert town.business["closing_hour"] == 21
    town.tick += 2
    await advance(town)
    await advance(town)
    assert issue["status"] == "passed" and town.business["closing_hour"] == 22
    assert [e.payload["action"] for e in town.events].count("resolve") == 1
    assert [e.payload["action"] for e in town.events].count("ballot") == 4


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["arrears", "stock", "cash"])
async def test_conditions_at_vote_can_defeat_extension(town, change):
    town.business["wages"] = 100
    await advance(town)
    if change == "cash":
        town.residents["staff"]["cash"] = 0
    else:
        town.business[change] = int(change == "arrears")
    town.tick += 2
    await advance(town)
    town.tick += 2
    await advance(town)
    (issue,) = town.state["issues"]
    assert issue["support"] == (2 if change == "cash" else 0)
    assert issue["status"] == "rejected" and town.business["closing_hour"] == 21


def context(world):
    return build_agent_world_context(
        world=world,
        agent_id="barista",
        current_goal=None,
        current_location_id="cafe",
        home_location_id=None,
        nearby_agent_id=None,
        workplace_location_id="cafe",
    )


def test_closing_and_intervention_take_precedence_over_offer(town):
    world = town.world
    resolver = ActionResolver()
    work = ActionIntent("barista", "work", payload={"agent_id": "fake", "location_id": "elsewhere"})
    coffee = ActionIntent(
        "barista", "start_activity", "cafe", payload={"activity_type": "drink_coffee"}
    )
    for hour, shutdown in ((21, False), (22, True)):
        town.business["closing_hour"] = hour
        if shutdown:
            world.world_effects = {"location_shutdowns": [{"location_id": "cafe"}]}
        ctx = context(world)
        assert "cafe_offer" not in ctx and "cafe" in ctx["unavailable_location_ids"]
        assert "work" not in ctx["world_rules_summary"]["available_actions"]
        assert not any(
            row["activity_type"] == "drink_coffee" for row in ctx["available_activities"]
        )
        for intent in (work, coffee, ActionIntent("customer", "move", "cafe")):
            assert resolver.resolve(world, intent).reason == "cafe_closed"
    world.world_effects = {}
    assert context(world)["cafe_offer"]["price"] == 150
    result = resolver.resolve(world, work)
    assert result.accepted and result.event_payload == {
        "agent_id": "barista",
        "location_id": "cafe",
    }
    assert resolver.resolve(world, coffee).accepted
