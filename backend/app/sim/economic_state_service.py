"""Economic state service - handles agent economic state updates.

Money movement goes through the ledger (``LedgerEntry``): every cash change is
a transfer between accounts (``agent:<id>`` / ``system:external``), recorded in
integer cents. ``AgentEconomicState.cash_cents`` is a projection maintained in
the same transaction, so ``projection == seed + ledger net`` always holds.

Agent payers settle at most their available balance (cash never goes
negative); the ledger records the settled amount, keeping conservation.
"""

from __future__ import annotations


from app.sim.world import WorldState
from app.store.models import AgentEconomicState
from app.store.repositories import (
    AgentEconomicStateRepository,
    EconomicEffectLogRepository,
    LedgerEntryRepository,
)


# Default values
DEFAULT_WORK_INCOME = 10.0  # Cash per work tick
DEFAULT_FOOD_DECAY_RATE = 0.05  # Food security decay per tick without income
DEFAULT_FOOD_RECOVERY_RATE = 0.02  # Food security recovery per tick with regular income
DEFAULT_NO_INCOME_THRESHOLD = 3  # Ticks without income before food starts decaying
DEFAULT_FOOD_RECOVERY_THRESHOLD = 2  # Ticks with income before recovery starts
DEFAULT_DAILY_LIVING_COST = 3.0  # Cash deducted per tick for basic living expenses
DEFAULT_HOUSING_COST = 1.0  # Cash deducted per tick for housing
DEFAULT_FOOD_COST = 2.0  # Cash deducted per tick for food

# Integer-cent mirrors of the float defaults (ledger amounts are cents-only)
DEFAULT_SEED_CAPITAL_CENTS = 10000
TOWN_WAGE_PER_MINUTE = 6
DEFAULT_WORK_INCOME_CENTS = round(DEFAULT_WORK_INCOME * 100)

# Ledger account naming
SYSTEM_EXTERNAL_ACCOUNT = "system:external"
AGENT_ACCOUNT_PREFIX = "agent:"

# Ledger reasons (M1)
REASON_SEED_CAPITAL = "seed_capital"
REASON_WORK_INCOME = "work_income"
REASON_LIVING_COST = "living_cost"


def agent_account(agent_id: str) -> str:
    return f"{AGENT_ACCOUNT_PREFIX}{agent_id}"


def _cents(amount: float) -> int:
    return round(amount * 100)


