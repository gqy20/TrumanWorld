from copy import deepcopy
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.sim import town_org as org
from app.sim.economic_state_service import EconomicStateService
from app.sim.town import TownTick, seed_town
from app.sim.world import WorldState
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
    world = WorldState(current_time=datetime(2026, 10, 6, 8, tzinfo=UTC))
    for a in agents:
        await EconomicStateService(db_session).ensure_economic_state(world, a.id, 0, run.id)
    return TownTick(
        db_session, run, 1, agents, [], world, deepcopy(run.metadata_json["town_society"])
    )


async def entries(ctx):
    return (
        await ctx.session.scalars(
            select(LedgerEntry).where(LedgerEntry.ref_type.in_(["contract", "organization"]))
        )
    ).all()


async def test_consent_and_available_funds_are_required(ctx):
    for args in [("a", "a", 1, 3), ("a", "outside", 1, 3), ("a", "b", True, 3), ("a", "b", 1, 1)]:
        with pytest.raises(ValueError):
            org.propose(ctx, *args)
    loan = org.propose(ctx, "a", "b", 500, 3)
    assert org.propose(ctx, "a", "b", 500, 3) == loan
    with pytest.raises(ValueError):
        await org.respond(ctx, loan["id"], "a", True)
    await org.respond(ctx, loan["id"], "b", False)
    await org.respond(ctx, loan["id"], "b", True)
    assert loan["status"] == "rejected"
    unbacked = org.propose(ctx, "a", "b", 10001, 3)
    await org.respond(ctx, unbacked["id"], "b", True)
    assert unbacked["status"] == "rejected"
    assert not await entries(ctx)


async def test_exit_preserves_debt_and_late_payment_charges_once(ctx):
    group = org.found(ctx, "a")
    org.join(ctx, group["id"], "b")
    loan = org.propose(ctx, "a", "b", 501, 3)
    await org.respond(ctx, loan["id"], "b", True)
    await org.respond(ctx, loan["id"], "b", True)
    org.leave(ctx, group["id"], "b")
    assert await org._cash(ctx, "b") == 10501
    with pytest.raises(ValueError):
        await org.settle(ctx, loan["id"], "a")
    econ = EconomicStateService(ctx.session)
    await econ.transfer_funds(
        run_id=ctx.run.id,
        tick_no=2,
        from_account="agent:b",
        to_account="system:external",
        amount_cents=10500,
        reason="consumption",
    )
    ctx.tick = 2
    await org.settle(ctx, loan["id"], "b")
    assert loan["status"] == "active"
    ctx.tick = 3
    await org.advance(ctx)
    assert loan["status"] == "breached" and loan["compensation"] == 0
    assert await org._cash(ctx, "b") == 1
    ctx.tick = 4
    await econ.process_work_income(ctx.world, "b", 4, ctx.run.id)
    await org.advance(ctx)
    await org.settle(ctx, loan["id"], "b")
    assert loan["status"] == "compensated" and loan["compensation"] == 51
    assert await org._cash(ctx, "a") == 10051
    rows = await entries(ctx)
    assert len(rows) == 3
    assert {r.reason: r.amount_cents for r in rows} == {
        "loan_principal": 501,
        "loan_repayment": 501,
        "loan_compensation": 51,
    }
    assert all(r.ref_id == loan["id"] for r in rows)


async def test_only_leader_can_allocate_to_another_member(ctx):
    group = org.found(ctx, "a")
    key = group["id"]
    org.join(ctx, key, "b")
    org.join(ctx, key, "b")
    assert len(group["members"]) == 2
    with pytest.raises(ValueError):
        org.join(ctx, key, "outside")
    with pytest.raises(ValueError):
        await org.contribute(ctx, key, "a", 10001)
    await org.contribute(ctx, key, "a", 200)
    for args in [("b", "a", 1), ("a", "a", 1), ("a", "c", 1), ("a", "b", 201)]:
        with pytest.raises(ValueError):
            await org.grant(ctx, key, *args)
    org.leave(ctx, key, "a")
    assert group["members"] == [dict(id="b", role="负责人")]
    with pytest.raises(ValueError):
        org.leave(ctx, key, "b")
    org.join(ctx, key, "c")
    with pytest.raises(ValueError):
        await org.grant(ctx, key, "a", "c", 200)
    await org.grant(ctx, key, "b", "c", 200)
    assert group["balance"] == 0
    assert await org._cash(ctx, "a") == 9800
    assert await org._cash(ctx, "c") == 10200
    assert len(await entries(ctx)) == 2


