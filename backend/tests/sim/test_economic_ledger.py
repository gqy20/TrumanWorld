"""Tests for ledger-based transfer semantics in EconomicStateService (Economy Phase 1 M1).

Covers: seed capital entry, work income / consumption transfers, settled-amount
semantics under insufficient funds, projection-ledger consistency (conservation),
and rollback behavior inside an external transaction.
"""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.sim.action_resolver import ActionResult
from app.sim.economic_state_service import (
    DEFAULT_DAILY_LIVING_COST,
    DEFAULT_FOOD_COST,
    DEFAULT_HOUSING_COST,
    DEFAULT_WORK_INCOME,
    EconomicStateService,
)
from app.sim.persistence import PersistenceManager
from app.sim.runner import TickResult
from app.sim.world import AgentState, RestrictionState, WorldState
from app.store.models import (
    Agent,
    AgentEconomicState,
    EconomicEffectLog,
    Event,
    LedgerEntry,
    Location,
    SimulationRun,
)
from app.store.repositories import LedgerEntryRepository

RUN_ID = "run-ledger-sim"
AGENT_ID = "alice"
AGENT_ACCOUNT = f"agent:{AGENT_ID}"
SYSTEM_ACCOUNT = "system:external"


def _cents(value: float) -> int:
    return round(value * 100)


def _build_world_with_agent() -> WorldState:
    return WorldState(
        current_time=datetime(2026, 10, 6, 8, 0, 0),
        current_tick=10,
        world_effects={"run_id": RUN_ID},
        agents={
            AGENT_ID: AgentState(
                id=AGENT_ID,
                name="Alice",
                location_id="home",
                status={},
            )
        },
        locations={},
    )


async def _ledger_entries(db_session, reason: str | None = None) -> list[LedgerEntry]:
    stmt = select(LedgerEntry).where(LedgerEntry.run_id == RUN_ID)
    if reason is not None:
        stmt = stmt.where(LedgerEntry.reason == reason)
    result = await db_session.execute(stmt)
    return list(result.scalars().all())


class TestSeedCapital:
    """Creating economic state records seed capital in the ledger."""

    @pytest.mark.asyncio
    async def test_ensure_state_writes_seed_capital_entry(self, db_session):
        service = EconomicStateService(db_session)
        world = _build_world_with_agent()

        state = await service.ensure_economic_state(world, AGENT_ID, tick_no=0, run_id=RUN_ID)

        entries = await _ledger_entries(db_session, reason="seed_capital")
        assert len(entries) == 1
        entry = entries[0]
        assert entry.from_account == SYSTEM_ACCOUNT
        assert entry.to_account == AGENT_ACCOUNT
        assert entry.amount_cents == _cents(100.0)
        assert state.cash_cents == _cents(100.0)

    @pytest.mark.asyncio
    async def test_ensure_state_is_idempotent_for_seed(self, db_session):
        service = EconomicStateService(db_session)
        world = _build_world_with_agent()

        await service.ensure_economic_state(world, AGENT_ID, tick_no=0, run_id=RUN_ID)
        await service.ensure_economic_state(world, AGENT_ID, tick_no=1, run_id=RUN_ID)

        entries = await _ledger_entries(db_session, reason="seed_capital")
        assert len(entries) == 1


