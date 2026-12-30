from datetime import datetime
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.scenario.bundle_world.heuristics import _continue_day
from app.sim.economic_state_service import EconomicStateService
from app.sim.town import TownTick, seed_town
from app.sim.town_business import advance, purchase_error
from app.sim.world import AgentState, WorldState
from app.store.models import Event, LedgerEntry


@pytest_asyncio.fixture
async def town(db_session):
    await db_session.begin()
    agents = {
        name: AgentState(id=name, name=name, location_id=place, workplace_id=place, status={})
        for name, place in (("barista", "cafe"), ("customer", "office"))
    }
    run = SimpleNamespace(
        id="run", scenario_type="narrative_world", metadata_json={}, tick_minutes=5, current_tick=0
    )
    seed_town(
        run,
        [
            SimpleNamespace(id=a.id, profile={"workplace_location_id": a.workplace_id})
            for a in agents.values()
        ],
        [
            SimpleNamespace(location_type="cafe", id="cafe", name="Cafe"),
            SimpleNamespace(location_type="office", id="office", name="Office"),
        ],
    )
    state = run.metadata_json["town_society"]
    world = WorldState(
        current_time=datetime(2026, 1, 1, 10),
        current_tick=1,
        agents=agents,
        locations={},
        town_business=state["businesses"][0],
        economic_balances={"customer": 10000},
    )
    return TownTick(db_session, run, 1, [], [], world, state)


def event(ctx, kind, owner="customer", activity="order"):
    ctx.events.append(
        Event(
            run_id=ctx.run.id,
            tick_no=ctx.tick,
            event_type=kind,
            actor_agent_id=owner,
            location_id=ctx.world.agents[owner].location_id,
            payload={
                "activity_id": activity,
                "activity_type": "drink_coffee",
                "target_entity_id": "cafe",
            },
        )
    )


@pytest.mark.asyncio
async def test_order_holds_quote_until_delivery_and_refunds_interruption(town):
    service = EconomicStateService(town.session)
    buyer = await service.ensure_economic_state(town.world, "customer", 1, town.run.id)
    event(town, "activity_started")
    await advance(town)
    assert buyer.cash_cents == 9850 and town.business["sales"] == 0
    town.tick += 1
    event(town, "activity_interrupted")
    await advance(town)
    assert buyer.cash_cents == 10000 and town.business["stock"] == 12
    town.tick += 1
    event(town, "activity_started", activity="second")
    await advance(town)
    town.business["price"] = 180
    town.tick += 1
    event(town, "activity_completed", owner="barista", activity="second")
    event(town, "activity_completed", activity="second")
    event(town, "activity_completed", activity="second")
    await advance(town)
    await advance(town)
    assert buyer.cash_cents == 9850 and town.business["balance"] == 8650
    assert town.business["stock"] == 11 and town.business["sales"] == 150
    sales = (
        await town.session.scalars(select(LedgerEntry).where(LedgerEntry.reason == "cafe_purchase"))
    ).all()
    assert [(row.amount_cents, row.ref_id) for row in sales] == [(150, "customer")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "staff,stock,reserved,available",
    [(False, 5, 0, False), (True, 0, 0, False), (True, 1, 1, False), (True, 1, 0, True)],
)
async def test_counter_proof_requires_active_work_and_unreserved_stock(
    town, staff, stock, reserved, available
):
    town.business["stock"] = stock
    if reserved:
        town.business["orders"] = {"held": {"owner": "customer", "price": 150}}
    if staff:
        event(town, "work", "barista")
    await advance(town)
    assert town.counter_available is available


@pytest.mark.asyncio
async def test_scheduled_closer_supplies_all_twelve_five_minute_slots(town):
    from app.sim import town_civic
    from app.sim.town_population import assign_closing_shift, routine

    profile = dict(
        tier="ordinary",
        number=13,
        workplace_location_id="cafe",
        cafe="cafe",
        plaza="plaza",
        shop="mall",
    )
    town.agents = [SimpleNamespace(id="barista", profile=profile)]
    town.business["closing_hour"] = 22
    town.state["issues"] = [dict(status="passed")]
    assign_closing_shift(town)
    for minute in range(0, 60, 5):
        town.world.current_time = datetime(2026, 1, 1, 21, minute)
        town.world.current_tick = town.tick
        intent = routine(town.world, "barista", profile, "home")
        assert intent.action_type == "work"
        event(town, intent.action_type, "barista")
        await advance(town)
        assert town.counter_available
        await town_civic.advance(town)
        town.tick += 1
    assert town.state["hours_review"]["nights"] == 1
    assert town.business["wages"] == 60 * town.state["contracts"][0]["amount"]