async def test_net_income_gap_creates_and_settles_one_loan(ctx):
    econ = EconomicStateService(ctx.session)
    await org.advance(ctx)
    assert ctx.events == []
    ctx.tick = 2
    await econ.process_work_income(ctx.world, "a", 2, ctx.run.id)
    await econ.process_tick_consumption(ctx.world, "b", 2, ctx.run.id)
    await ctx.refresh_residents()
    assert ctx.residents["a"]["income"] > 0 and ctx.residents["b"]["spent"] > 0
    await org.advance(ctx)
    await org.advance(ctx)
    (loan,) = ctx.state["contracts"]
    (group,) = ctx.state["organizations"]
    assert loan["from_id"] == "a" and loan["to_id"] == "b"
    assert group["balance"] > 0
    ctx.tick = 3
    await org.advance(ctx)
    assert loan["status"] == "active"
    ctx.tick = loan["due"]
    await org.advance(ctx)
    await org.advance(ctx)
    assert loan["status"] == "fulfilled"
    assert [e.payload["action"] for e in ctx.events] == [
        "founded",
        "joined",
        "contributed",
        "proposed",
        "active",
        "fulfilled",
    ]
    assert len(await entries(ctx)) == 3


async def test_rollback_reverts_loan_and_fund_transfers(ctx):
    await ctx.session.commit()
    async with ctx.session.begin():
        group = org.found(ctx, "a")
        await org.contribute(ctx, group["id"], "a", 50)
        loan = org.propose(ctx, "a", "b", 101, 3)
        await org.respond(ctx, loan["id"], "b", True)
        assert len(await entries(ctx)) == 2
        await ctx.session.rollback()
    await ctx.session.refresh(ctx.run)
    assert not await entries(ctx)
    assert await org._cash(ctx, "a") == 10000
    assert await org._cash(ctx, "b") == 10000


async def test_matching_commitment_needs_two_members_and_survives_departure(ctx):
    group = org.found(ctx, "a")
    key = group["id"]
    with pytest.raises(ValueError):
        org.propose(ctx, "a", "b", 100, 3, org_id=key)
    org.join(ctx, key, "b")
    deal = org.propose(ctx, "a", "b", 100, 3, org_id=key)
    org.leave(ctx, key, "b")
    await org.respond(ctx, deal["id"], "b", True)
    assert group["balance"] == 0 and deal["status"] == "rejected"
    org.join(ctx, key, "b")
    deal = org.propose(ctx, "a", "b", 100, 3, org_id=key)
    await org.respond(ctx, deal["id"], "b", True)
    assert group["balance"] == 100
    org.leave(ctx, key, "b")
    ctx.tick = 3
    await org.advance(ctx)
    assert group["balance"] == 200 and deal["status"] == "fulfilled"
    assert await org._cash(ctx, "b") == 9900
    rows = await entries(ctx)
    assert len(rows) == 2
    assert all(r.ref_id == deal["id"] and r.to_account == "organization:" + key for r in rows)


async def test_control_exercises_real_default_and_matching_funds(ctx):
    from scripts.town_control import control

    for tick in range(1, 25):
        ctx.tick = tick
        await org.advance(ctx)
        await control(ctx)
        await control(ctx)
        if tick == 4:
            assert ctx.state["contracts"][0]["status"] == "breached"
    loan, match = ctx.state["contracts"]
    assert loan["status"] == "compensated" and loan["compensation"] == 200
    assert match["kind"] == "cooperation" and match["status"] == "fulfilled"
    assert len(await entries(ctx)) == 7
    balance = ctx.state["organizations"][0]["balance"]
    cash = [await org._cash(ctx, person) for person in ctx.residents]
    assert sum(cash) + balance == 30000