class TestTransferSemantics:
    """Cash movements are ledger transfers, not unilateral mutations."""

    @pytest.mark.asyncio
    async def test_work_income_transfers_from_external(self, db_session):
        service = EconomicStateService(db_session)
        world = _build_world_with_agent()
        await service.ensure_economic_state(world, AGENT_ID, tick_no=0, run_id=RUN_ID)

        state = await service.process_work_income(world, AGENT_ID, tick_no=1, run_id=RUN_ID)

        entries = await _ledger_entries(db_session, reason="work_income")
        assert len(entries) == 1
        entry = entries[0]
        assert entry.from_account == SYSTEM_ACCOUNT
        assert entry.to_account == AGENT_ACCOUNT
        assert entry.amount_cents == _cents(DEFAULT_WORK_INCOME)
        assert entry.tick_no == 1
        assert state.cash_cents == _cents(100.0) + _cents(DEFAULT_WORK_INCOME)

    @pytest.mark.asyncio
    async def test_consumption_transfers_to_external(self, db_session):
        service = EconomicStateService(db_session)
        world = _build_world_with_agent()
        await service.ensure_economic_state(world, AGENT_ID, tick_no=0, run_id=RUN_ID)

        await service.process_tick_consumption(world, AGENT_ID, tick_no=1, run_id=RUN_ID)

        total_cost = DEFAULT_DAILY_LIVING_COST + DEFAULT_HOUSING_COST + DEFAULT_FOOD_COST
        entries = await _ledger_entries(db_session, reason="living_cost")
        assert len(entries) == 1
        entry = entries[0]
        assert entry.from_account == AGENT_ACCOUNT
        assert entry.to_account == SYSTEM_ACCOUNT
        assert entry.amount_cents == _cents(total_cost)

    @pytest.mark.asyncio
    async def test_work_ban_produces_no_transfer(self, db_session):
        service = EconomicStateService(db_session)
        world = _build_world_with_agent()
        await service.ensure_economic_state(world, AGENT_ID, tick_no=0, run_id=RUN_ID)
        world.add_restriction(
            AGENT_ID,
            RestrictionState(
                id="ban-1",
                restriction_type="work_ban",
                scope_type="action",
                scope_value="work",
                start_tick=0,
                end_tick=50,
                reason="block",
            ),
        )

        await service.process_work_income(world, AGENT_ID, tick_no=1, run_id=RUN_ID)

        entries = await _ledger_entries(db_session, reason="work_income")
        assert entries == []

    @pytest.mark.asyncio
    async def test_insufficient_funds_settles_partial_amount(self, db_session):
        """Ledger records the settled amount, never more than the payer holds."""
        service = EconomicStateService(db_session)
        world = _build_world_with_agent()
        await service.ensure_economic_state(world, AGENT_ID, tick_no=0, run_id=RUN_ID)

        # Drain cash below one tick's consumption cost.
        state = (
            (
                await db_session.execute(
                    select(AgentEconomicState).where(AgentEconomicState.agent_id == AGENT_ID)
                )
            )
            .scalars()
            .first()
        )
        state.cash_cents = _cents(2.0)
        await db_session.flush()

        result = await service.process_tick_consumption(world, AGENT_ID, tick_no=1, run_id=RUN_ID)

        entries = await _ledger_entries(db_session, reason="living_cost")
        assert len(entries) == 1
        assert entries[0].amount_cents == _cents(2.0)
        assert result.cash_cents == 0

    @pytest.mark.asyncio
    async def test_zero_balance_consumption_writes_no_entry(self, db_session):
        service = EconomicStateService(db_session)
        world = _build_world_with_agent()
        await service.ensure_economic_state(world, AGENT_ID, tick_no=0, run_id=RUN_ID)

        state = (
            (
                await db_session.execute(
                    select(AgentEconomicState).where(AgentEconomicState.agent_id == AGENT_ID)
                )
            )
            .scalars()
            .first()
        )
        state.cash_cents = 0
        await db_session.flush()

        await service.process_tick_consumption(world, AGENT_ID, tick_no=1, run_id=RUN_ID)

        entries = await _ledger_entries(db_session, reason="living_cost")
        assert entries == []


class TestConservation:
    """Projection equals seed plus ledger net; entries net to zero per tick."""

    @pytest.mark.asyncio
    async def test_projection_matches_ledger_net(self, db_session):
        service = EconomicStateService(db_session)
        ledger_repo = LedgerEntryRepository(db_session)
        world = _build_world_with_agent()
        await service.ensure_economic_state(world, AGENT_ID, tick_no=0, run_id=RUN_ID)
        await service.process_work_income(world, AGENT_ID, tick_no=1, run_id=RUN_ID)
        await service.process_tick_consumption(world, AGENT_ID, tick_no=1, run_id=RUN_ID)

        state = (
            (
                await db_session.execute(
                    select(AgentEconomicState).where(AgentEconomicState.agent_id == AGENT_ID)
                )
            )
            .scalars()
            .first()
        )
        net = await ledger_repo.net_for_account(RUN_ID, AGENT_ACCOUNT)

        assert state.cash_cents == net

    @pytest.mark.asyncio
    async def test_all_accounts_net_to_zero(self, db_session):
        """Double-entry invariant: system external net is the mirror of agent nets."""
        service = EconomicStateService(db_session)
        ledger_repo = LedgerEntryRepository(db_session)
        world = _build_world_with_agent()
        await service.ensure_economic_state(world, AGENT_ID, tick_no=0, run_id=RUN_ID)
        await service.process_work_income(world, AGENT_ID, tick_no=1, run_id=RUN_ID)
        await service.process_tick_consumption(world, AGENT_ID, tick_no=1, run_id=RUN_ID)

        agent_net = await ledger_repo.net_for_account(RUN_ID, AGENT_ACCOUNT)
        system_net = await ledger_repo.net_for_account(RUN_ID, SYSTEM_ACCOUNT)

        assert agent_net + system_net == 0

    @pytest.mark.asyncio
    async def test_effect_log_still_written_for_compat(self, db_session):
        """EconomicEffectLog remains a read-compat projection of cash effects."""
        service = EconomicStateService(db_session)
        world = _build_world_with_agent()
        await service.ensure_economic_state(world, AGENT_ID, tick_no=0, run_id=RUN_ID)
        await service.process_work_income(world, AGENT_ID, tick_no=1, run_id=RUN_ID)

        logs = (
            (
                await db_session.execute(
                    select(EconomicEffectLog).where(EconomicEffectLog.run_id == RUN_ID)
                )
            )
            .scalars()
            .all()
        )

        assert any(log.effect_type == "daily_work_income" for log in logs)


