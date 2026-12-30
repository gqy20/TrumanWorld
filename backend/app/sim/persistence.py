"""Persistence logic for simulation ticks.

This module handles persisting agent locations, events, memories, and relationships
after each simulation tick.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import timedelta
from typing import TYPE_CHECKING
from app.sim import town_business, town_civic, town_org, town_space, town_deliberation
from app.sim.town import TownTick, review_jobs
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.scenario.runtime.fact_resolver import active_effect_location_ids
from app.sim.dynamic_rules import DynamicRuleService
from app.sim.economic_persistence import EconomicPersistence
from app.sim.event_utils import build_event
from app.sim import play_plans
from app.sim.investigation import record_inquiries, purchase_feedback
from app.sim.governance_persistence import GovernancePersistence
from app.sim.market_persistence import MarketPersistence
from app.sim.memory_persistence import MemoryPersistence
from app.sim.relationship_persistence import RelationshipPersistence
from app.sim.runner import TickResult
from app.sim.social_growth import record_social_growth
from app.sim.shared_topics import remember_topics
from app.infra.settings import get_settings
from app.sim.world import WorldState
from app.store.models import Event, Memory
from app.store.repositories import (
    AgentRepository,
    EventRepository,
    LocationRepository,
    RunRepository,
)

if TYPE_CHECKING:
    from app.store.models import Agent


class PersistenceManager:
    """Manages persistence of simulation tick results.

    This class is responsible for:
    - Persisting agent locations after movement
    - Creating and storing events (accepted and rejected)
    - Building and storing memories from events
    - Updating relationships based on interactions
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.run_repo = RunRepository(session)
        self.agent_repo = AgentRepository(session)
        self.location_repo = LocationRepository(session)
        self.event_repo = EventRepository(session)
        self.economic_persistence = EconomicPersistence(session)
        self.market_persistence = MarketPersistence(session)
        self.governance_persistence = GovernancePersistence(session)
        self.memory_persistence = MemoryPersistence(session)
        self.relationship_persistence = RelationshipPersistence(session)
        self.dynamic_rule_service = DynamicRuleService(session)

    async def persist_tick_results(
        self,
        run_id: str,
        result: TickResult,
        world: WorldState,
        new_tick: int,
    ) -> list[Event]:
        """Persist all tick results including agent locations, events, memories, and relationships.

        Args:
            run_id: The simulation run ID
            result: The tick result containing accepted/rejected actions
            world: The world state after the tick
            new_tick: The new tick number

        Returns:
            List of persisted events for further processing
        """
        if self.session.in_transaction():
            return await self._persist_tick_results_in_transaction(
                run_id=run_id,
                result=result,
                world=world,
                new_tick=new_tick,
            )

        async with self.session.begin():
            return await self._persist_tick_results_in_transaction(
                run_id=run_id,
                result=result,
                world=world,
                new_tick=new_tick,
            )

    async def _persist_tick_results_in_transaction(
        self,
        *,
        run_id: str,
        result: TickResult,
        world: WorldState,
        new_tick: int,
    ) -> list[Event]:
        run = await self.run_repo.get(run_id)
        town = (run.metadata_json or {}).get("town_society") if run else None
        if town and town["settled_tick"] >= new_tick:
            return []
        if run and world.player_controls:
            await record_inquiries(self.session, run, world.player_controls, new_tick)
        # Update agent locations and sync goal with schedule
        agents = await self.agent_repo.list_for_run(run_id) if world.agents else []
        for agent in agents:
            state = world.get_agent(agent.id)
            if state is not None:
                if (
                    state.movement or agent.current_location_id != state.location_id
                ) and "play_position" in (agent.status or {}):
                    agent.status = {k: v for k, v in agent.status.items() if k != "play_position"}
                agent.current_location_id = state.location_id
                agent.movement = state.movement.to_dict() if state.movement else {}
                agent.activity = (
                    state.activity.to_dict(world_time=world.current_time) if state.activity else {}
                )
                scheduled_goal = _compute_goal_for_schedule(world, agent)
                if scheduled_goal is not None and agent.current_goal != scheduled_goal:
                    agent.current_goal = scheduled_goal
        await self.session.flush()

        # Update tick number
        if run:
            await self.run_repo.set_tick(run, new_tick)

        # Build and persist events
        events = self.build_tick_events(run_id, result)
        if events or town:
            persisted = await self.add_tick_events(events, result) if events else []
            ctx = (
                TownTick(
                    self.session, run, new_tick, agents, list(persisted), world, deepcopy(town)
                )
                if town and run
                else None
            )
            await self.persist_tick_rule_proposals(run_id, persisted)
            await self.persist_tick_governance_records(run_id, persisted)
            await self.persist_tick_governance_cases(run_id, result, world)
            # Market settles BEFORE consumption so purchases clear against the
            # balances the resolver validated (FEATURE_ECONOMY.md §4.3).
            await self.persist_tick_market_state(run_id, result, world)
            if ctx:
                review_jobs(ctx)
                await town_business.advance(ctx)
                purchase_feedback(self.session, run, world.player_controls, new_tick, agents)
            await self.persist_tick_economic_state(run_id, result, world)
            await self.persist_tick_memories(run_id, persisted)
            await self.persist_tick_relationships(run_id, persisted)
            # Validate against the effects the residents saw before the tick advanced.
            blocked = {
                loc
                for effect in ("location_shutdowns", "power_outages")
                for loc in active_effect_location_ids(
                    new_tick - result.tick_delta, world.world_effects.get(effect)
                )
            }
            await record_social_growth(
                self.session, run_id, persisted, world.locations, blocked=blocked
            )
            if ctx:
                previous = world.current_time - timedelta(
                    minutes=result.tick_delta * world.tick_minutes
                )
                if previous.date() < world.current_time.date():
                    from app.sim.town_population import assign_closing_shift

                    assign_closing_shift(ctx)
                    if get_settings().agent_learning_enabled:
                        await remember_topics(self.session, run_id, world.current_time, new_tick)
                paid = await ctx.refresh_residents()
                await town_business.settle_meals(ctx, paid)
                town_deliberation.apply(ctx, new_tick - result.tick_delta)
                await town_civic.advance(ctx, blocked=blocked)
                await town_org.advance(ctx)
                await ctx.refresh_cash()
                await play_plans.settle(ctx, blocked)
                await ctx.refresh_cash()
                await town_space.advance(ctx)
                await ctx.save()
                return ctx.events
            return persisted
        return []

    async def persist_tick_rule_proposals(self, run_id: str, events: list[Event]) -> None:
        """Turn accepted proposal intents into pending-review records atomically."""
        created = False
        for event in events:
            if event.event_type != "propose_rule":
                continue
            payload = event.payload or {}
            duration_ticks = int(payload.get("duration_ticks", 12))
            recent_proposals = await self.dynamic_rule_service.proposals.list_for_run(
                run_id,
                proposer_agent_id=event.actor_agent_id,
                limit=20,
            )
            proposal_rate_limited = any(
                item.created_tick >= event.tick_no - 288 for item in recent_proposals
            )
            proposal = await self.dynamic_rule_service.create_proposal(
                run_id=run_id,
                created_tick=event.tick_no,
                template_id=str(payload["template_id"]),
                parameters=payload.get("parameters"),
                scope=payload.get("scope"),
                reason=payload.get("reason"),
                risk_level=str(payload.get("risk_level", "low")),
                priority=int(payload.get("priority", 0)),
                requested_start_tick=event.tick_no,
                requested_end_tick=event.tick_no + duration_ticks,
                proposer_agent_id=event.actor_agent_id,
                source_event_id=event.id,
            )
            await self.dynamic_rule_service.submit_for_review(
                proposal.id,
                tick_no=event.tick_no,
            )
            if proposal_rate_limited:
                await self.dynamic_rule_service.review_proposal(
                    proposal.id,
                    decision="rejected",
                    reviewer_type="system",
                    reviewer_id="proposal-rate-limit",
                    tick_no=event.tick_no,
                    reason="agent proposal limit reached for the current simulated day",
                )
            created = True
        if created:
            run = await self.run_repo.get(run_id)
            if run is not None:
                run.metadata_json = {
                    **(run.metadata_json or {}),
                    "dynamic_rule_proposals_pending": True,
                }
                await self.session.flush()

    async def persist_tick_governance_records(self, run_id: str, events: list[Event]) -> None:
        await self.governance_persistence.persist_tick_governance_records(run_id, events)

    async def persist_tick_governance_cases(
        self,
        run_id: str,
        result: TickResult,
        world: WorldState,
    ) -> None:
        await self.governance_persistence.persist_tick_governance_cases(run_id, result, world)

    async def persist_tick_market_state(
        self,
        run_id: str,
        result: TickResult,
        world: WorldState,
    ) -> None:
        await self.market_persistence.persist_tick_market_state(run_id, result, world)

    async def persist_tick_economic_state(
        self,
        run_id: str,
        result: TickResult,
        world: WorldState,
    ) -> None:
        await self.economic_persistence.persist_tick_economic_state(run_id, result, world)

    async def add_tick_events(self, events: list[Event], result: TickResult) -> list[Event]:
        await self.event_repo.add_many(events)
        # Only the perceived excerpt belongs to a bystander, never the full event payload.
        for action, event in zip(result.accepted, events[: len(result.accepted)], strict=True):
            for observer_id, content in action.observer_memories.items():
                self.session.add(
                    Memory(
                        id=str(uuid4()),
                        run_id=event.run_id,
                        agent_id=observer_id,
                        tick_no=event.tick_no,
                        memory_type="observation",
                        content=content,
                        related_agent_id=event.actor_agent_id,
                        location_id=event.location_id,
                        source_event_id=event.id,
                    )
                )
        return events

    def build_tick_events(self, run_id: str, result: TickResult) -> list[Event]:
        """Build event objects from tick results."""
        events = [
            build_event(
                run_id=run_id,
                tick_no=result.tick_no,
                world_time=result.world_time,
                action_type=item.action_type,
                payload=item.event_payload,
                accepted=True,
            )
            for item in result.accepted
        ]
        events.extend(
            build_event(
                run_id=run_id,
                tick_no=result.tick_no,
                world_time=result.world_time,
                action_type=item.action_type,
                payload={"reason": item.reason, **item.event_payload},
                accepted=False,
            )
            for item in result.rejected
        )
        return events

    async def persist_tick_memories(self, run_id: str, events: list[Event]) -> None:
        await self.memory_persistence.persist_tick_memories(run_id, events)

    async def persist_tick_relationships(self, run_id: str, events: list[Event]) -> None:
        await self.relationship_persistence.persist_tick_relationships(run_id, events)


