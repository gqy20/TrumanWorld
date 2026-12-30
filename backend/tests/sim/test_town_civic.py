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


async def vote(ctx):
    ctx.tick += 2
    await advance(ctx)
    ctx.tick += 2
    await advance(ctx)


async def evening(ctx, day, *, purchase=False, outage=False, unavailable=False):
    hour = ctx.business["closing_hour"] - 1
    for minute in range(0, 60, 5):
        ctx.counter_available = not (unavailable and minute == 45)
        ctx.tick += 1
        ctx.world.current_time = datetime(2026, 1, day, hour, minute)
        if minute == 15 and purchase:
            ctx.emit(
                "town_business", action="sale", business_id=ctx.business["id"], actor="customer"
            )
        await advance(ctx, blocked={"cafe"} if outage and minute == 30 else set())
    ctx.tick += 1
    ctx.world.current_time = datetime(2026, 1, day + 1, 6)
    await advance(ctx)


@pytest.mark.asyncio
@pytest.mark.parametrize("purchase", [True, False])
async def test_late_shift_review_is_separate_and_only_changes_hours_after_majority(town, purchase):
    town.business["wages"] = 100
    await advance(town)
    await vote(town)
    (first,) = town.state["issues"]
    assert first["status"] == "passed"
    await evening(town, 2, outage=True)
    await evening(town, 3, purchase=purchase)
    assert town.state["hours_review"]["nights"] == 1
    town.state["contracts"][0]["status"] = "fulfilled"
    await evening(town, 4)
    assert len(town.state["issues"]) == 1
    town.state["contracts"][0]["status"] = "active"
    await advance(town)
    review = town.state["issues"][-1]
    assert review["id"] != first["id"] and review["proposer_id"] == "barista"
    assert town.business["closing_hour"] == 22
    town.state["negotiation"] = dict(hours=2, votes={k: "oppose" for k in town.residents})
    await vote(town)
    await advance(town)
    assert review["status"] == ("rejected" if purchase else "passed")
    assert town.business["closing_hour"] == (22 if purchase else 21)
    assert first["status"] == "passed"
    assert sum(e.payload["action"] == "resolve" for e in town.events) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("motion", ["observe", "shorten"])
async def test_model_can_wait_one_more_full_shift_but_only_residents_can_change_hours(town, motion):
    from app.sim.town_deliberation import apply, consult, pending

    town.business["wages"] = 100
    await advance(town)
    await vote(town)
    first = town.state["issues"][0]
    review = town.state["hours_review"]
    review.update(nights=2, day="2026-01-03", buyers=[])
    town.world.current_time = datetime(2026, 1, 4, 6)
    seen, calls = set(), []

    async def ask(tick, key, role, facts, choices):
        if key not in ("petition", "review_vote"):
            return None
        calls.append(key)
        assert all(name not in str(facts) for name in town.residents)
        return motion if key == "petition" else "oppose"

    frame = dict(town_society=town.state, tick=town.tick, run=dict(id=town.run.id))
    observed = dict(day=review["day"], buyers=0)
    advice = await consult(frame, ask, seen, observation=observed)
    assert "petition" not in await consult(frame, ask, seen, observation=observed)
    token = pending.set(advice)
    try:
        apply(town, town.tick - 1)
        assert "petition" not in review
        apply(town, town.tick)
    finally:
        pending.reset(token)
    assert review["petition"] == motion
    await advance(town)
    if motion == "observe":
        await evening(town, 4, unavailable=True)
        assert town.state["issues"] == [first]
        await evening(town, 5)
        assert review["nights"] == 3
    assert len(town.state["issues"]) == 2
    assert town.business["closing_hour"] == 22
    frame["tick"] = town.tick
    ballots = await consult(frame, ask, seen)
    assert calls == ["petition", "review_vote", "review_vote"]
    issue_id, votes = ballots["review"]
    votes["neighbor"] = "support"
    token = pending.set(ballots)
    try:
        ballots["review"] = ("other-world", votes)
        apply(town, town.tick)
        assert "review_votes" not in town.state["issues"][-1]
        ballots["review"] = (issue_id, votes)
        apply(town, town.tick)
    finally:
        pending.reset(token)
    await vote(town)
    outcome = town.state["issues"][-1]
    assert outcome["oppose"] == 2 and outcome["abstain"] == 1
    assert outcome["status"] == "rejected" and town.business["closing_hour"] == 22
    assert "review_votes" not in outcome
    assert (
        sum(
            e.payload.get("action") == "ballot" and e.payload.get("source") == "llm"
            for e in town.events
        )
        == 2
    )


@pytest.mark.asyncio
async def test_unavailable_counter_does_not_count_as_an_empty_evening(town):
    town.business["wages"] = 100
    await advance(town)
    await vote(town)
    await evening(town, 2, unavailable=True)
    await evening(town, 3)
    assert town.state["hours_review"]["nights"] == 1
    assert len(town.state["issues"]) == 1
    await evening(town, 4)
    assert len(town.state["issues"]) == 2


@pytest.mark.asyncio
async def test_partial_hours_do_not_count_and_half_the_town_cannot_revoke(town):
    town.business["wages"] = 100
    await advance(town)
    await vote(town)
    town.counter_available = True
    for minute in (0, 5, 5, 15, 55):
        town.tick += 1
        town.world.current_time = datetime(2026, 1, 2, 21, minute)
        await advance(town)
    await evening(town, 3)
    assert len(town.state["issues"]) == 1
    assert town.state["hours_review"]["nights"] == 1
    town.world.agents["staff"].workplace_id = None
    await evening(town, 4)
    await vote(town)
    review = town.state["issues"][-1]
    assert review["support"] == review["abstain"] == 2
    assert review["status"] == "rejected" and town.business["closing_hour"] == 22


@pytest.mark.asyncio
async def test_two_hour_mandate_can_be_reduced_in_steps_but_old_towns_are_unchanged(town):
    town.business["wages"] = 100
    await advance(town)
    town.state["negotiation"] = dict(hours=2, votes={"barista": "support"})
    await vote(town)
    assert town.business["closing_hour"] == 23
    for day, hour in ((2, 22), (4, 21)):
        await evening(town, day)
        await evening(town, day + 1)
        await vote(town)
        assert town.business["closing_hour"] == hour
    await evening(town, 6)
    assert len({i["id"] for i in town.state["issues"]}) == 3
    del town.state["hours_review"]
    town.business["closing_hour"] = 22
    await evening(town, 7)
    await evening(town, 8)
    assert len(town.state["issues"]) == 3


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