class EconomicStateService:
    """Service for managing agent economic state."""

    def __init__(self, session) -> None:
        self.session = session
        self.econ_repo = AgentEconomicStateRepository(session)
        self.effect_log_repo = EconomicEffectLogRepository(session)
        self.ledger_repo = LedgerEntryRepository(session)

    @property
    def _use_external_transaction(self) -> bool:
        return bool(self.session.in_transaction())

    async def _upsert_state(self, **kwargs) -> AgentEconomicState:
        if self._use_external_transaction:
            return await self.econ_repo.put(**kwargs)
        return await self.econ_repo.upsert(**kwargs)

    async def _update_food_security(
        self, run_id: str, agent_id: str, delta: float
    ) -> AgentEconomicState | None:
        if self._use_external_transaction:
            return await self.econ_repo.update_food_security_no_commit(run_id, agent_id, delta)
        return await self.econ_repo.update_food_security(run_id, agent_id, delta)

    async def _update_employment_status(
        self, run_id: str, agent_id: str, new_status: str
    ) -> AgentEconomicState | None:
        if self._use_external_transaction:
            return await self.econ_repo.update_employment_status_no_commit(
                run_id, agent_id, new_status
            )
        return await self.econ_repo.update_employment_status(run_id, agent_id, new_status)

    async def _create_effect_log(self, **kwargs):
        if self._use_external_transaction:
            return await self.effect_log_repo.add(**kwargs)
        return await self.effect_log_repo.create(**kwargs)

    async def _add_ledger_entry(self, **kwargs):
        if self._use_external_transaction:
            return await self.ledger_repo.add_no_commit(**kwargs)
        return await self.ledger_repo.add(**kwargs)

    async def transfer_funds(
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
    ) -> int:
        """Move funds between accounts; returns the settled amount in cents.

        Settled semantics: an agent payer settles at most its available
        balance, so the projection never goes negative and the ledger always
        records what actually moved (0 settled -> no entry written).
        """
        if amount_cents <= 0:
            return 0

        payer_state: AgentEconomicState | None = None
        settled = amount_cents
        if from_account.startswith(AGENT_ACCOUNT_PREFIX):
            payer_id = from_account[len(AGENT_ACCOUNT_PREFIX) :]
            payer_state = await self.econ_repo.get_for_agent(run_id, payer_id)
            if payer_state is None:
                return 0
            settled = min(amount_cents, max(0, payer_state.cash_cents))
            if settled <= 0:
                return 0

        payee_state: AgentEconomicState | None = None
        if to_account.startswith(AGENT_ACCOUNT_PREFIX):
            payee_id = to_account[len(AGENT_ACCOUNT_PREFIX) :]
            payee_state = await self.econ_repo.get_for_agent(run_id, payee_id)
            if payee_state is None:
                return 0

        # Projection first, then the entry: in commit mode the entry write
        # commits both; in external-transaction mode both ride one transaction.
        if payer_state is not None:
            payer_state.cash_cents -= settled
        if payee_state is not None:
            payee_state.cash_cents += settled
        await self.session.flush()

        await self._add_ledger_entry(
            run_id=run_id,
            tick_no=tick_no,
            from_account=from_account,
            to_account=to_account,
            amount_cents=settled,
            reason=reason,
            ref_type=ref_type,
            ref_id=ref_id,
        )
        return settled

    async def ensure_economic_state(
        self,
        world: WorldState,
        agent_id: str,
        tick_no: int,
        run_id: str | None = None,
    ) -> AgentEconomicState:
        """Ensure economic state exists for agent, creating if needed.

        New states start at zero cash and receive their seed capital as a
        ledger transfer, so the projection equals the ledger net from birth.
        """
        if run_id is None:
            run_id = self._get_run_id(world)
        state = await self.econ_repo.get_for_agent(run_id, agent_id)
        if state is None:
            state = await self._upsert_state(
                run_id=run_id,
                agent_id=agent_id,
                cash=0.0,
                employment_status="stable",
                food_security=1.0,
                housing_security=1.0,
            )
            await self.transfer_funds(
                run_id=run_id,
                tick_no=tick_no,
                from_account=SYSTEM_EXTERNAL_ACCOUNT,
                to_account=agent_account(agent_id),
                amount_cents=DEFAULT_SEED_CAPITAL_CENTS,
                reason=REASON_SEED_CAPITAL,
            )
        return state

    async def process_work_income(
        self,
        world: WorldState,
        agent_id: str,
        tick_no: int,
        run_id: str | None = None,
    ) -> AgentEconomicState:
        """Process work income for an agent."""
        if run_id is None:
            run_id = self._get_run_id(world)
        state = await self.ensure_economic_state(world, agent_id, tick_no, run_id)

        shop = getattr(world, "town_business", None)
        if shop:
            worker = world.agents[agent_id]
            if (
                worker.location_id != worker.workplace_id
                or worker.location_id == shop["location_id"]
            ):
                # The cafe pays from its own account in town_business.advance.
                return state

        # Check if agent has work_ban
        if world.has_restriction(agent_id, "work_ban", scope_value="work"):
            return state

        settled = await self.transfer_funds(
            run_id=run_id,
            tick_no=tick_no,
            from_account=SYSTEM_EXTERNAL_ACCOUNT,
            to_account=agent_account(agent_id),
            amount_cents=TOWN_WAGE_PER_MINUTE * world.tick_minutes
            if shop
            else DEFAULT_WORK_INCOME_CENTS,
            reason=REASON_WORK_INCOME,
        )
        if settled > 0:
            state = await self.econ_repo.get_for_agent(run_id, agent_id) or state
            state.last_income_tick = tick_no
            await self.session.flush()
            # Log work income effect
            await self._create_effect_log(
                run_id=run_id,
                agent_id=agent_id,
                tick_no=tick_no,
                effect_type="daily_work_income",
                cash_delta=settled / 100,
                reason="work performed",
            )

        return state

    async def process_tick_economic_effects(
        self,
        world: WorldState,
        agent_id: str,
        tick_no: int,
        run_id: str | None = None,
        case_id: str | None = None,
    ) -> AgentEconomicState:
        """Process economic effects at end of tick."""
        if run_id is None:
            run_id = self._get_run_id(world)
        state = await self.ensure_economic_state(world, agent_id, tick_no, run_id)

        employment_before = state.employment_status
        food_before = state.food_security

        # Check if agent has work_ban
        if world.has_restriction(agent_id, "work_ban", scope_value="work"):
            # Employment suspended while work banned
            if state.employment_status != "suspended":
                state = await self._update_employment_status(run_id, agent_id, "suspended") or state
                # Log governance work loss
                await self._create_effect_log(
                    run_id=run_id,
                    agent_id=agent_id,
                    tick_no=tick_no,
                    effect_type="governance_work_loss",
                    cash_delta=0.0,
                    employment_status_before=employment_before,
                    employment_status_after="suspended",
                    reason="work_ban active",
                    case_id=case_id,
                )

        # Check food security changes (decay or recovery)
        if state.last_income_tick is not None:
            ticks_since_income = tick_no - state.last_income_tick
            if ticks_since_income >= DEFAULT_NO_INCOME_THRESHOLD:
                # Apply food decay when no income for too long
                decay = DEFAULT_FOOD_DECAY_RATE * (
                    ticks_since_income - DEFAULT_NO_INCOME_THRESHOLD + 1
                )
                state = await self._update_food_security(run_id, agent_id, -decay) or state
                # Log food decay effect (only if actually decayed)
                if state.food_security < food_before:
                    await self._create_effect_log(
                        run_id=run_id,
                        agent_id=agent_id,
                        tick_no=tick_no,
                        effect_type="food_insecurity_decay",
                        cash_delta=0.0,
                        food_security_delta=state.food_security - food_before,
                        reason=f"no income for {ticks_since_income} ticks",
                    )
            elif ticks_since_income <= DEFAULT_FOOD_RECOVERY_THRESHOLD:
                # Recover food security when agent is earning regular income
                # Only recover if food_security is below maximum
                if state.food_security < 1.0:
                    state = (
                        await self._update_food_security(
                            run_id, agent_id, DEFAULT_FOOD_RECOVERY_RATE
                        )
                        or state
                    )
                    # Log food recovery effect (only if actually increased)
                    if state.food_security > food_before:
                        await self._create_effect_log(
                            run_id=run_id,
                            agent_id=agent_id,
                            tick_no=tick_no,
                            effect_type="food_security_recovery",
                            cash_delta=0.0,
                            food_security_delta=state.food_security - food_before,
                            reason="regular income, food security recovering",
                        )

        return state

    async def process_tick_consumption(
        self,
        world: WorldState | None,
        agent_id: str,
        tick_no: int,
        run_id: str | None = None,
        daily_living_cost: float = DEFAULT_DAILY_LIVING_COST,
        housing_cost: float = DEFAULT_HOUSING_COST,
        food_cost: float = DEFAULT_FOOD_COST,
    ) -> AgentEconomicState | None:
        """Process daily consumption costs for an agent.

        Deducts living expenses from agent's cash each tick as a ledger
        transfer to ``system:external``. This creates economic pressure -
        agents need to work to afford living costs. An agent that cannot pay
        the full cost settles only what it has (cash never goes negative).

        Args:
            world: The world state (used to determine time period)
            agent_id: The agent ID
            tick_no: Current tick number
            run_id: The simulation run ID
            daily_living_cost: Base daily living cost per tick
            housing_cost: Housing cost per tick
            food_cost: Food cost per tick

        Returns:
            Updated economic state or None if agent doesn't exist
        """
        if run_id is None and world is not None:
            run_id = self._get_run_id(world)

        if run_id is None:
            return None

        state = await self.ensure_economic_state(world, agent_id, tick_no, run_id)

        # Skip consumption for suspended agents (work_ban active)
        if state.employment_status == "suspended":
            return state

        total_cost = daily_living_cost + housing_cost + food_cost
        if total_cost <= 0:
            return state

        total_cents = _cents(total_cost)

        # Apply consumption cost as a ledger transfer (settled at balance)
        settled = await self.transfer_funds(
            run_id=run_id,
            tick_no=tick_no,
            from_account=agent_account(agent_id),
            to_account=SYSTEM_EXTERNAL_ACCOUNT,
            amount_cents=total_cents,
            reason=REASON_LIVING_COST,
        )

        # Log the consumption effect
        await self._create_effect_log(
            run_id=run_id,
            agent_id=agent_id,
            tick_no=tick_no,
            effect_type="daily_living_cost",
            cash_delta=-settled / 100,
            reason=(
                f"daily consumption (living={daily_living_cost}, "
                f"housing={housing_cost}, food={food_cost})"
            ),
        )

        # If the agent could not pay in full, log food insecurity
        if settled < total_cents:
            await self._create_effect_log(
                run_id=run_id,
                agent_id=agent_id,
                tick_no=tick_no,
                effect_type="food_insecurity_warning",
                cash_delta=0.0,
                food_security_delta=-0.1,
                reason="cash depleted, food security at risk",
            )

        return state

    def _get_run_id(self, world: WorldState) -> str:
        """Get run_id from world - stored in world_effects or derived."""
        # For now, use a placeholder - in actual use, this would come from context
        return world.world_effects.get("run_id", "unknown")