@pytest.mark.asyncio
async def test_actual_work_pays_once_and_restocks_from_shop_cash(town):
    shop = town.business
    shop.update(stock=4, price=180)
    event(town, "work", "barista")
    event(town, "work", "barista")
    event(town, "work")
    await advance(town)
    office = town.state["businesses"][1]
    assert office["sales"] == 50 and office["wages"] == 30
    assert office["balance"] == 8500 + 50 - 30 - 5
    assert office["stock"] == office["price"] == 0
    wages = (
        await town.session.scalars(select(LedgerEntry).where(LedgerEntry.reason == "work_income"))
    ).all()
    assert {(w.from_account, w.to_account) for w in wages} == {
        ("business:" + shop["id"], "agent:barista"),
        ("business:" + office["id"], "agent:customer"),
    }
    service = EconomicStateService(town.session)
    for owner in ("barista", "customer"):
        state = await service.process_work_income(town.world, owner, town.tick, town.run.id)
        assert state.cash_cents == (10010 if owner == "barista" else 10030)
    assert shop["wages"] == 10 and shop["stock"] == 12 and shop["price"] == 150
    assert shop["costs"] == 321 and shop["balance"] == 8500 - 10 - 321
    town.world.agents["customer"].location_id = "cafe"
    town.tick += 1
    event(town, "work")
    await advance(town)
    state = await service.process_work_income(town.world, "customer", town.tick, town.run.id)
    assert state.cash_cents == 10030 and shop["wages"] == 10
    await town.session.rollback()
    assert not (await town.session.scalars(select(LedgerEntry))).all()


@pytest.mark.asyncio
async def test_arrears_repaid_from_future_receipts(town):
    shop = town.business
    shop["balance"] = 5
    event(town, "work", "barista")
    event(town, "activity_started")
    await advance(town)
    assert shop["balance"] == 0 and shop["price"] == 180
    assert town.residents["barista"]["arrears"] == shop["arrears"] == 5
    town.tick += 1
    event(town, "activity_completed")
    await advance(town)
    assert town.residents["barista"]["arrears"] == shop["arrears"] == 0
    assert shop["balance"] == 145 and shop["wages"] == 10


def test_spending_and_reserving_the_last_drink(town):
    context = dict(
        current_location_type="office",
        current_location_id="office",
        current_goal="work",
        workplace_location_id="office",
        hour=10,
        minute=5,
        available_activities=[dict(activity_type="drink_coffee", target_location_ids=["cafe"])],
        cafe_offer=dict(price=150, cash=210, stock=1, location_id="cafe"),
    )
    assert _continue_day(context, None).action_type == "start_activity"
    context["cafe_offer"]["price"] = 180
    assert _continue_day(context, None).action_type == "work"
    world = town.world
    world.economic_balances["customer"] = 149
    assert purchase_error(world, "customer", "drink_coffee", "cafe") == "cafe_insufficient_cash"
    world.economic_balances["customer"] = 150
    assert purchase_error(world, "customer", "drink_coffee", "cafe") is None
    town.business["stock"] = 1
    world.agents["barista"].activity = SimpleNamespace(
        activity_type="drink_coffee", target_entity_id=None, is_active=True
    )
    assert purchase_error(world, "customer", "drink_coffee", "cafe") == "cafe_out_of_stock"


@pytest.mark.asyncio
async def test_resolver_charges_only_first_of_two_buyers_for_last_drink(town):
    from app.sim.action_resolver import ActionIntent, ActionResolver
    from app.sim.event_utils import build_event
    from app.sim.world import LocationState

    world = town.world
    world.locations["cafe"] = LocationState(id="cafe", name="Cafe", location_type="cafe")
    world.agents["customer"].location_id = "cafe"
    world.economic_balances["barista"] = 150
    town.business["stock"] = 1
    resolver = ActionResolver()

    def resolve(owner):
        return resolver.resolve(
            world,
            ActionIntent(
                agent_id=owner,
                action_type="start_activity",
                target_location_id="cafe",
                payload={"activity_type": "drink_coffee", "duration_seconds": 300},
            ),
        )

    world.economic_balances["customer"] = 149
    assert resolve("customer").reason == "cafe_insufficient_cash"
    world.economic_balances["customer"] = 10000
    started = resolve("customer")
    assert started.accepted
    assert resolve("barista").reason == "cafe_out_of_stock"
    town.events.append(
        build_event(
            town.run.id,
            town.tick,
            world.current_time.isoformat(),
            started.action_type,
            started.event_payload,
            True,
        )
    )
    await advance(town)
    await town.refresh_residents()
    assert town.residents["customer"]["cash"] == 9850
    assert town.residents["customer"]["spent"] == 0
    town.tick += 1
    interrupted = resolver.resolve(
        world, ActionIntent(agent_id="customer", action_type="interrupt_activity")
    )
    assert interrupted.accepted
    town.events.append(
        build_event(
            town.run.id,
            town.tick,
            world.current_time.isoformat(),
            interrupted.action_type,
            interrupted.event_payload,
            True,
        )
    )
    await advance(town)
    await town.refresh_residents()
    assert town.residents["customer"]["cash"] == 10000
    assert town.business["stock"] == 1 and town.business["orders"] == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", ["missing", "expired", "wrong_employer"])
