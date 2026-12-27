"""Run-local town state. Projections and ledger entries commit with the tick."""

from copy import deepcopy
from dataclasses import dataclass
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.sim.economic_state_service import DEFAULT_SEED_CAPITAL_CENTS
from app.sim.world import WorldState
from app.store.models import Agent, Event, SimulationRun, LedgerEntry, AgentEconomicState


def seed_town(run, agents, locations):
    if run.scenario_type != "narrative_world" or "town_society" in (run.metadata_json or {}):
        return
    cafe = next((p for p in locations if p.location_type == "cafe"), None)
    if not cafe:
        return
    shop = dict(
        id=f"{run.id}-shop",
        name=cafe.name,
        location_id=cafe.id,
        balance=8500,
        price=150,
        stock=12,
        sales=0,
        costs=0,
        wages=0,
        arrears=0,
        closing_hour=21,
    )
    residents = {
        a.id: dict(id=a.id, cash=DEFAULT_SEED_CAPITAL_CENTS, income=0, spent=0, arrears=0)
        for a in agents
    }
    run.metadata_json = {
        **(run.metadata_json or {}),
        "town_society": dict(
            residents=residents,
            businesses=[shop],
            issues=[],
            contracts=[],
            organizations=[],
            settled_tick=0,
        ),
    }


def business_snapshot(run):
    state = (run.metadata_json or {}).get("town_society")
    return deepcopy(state["businesses"][0]) if state else None


@dataclass
class TownTick:
    session: AsyncSession
    run: SimulationRun
    tick: int
    agents: list[Agent]
    events: list[Event]
    world: WorldState
    state: dict

    @property
    def business(self):
        return self.state["businesses"][0]

    @property
    def residents(self):
        return self.state["residents"]

    def emit(self, event_type, *, actor=None, target=None, location=None, **payload):
        allowed = {
            "business_id",
            "issue_id",
            "contract_id",
            "organization_id",
            "action",
            "status",
            "stance",
            "role",
            "amount",
            "due",
            "penalty",
            "compensation",
            "activity_id",
        }
        public = {k: v for k, v in payload.items() if k in allowed and type(v) in (str, int)}
        event = Event(
            id=str(uuid4()),
            run_id=self.run.id,
            tick_no=self.tick,
            world_time=self.world.current_time,
            event_type=event_type,
            actor_agent_id=actor,
            target_agent_id=target,
            location_id=location,
            visibility="public",
            payload=public,
        )
        self.session.add(event)
        self.events.append(event)
        return event

    async def refresh_residents(self):
        await self.session.flush()
        entries = await self.session.scalars(
            select(LedgerEntry).where(
                LedgerEntry.run_id == self.run.id, LedgerEntry.tick_no == self.tick
            )
        )
        for row in entries:
            if row.reason == "work_income":
                self.residents[row.to_account.removeprefix("agent:")]["income"] += row.amount_cents
            elif row.reason == "living_cost":
                self.residents[row.from_account.removeprefix("agent:")]["spent"] += row.amount_cents
            elif row.reason == "cafe_purchase":
                self.residents[row.ref_id]["spent"] += row.amount_cents
        await self.refresh_cash()

    async def refresh_cash(self):
        for row in await self.session.scalars(
            select(AgentEconomicState).where(AgentEconomicState.run_id == self.run.id)
        ):
            if row.agent_id in self.residents:
                self.residents[row.agent_id]["cash"] = row.cash_cents

    async def save(self):
        self.state["settled_tick"] = self.tick
        self.run.metadata_json = {**self.run.metadata_json, "town_society": self.state}
