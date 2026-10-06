"""Tests for LedgerEntry model and repository (Economy Phase 1 M1)."""

import pytest
import pytest_asyncio

from app.store.models import Agent, SimulationRun
from app.store.repositories import LedgerEntryRepository


@pytest.fixture
def ledger_repo(db_session):
    return LedgerEntryRepository(db_session)


@pytest_asyncio.fixture
async def sample_run(db_session):
    run = SimulationRun(
        id="run-ledger-1",
        name="Ledger Run",
        status="running",
        current_tick=0,
    )
    db_session.add(run)
    await db_session.commit()
    return run


@pytest_asyncio.fixture
async def sample_agent(db_session, sample_run):
    agent = Agent(
        id="agent-ledger-1",
        run_id=sample_run.id,
        name="Alice",
        occupation="barista",
    )
    db_session.add(agent)
    await db_session.commit()
    return agent


class TestLedgerEntryRepository:
    """Ledger entries are append-only double-entry records."""

    @pytest.mark.asyncio
    async def test_add_entry_minimal(self, db_session, ledger_repo, sample_run):
        entry = await ledger_repo.add_no_commit(
            run_id=sample_run.id,
            tick_no=1,
            from_account="system:external",
            to_account="agent:agent-ledger-1",
            amount_cents=1000,
            reason="work_income",
        )

        assert entry.id
        assert entry.amount_cents == 1000
        assert entry.from_account == "system:external"
        assert entry.to_account == "agent:agent-ledger-1"
        assert entry.reason == "work_income"
        assert entry.ref_type is None
        assert entry.ref_id is None

    @pytest.mark.asyncio
    async def test_add_rejects_non_positive_amount(self, db_session, ledger_repo, sample_run):
        with pytest.raises(ValueError, match="positive"):
            await ledger_repo.add_no_commit(
                run_id=sample_run.id,
                tick_no=1,
                from_account="system:external",
                to_account="agent:agent-ledger-1",
                amount_cents=0,
                reason="work_income",
            )

    @pytest.mark.asyncio
    async def test_list_for_run_filters_by_tick(
        self, db_session, ledger_repo, sample_run, sample_agent
    ):
        for tick in (1, 1, 2):
            await ledger_repo.add_no_commit(
                run_id=sample_run.id,
                tick_no=tick,
                from_account="system:external",
                to_account=f"agent:{sample_agent.id}",
                amount_cents=100,
                reason="work_income",
            )
        await db_session.commit()

        all_entries = await ledger_repo.list_for_run(sample_run.id)
        tick_entries = await ledger_repo.list_for_run(sample_run.id, tick_no=1)

        assert len(all_entries) == 3
        assert len(tick_entries) == 2
        assert all(entry.tick_no == 1 for entry in tick_entries)

    @pytest.mark.asyncio
    async def test_list_for_account_matches_both_directions(
        self, db_session, ledger_repo, sample_run, sample_agent
    ):
        account = f"agent:{sample_agent.id}"
        await ledger_repo.add_no_commit(
            run_id=sample_run.id,
            tick_no=1,
            from_account="system:external",
            to_account=account,
            amount_cents=1000,
            reason="work_income",
        )
        await ledger_repo.add_no_commit(
            run_id=sample_run.id,
            tick_no=2,
            from_account=account,
            to_account="system:external",
            amount_cents=400,
            reason="living_cost",
        )
        await ledger_repo.add_no_commit(
            run_id=sample_run.id,
            tick_no=3,
            from_account="system:external",
            to_account="agent:other-agent",
            amount_cents=700,
            reason="work_income",
        )
        await db_session.commit()

        entries = await ledger_repo.list_for_account(sample_run.id, account)

        assert len(entries) == 2

    @pytest.mark.asyncio
    async def test_net_for_account_is_inflows_minus_outflows(
        self, db_session, ledger_repo, sample_run, sample_agent
    ):
        account = f"agent:{sample_agent.id}"
        await ledger_repo.add_no_commit(
            run_id=sample_run.id,
            tick_no=1,
            from_account="system:external",
            to_account=account,
            amount_cents=10000,
            reason="seed_capital",
        )
        await ledger_repo.add_no_commit(
            run_id=sample_run.id,
            tick_no=2,
            from_account=account,
            to_account="system:external",
            amount_cents=350,
            reason="living_cost",
        )
        await db_session.commit()

        net = await ledger_repo.net_for_account(sample_run.id, account)
        system_net = await ledger_repo.net_for_account(sample_run.id, "system:external")

        assert net == 9650
        assert system_net == -9650

    @pytest.mark.asyncio
    async def test_net_for_unknown_account_is_zero(self, db_session, ledger_repo, sample_run):
        net = await ledger_repo.net_for_account(sample_run.id, "agent:nobody")

        assert net == 0