async def test_no_pay_or_delivery_without_valid_employment(town, invalid):
    office = town.state["businesses"][1]
    contracts = town.state["contracts"]
    job = next(c for c in contracts if c["from_id"] == office["id"])
    if invalid == "missing":
        contracts.remove(job)
    elif invalid == "expired":
        job["due"] = town.tick - 1
    else:
        job["from_id"] = town.business["id"]
    event(town, "work")
    await advance(town)
    state = await EconomicStateService(town.session).process_work_income(
        town.world, "customer", town.tick, town.run.id
    )
    assert office["sales"] == office["wages"] == office["costs"] == 0
    assert state.cash_cents == 10000


@pytest.mark.asyncio
async def test_office_underfunded_payroll_carries_debt_and_uses_contract_rate(town):
    office = town.state["businesses"][1]
    office["balance"] = 0
    job = next(c for c in town.state["contracts"] if c["from_id"] == office["id"])
    job["amount"] = 12
    event(town, "work")
    event(town, "work")
    await advance(town)
    await advance(town)
    assert office["wages"] == office["sales"] == 50
    assert town.residents["customer"]["arrears"] == office["arrears"] == 10
    assert office["balance"] == 0
    town.tick += 1
    job["amount"] = 6
    event(town, "work")
    await advance(town)
    assert office["wages"] == 90
    assert town.residents["customer"]["arrears"] == office["arrears"] == 0
    assert office["balance"] == 5


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["active", "stored", "removed"])
async def test_terrace_serves_extra_paying_customer_only_when_open(town, status):
    town.state["projects"] = [dict(id="terrace", status=status, seats=2)]
    town.world.agents["customer"].location_id = "cafe"
    town.world.agents["guest"] = AgentState(id="guest", name="guest", location_id="cafe")
    town.residents["guest"] = dict(town.residents["customer"], id="guest")
    event(town, "work", "barista")
    await advance(town)
    await advance(town)
    shop = town.business
    assert shop["visitors"] == 2
    assert shop["served"] == (2 if status == "active" else 1)
    assert shop["outdoor_sales"] == (150 if status == "active" else 0)
    assert shop["sales"] == 150 * shop["served"]
    assert shop["stock"] == 12 - shop["served"]
    await town.refresh_residents()
    assert sum(r["spent"] for r in town.residents.values()) == shop["sales"]
    town.tick += 1
    await advance(town)
    assert shop["lost"] == (0 if status == "active" else 1)
    assert shop["wait_minutes"] == shop["lost"] * town.world.tick_minutes


@pytest.mark.asyncio
async def test_meal_clearing_uses_actual_payment_once_only_when_staffed(town):
    from app.sim.town_business import settle_meals

    await advance(town)
    await settle_meals(town, 20)
    shop = town.business
    assert shop["meal_sales"] == 0
    town.tick += 1
    event(town, "work", "barista")
    await advance(town)
    before = shop["balance"]
    service = EconomicStateService(town.session)
    for owner in ("customer", "barista"):
        await service.process_tick_consumption(
            town.world,
            owner,
            town.tick,
            town.run.id,
            daily_living_cost=2,
            food_cost=0,
            housing_cost=0,
        )
    paid = await town.refresh_residents()
    assert paid == 2 * town.world.tick_minutes
    await settle_meals(town, paid)
    await settle_meals(town, paid)
    assert shop["meal_sales"] == shop["sales"] == paid * 2 // 5
    assert shop["balance"] == before + shop["sales"] - shop["sales"] // 5
    assert town.residents["customer"]["spent"] == 200
    town.tick += 1
    event(town, "work", "barista")
    await advance(town)
    await settle_meals(town, 0)
    assert shop["meal_sales"] == paid * 2 // 5