class TestLedgerRollback:
    """Ledger writes ride the caller transaction and roll back with it."""

    @pytest.mark.asyncio
    async def test_rollback_discards_ledger_and_projection(self, db_session):
        service = EconomicStateService(db_session)
        world = _build_world_with_agent()
        await service.ensure_economic_state(world, AGENT_ID, tick_no=0, run_id=RUN_ID)
        await db_session.commit()

        await service.process_work_income(world, AGENT_ID, tick_no=1, run_id=RUN_ID)
        await db_session.rollback()

        entries = await _ledger_entries(db_session, reason="work_income")
        state = (
            (
                await db_session.execute(
                    select(AgentEconomicState).where(AgentEconomicState.agent_id == AGENT_ID)
                )
            )
            .scalars()
            .first()
        )
        assert entries == []
        assert state.cash_cents == _cents(100.0)


class TestLedgerTickChainRollback:
    """Ledger writes join the tick persistence transaction (P0 admission rule)."""

    @pytest.mark.asyncio
    async def test_memory_failure_rolls_back_ledger_and_economic_state(self, db_session):
        run = SimulationRun(
            id="run-ledger-chain",
            name="ledger-chain",
            status="running",
            current_tick=0,
            tick_minutes=5,
        )
        home = Location(
            id="loc-ledger-chain",
            run_id=run.id,
            name="Home",
            location_type="home",
            capacity=2,
        )
        alice = Agent(
            id="alice-ledger-chain",
            run_id=run.id,
            name="Alice",
            occupation="barista",
            home_location_id=home.id,
            current_location_id=home.id,
            personality={},
            profile={},
            status={},
            current_plan={},
        )
        db_session.add_all([run, home, alice])
        await db_session.commit()

        world = WorldState(
            current_time=datetime(2026, 10, 6, 8, 0, tzinfo=UTC),
            current_tick=1,
            world_effects={"run_id": run.id},
            agents={
                alice.id: AgentState(
                    id=alice.id,
                    name="Alice",
                    location_id=home.id,
                    status={},
                )
            },
            locations={},
        )
        result = TickResult(
            tick_no=1,
            world_time=datetime(2026, 10, 6, 8, 5, tzinfo=UTC).isoformat(),
            tick_delta=1,
            accepted=[
                ActionResult(
                    accepted=True,
                    action_type="work",
                    reason="accepted",
                    event_payload={"agent_id": alice.id, "location_id": home.id},
                )
            ],
            rejected=[],
        )

        manager = PersistenceManager(db_session)

        async def fail_memories(*_args, **_kwargs):
            raise RuntimeError("memory write failed")

        manager.persist_tick_memories = fail_memories

        run_id = run.id
        with pytest.raises(RuntimeError, match="memory write failed"):
            await manager.persist_tick_results(run_id, result, world, new_tick=1)
        await db_session.rollback()

        entries = (
            (await db_session.execute(select(LedgerEntry).where(LedgerEntry.run_id == run_id)))
            .scalars()
            .all()
        )
        events = (
            (await db_session.execute(select(Event).where(Event.run_id == run_id))).scalars().all()
        )
        econ_states = (
            (
                await db_session.execute(
                    select(AgentEconomicState).where(AgentEconomicState.run_id == run_id)
                )
            )
            .scalars()
            .all()
        )
        assert entries == []
        assert events == []
        assert econ_states == []