async def test_personal_choice_can_block_lending_and_membership(ctx):
    econ = EconomicStateService(ctx.session)
    await econ.process_work_income(ctx.world, "a", 1, ctx.run.id)
    await econ.process_tick_consumption(ctx.world, "b", 1, ctx.run.id)
    await ctx.refresh_residents()
    ctx.agents[0].personality = {"agreeableness": 0.1}
    await org.advance(ctx)
    assert not ctx.events
    ctx.tick = 2
    ctx.world.relationship_contexts = {"a": {"b": {"trust": 0.9}}, "b": {"a": {"trust": -0.3}}}
    await org.advance(ctx)
    assert [e.payload["action"] for e in ctx.events] == ["founded", "declined"]
    assert not ctx.state["contracts"] and not await entries(ctx)
    assert not any("trust" in e.payload for e in ctx.events)


async def test_repeat_aid_and_cooperation_respect_cooldown_and_employment(ctx):
    econ = EconomicStateService(ctx.session)
    employment = dict(
        id="work",
        kind="employment",
        from_id=ctx.business["id"],
        to_id="b",
        due=2,
        status="active",
        amount=20,
    )
    ctx.state["contracts"].append(employment)
    with pytest.raises(ValueError):
        await org.settle(ctx, "work", "b")
    await econ.process_work_income(ctx.world, "a", 1, ctx.run.id)
    await econ.process_tick_consumption(ctx.world, "b", 1, ctx.run.id)
    await ctx.refresh_residents()
    await org.advance(ctx)
    assert ctx.state["contracts"][-1]["kind"] == "loan"
    for tick in range(2, 7 * 24 * 12 + 1):
        ctx.tick = tick
        if tick == 12:
            await econ.process_work_income(ctx.world, "a", tick, ctx.run.id)
            await econ.process_work_income(ctx.world, "c", tick, ctx.run.id)
            await ctx.refresh_residents()
        if tick == 90:
            await econ.process_tick_consumption(ctx.world, "b", tick, ctx.run.id)
            await ctx.refresh_residents()
        if tick == 200:
            ctx.world.relationship_contexts = {"b": {"a": {"trust": -0.4}}}
        await org.advance(ctx)
    assert employment["status"] == "active"
    deals = ctx.state["contracts"][1:]
    assert [d["kind"] for d in deals] == ["loan", "cooperation", "loan"]
    assert all(d["status"] == "fulfilled" for d in deals)
    assert [e.tick_no for e in ctx.events if e.payload["action"] == "proposed"] == [1, 73, 145]
    (group,) = ctx.state["organizations"]
    assert {m["id"] for m in group["members"]} == {"a", "c"}
    assert [e.actor_agent_id for e in ctx.events if e.payload["action"] == "left"] == ["b"]
    rows = await entries(ctx)
    assert group["balance"] == sum(
        r.amount_cents for r in rows if r.to_account == "organization:" + group["id"]
    )
    assert len(ctx.events) < 25


async def test_breach_does_not_freeze_other_applicants(ctx):
    debt = org.propose(ctx, "a", "b", 100, 2)
    await org.respond(ctx, debt["id"], "b", True)
    econ = EconomicStateService(ctx.session)
    await econ.transfer_funds(
        run_id=ctx.run.id,
        tick_no=1,
        from_account="agent:b",
        to_account="system:external",
        amount_cents=10100,
        reason="consumption",
    )
    ctx.tick = 2
    await econ.process_work_income(ctx.world, "a", 2, ctx.run.id)
    await econ.process_tick_consumption(ctx.world, "c", 2, ctx.run.id)
    await ctx.refresh_residents()
    await org.advance(ctx)
    assert debt["status"] == "breached"
    assert ctx.state["contracts"][-1]["to_id"] == "c"
    assert ctx.state["contracts"][-1]["status"] == "proposed"