# ─── Schedule-based goal helpers ─────────────────────────────────────────────

# Maps time-period values from WorldState._time_period() to current_plan keys
_TIME_PERIOD_TO_PLAN_KEY: dict[str, str] = {
    "dawn": "morning",
    "morning": "morning",
    "noon": "daytime",
    "afternoon": "daytime",
    "evening": "evening",
}

# Plan values that should be normalised to a concrete action goal
_PLAN_VALUE_NORMALISE: dict[str, str] = {
    "socialize": "talk",
    "prepare_day": "rest",
    "home": "go_home",
}


def _compute_goal_for_schedule(world: WorldState, agent: Agent) -> str | None:
    """Compute the agent's goal for the current time period from its daily plan.

    Returns None when no update is needed (e.g. unrecognised time period or
    empty plan), so callers can skip the write.
    """
    plan: dict = agent.current_plan or {}
    if not plan:
        return None

    time_period: str = world._time_period()

    if time_period == "night":
        # Night time: agents should be resting
        return "rest"

    plan_key = _TIME_PERIOD_TO_PLAN_KEY.get(time_period)
    if plan_key is None:
        return None

    raw_goal: str | None = plan.get(plan_key)
    if raw_goal is None:
        return None

    # Normalise plan values to recognised goal identifiers
    return _PLAN_VALUE_NORMALISE.get(raw_goal, raw_goal)
