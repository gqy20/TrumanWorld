from __future__ import annotations
# ruff: noqa: F403,F405

from app.store.repository_modules._common import *


class AgentEconomicStateRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def upsert(
        self,
        run_id: str,
        agent_id: str,
        cash: float | None = None,
        employment_status: str | None = None,
        food_security: float | None = None,
        housing_security: float | None = None,
        work_restriction_until_tick: int | None = None,
        last_income_tick: int | None = None,
    ) -> AgentEconomicState:
        """Create or update economic state for an agent."""
        state = await self.put(
            run_id=run_id,
            agent_id=agent_id,
            cash=cash,
            employment_status=employment_status,
            food_security=food_security,
            housing_security=housing_security,
            work_restriction_until_tick=work_restriction_until_tick,
            last_income_tick=last_income_tick,
        )
        await self.session.commit()
        await self.session.refresh(state)
        return state

    async def put(
        self,
        run_id: str,
        agent_id: str,
        cash: float | None = None,
        employment_status: str | None = None,
        food_security: float | None = None,
        housing_security: float | None = None,
        work_restriction_until_tick: int | None = None,
        last_income_tick: int | None = None,
    ) -> AgentEconomicState:
        """Create or update economic state without committing."""
        stmt = select(AgentEconomicState).where(
            AgentEconomicState.run_id == run_id,
            AgentEconomicState.agent_id == agent_id,
        )
        result = await self.session.execute(stmt)
        state = result.scalars().first()

        if state is None:
            state = AgentEconomicState(
                id=str(uuid4()),
                run_id=run_id,
                agent_id=agent_id,
                cash=cash if cash is not None else 100.0,
                employment_status=employment_status if employment_status else "stable",
                food_security=food_security if food_security is not None else 1.0,
                housing_security=housing_security if housing_security is not None else 1.0,
            )
            self.session.add(state)
        else:
            if cash is not None:
                state.cash = cash
            if employment_status is not None:
                state.employment_status = employment_status
            if food_security is not None:
                state.food_security = food_security
            if housing_security is not None:
                state.housing_security = housing_security
            if work_restriction_until_tick is not None:
                state.work_restriction_until_tick = work_restriction_until_tick
            if last_income_tick is not None:
                state.last_income_tick = last_income_tick

        await self.session.flush()
        await self.session.refresh(state)
        return state

    async def get_for_agent(
        self,
        run_id: str,
        agent_id: str,
    ) -> AgentEconomicState | None:
        stmt = select(AgentEconomicState).where(
            AgentEconomicState.run_id == run_id,
            AgentEconomicState.agent_id == agent_id,
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def list_for_run(self, run_id: str) -> Sequence[AgentEconomicState]:
        """Batch-load economic states for one run (needs-layer decay modulation)."""
        stmt = select(AgentEconomicState).where(AgentEconomicState.run_id == run_id)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def add_cash(
        self,
        run_id: str,
        agent_id: str,
        amount: float,
    ) -> AgentEconomicState | None:
        state = await self.add_cash_no_commit(run_id, agent_id, amount)
        if state is None:
            return None
        await self.session.commit()
        await self.session.refresh(state)
        return state

    async def add_cash_no_commit(
        self,
        run_id: str,
        agent_id: str,
        amount: float,
    ) -> AgentEconomicState | None:
        state = await self.get_for_agent(run_id, agent_id)
        if state is None:
            return None
        state.cash = max(0.0, (state.cash or 0.0) + amount)
        await self.session.flush()
        await self.session.refresh(state)
        return state

    async def deduct_cash(
        self,
        run_id: str,
        agent_id: str,
        amount: float,
    ) -> AgentEconomicState | None:
        state = await self.deduct_cash_no_commit(run_id, agent_id, amount)
        if state is None:
            return None
        await self.session.commit()
        await self.session.refresh(state)
        return state

    async def deduct_cash_no_commit(
        self,
        run_id: str,
        agent_id: str,
        amount: float,
    ) -> AgentEconomicState | None:
        state = await self.get_for_agent(run_id, agent_id)
        if state is None:
            return None
        state.cash = max(0.0, (state.cash or 0.0) - amount)
        await self.session.flush()
        await self.session.refresh(state)
        return state

    async def update_food_security(
        self,
        run_id: str,
        agent_id: str,
        delta: float,
    ) -> AgentEconomicState | None:
        state = await self.update_food_security_no_commit(run_id, agent_id, delta)
        if state is None:
            return None
        await self.session.commit()
        await self.session.refresh(state)
        return state

    async def update_food_security_no_commit(
        self,
        run_id: str,
        agent_id: str,
        delta: float,
    ) -> AgentEconomicState | None:
        state = await self.get_for_agent(run_id, agent_id)
        if state is None:
            return None
        state.food_security = max(0.0, min(1.0, state.food_security + delta))
        await self.session.flush()
        await self.session.refresh(state)
        return state

    async def update_employment_status(
        self,
        run_id: str,
        agent_id: str,
        new_status: str,
    ) -> AgentEconomicState | None:
        state = await self.update_employment_status_no_commit(run_id, agent_id, new_status)
        if state is None:
            return None
        await self.session.commit()
        await self.session.refresh(state)
        return state

    async def update_employment_status_no_commit(
        self,
        run_id: str,
        agent_id: str,
        new_status: str,
    ) -> AgentEconomicState | None:
        state = await self.get_for_agent(run_id, agent_id)
        if state is None:
            return None
        state.employment_status = new_status
        await self.session.flush()
        await self.session.refresh(state)
        return state

    async def set_work_restriction(
        self,
        run_id: str,
        agent_id: str,
        until_tick: int,
    ) -> AgentEconomicState | None:
        state = await self.set_work_restriction_no_commit(run_id, agent_id, until_tick)
        if state is None:
            return None
        await self.session.commit()
        await self.session.refresh(state)
        return state

    async def set_work_restriction_no_commit(
        self,
        run_id: str,
        agent_id: str,
        until_tick: int,
    ) -> AgentEconomicState | None:
        state = await self.get_for_agent(run_id, agent_id)
        if state is None:
            return None
        state.work_restriction_until_tick = until_tick
        await self.session.flush()
        await self.session.refresh(state)
        return state


class EconomicEffectLogRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        run_id: str,
        agent_id: str,
        tick_no: int,
        effect_type: str,
        cash_delta: float = 0.0,
        food_security_delta: float = 0.0,
        housing_security_delta: float = 0.0,
        employment_status_before: str | None = None,
        employment_status_after: str | None = None,
        reason: str | None = None,
        case_id: str | None = None,
    ) -> EconomicEffectLog:
        log = await self.add(
            run_id=run_id,
            agent_id=agent_id,
            tick_no=tick_no,
            effect_type=effect_type,
            cash_delta=cash_delta,
            food_security_delta=food_security_delta,
            housing_security_delta=housing_security_delta,
            employment_status_before=employment_status_before,
            employment_status_after=employment_status_after,
            reason=reason,
            case_id=case_id,
        )
        await self.session.commit()
        await self.session.refresh(log)
        return log

    async def add(
        self,
        run_id: str,
        agent_id: str,
        tick_no: int,
        effect_type: str,
        cash_delta: float = 0.0,
        food_security_delta: float = 0.0,
        housing_security_delta: float = 0.0,
        employment_status_before: str | None = None,
        employment_status_after: str | None = None,
        reason: str | None = None,
        case_id: str | None = None,
    ) -> EconomicEffectLog:
        log = EconomicEffectLog(
            id=str(uuid4()),
            run_id=run_id,
            agent_id=agent_id,
            case_id=case_id,
            tick_no=tick_no,
            effect_type=effect_type,
            cash_delta=cash_delta,
            food_security_delta=food_security_delta,
            housing_security_delta=housing_security_delta,
            employment_status_before=employment_status_before,
            employment_status_after=employment_status_after,
            reason=reason,
        )
        self.session.add(log)
        await self.session.flush()
        await self.session.refresh(log)
        return log

    async def list_for_agent(
        self,
        run_id: str,
        agent_id: str,
        limit: int = 50,
        effect_type: str | None = None,
    ) -> Sequence[EconomicEffectLog]:
        stmt = select(EconomicEffectLog).where(
            EconomicEffectLog.run_id == run_id,
            EconomicEffectLog.agent_id == agent_id,
        )
        if effect_type:
            stmt = stmt.where(EconomicEffectLog.effect_type == effect_type)
        stmt = stmt.order_by(EconomicEffectLog.tick_no.desc()).limit(limit)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_for_run(
        self,
        run_id: str,
        limit: int = 100,
    ) -> Sequence[EconomicEffectLog]:
        stmt = (
            select(EconomicEffectLog)
            .where(EconomicEffectLog.run_id == run_id)
            .order_by(EconomicEffectLog.tick_no.desc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_recent_logs(
        self,
        run_id: str,
        agent_id: str,
        limit: int = 10,
    ) -> Sequence[EconomicEffectLog]:
        return await self.list_for_agent(run_id, agent_id, limit=limit)


class LedgerEntryRepository:
    """Append-only ledger of fund movements between accounts (Economy M1).

    Accounts are keyed ``agent:<id>`` / ``business:<id>`` / ``system:external``;
    ``amount_cents`` is always positive with direction expressed by from/to.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_no_commit(
        self,
        *,
        run_id: str,
        tick_no: int,
        from_account: str,
        to_account: str,
        amount_cents: int,
        reason: str,
        ref_type: str | None = None,
        ref_id: str | None = None,
    ) -> LedgerEntry:
        if amount_cents <= 0:
            raise ValueError("ledger amount_cents must be positive")
        entry = LedgerEntry(
            id=str(uuid4()),
            run_id=run_id,
            tick_no=tick_no,
            from_account=from_account,
            to_account=to_account,
            amount_cents=amount_cents,
            reason=reason,
            ref_type=ref_type,
            ref_id=ref_id,
        )
        self.session.add(entry)
        await self.session.flush()
        await self.session.refresh(entry)
        return entry

    async def add(self, **kwargs: Any) -> LedgerEntry:
        entry = await self.add_no_commit(**kwargs)
        await self.session.commit()
        await self.session.refresh(entry)
        return entry

    async def list_for_run(
        self,
        run_id: str,
        tick_no: int | None = None,
        limit: int = 500,
    ) -> Sequence[LedgerEntry]:
        stmt = select(LedgerEntry).where(LedgerEntry.run_id == run_id)
        if tick_no is not None:
            stmt = stmt.where(LedgerEntry.tick_no == tick_no)
        stmt = stmt.order_by(LedgerEntry.tick_no.asc(), LedgerEntry.created_at.asc()).limit(limit)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_for_account(
        self,
        run_id: str,
        account: str,
        limit: int = 200,
    ) -> Sequence[LedgerEntry]:
        stmt = (
            select(LedgerEntry)
            .where(
                LedgerEntry.run_id == run_id,
                or_(
                    LedgerEntry.from_account == account,
                    LedgerEntry.to_account == account,
                ),
            )
            .order_by(LedgerEntry.tick_no.asc(), LedgerEntry.created_at.asc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def net_for_account(self, run_id: str, account: str) -> int:
        """Inflows minus outflows for one account, in cents."""
        inflow = func.coalesce(
            func.sum(case((LedgerEntry.to_account == account, LedgerEntry.amount_cents), else_=0)),
            0,
        )
        outflow = func.coalesce(
            func.sum(
                case((LedgerEntry.from_account == account, LedgerEntry.amount_cents), else_=0)
            ),
            0,
        )
        stmt = select(inflow - outflow).where(LedgerEntry.run_id == run_id)
        result = await self.session.execute(stmt)
        return int(result.scalar_one())
