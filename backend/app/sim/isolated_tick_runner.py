from __future__ import annotations

from contextlib import ExitStack
from time import perf_counter
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.logging import get_logger
from app.infra.read_cache import invalidate_world_reads
from app.infra.settings import get_settings
from app.scenario.factory import create_scenario
from app.scenario.run_snapshot import frozen_run
from app.scenario.bundle_registry import resolve_agents_root_for_scenario
from app.agent.registry import AgentRegistry
from app.sim.day_boundary_coordinator import DayBoundaryCoordinator
from app.sim.dynamic_rules import DynamicRuleService
from app.sim.llm_call_writer import LlmCallWriter
from app.sim.persistence import PersistenceManager
from app.sim.play import load_controls
from app.store.repositories import DirectorDirectiveRepository
from app.sim.tick_orchestrator import TickOrchestrator
from app.sim.world_loader import load_tick_data
from app.store.models import SimulationRun

if TYPE_CHECKING:
    from app.agent.runtime import AgentRuntime
    from app.scenario.base import Scenario
    from app.sim.action_resolver import ActionIntent
    from app.sim.runner import TickResult


logger = get_logger(__name__)


class IsolatedTickRunner:
    def __init__(
        self,
        *,
        agent_runtime: AgentRuntime,
        llm_call_writer: LlmCallWriter | None = None,
        day_boundary_coordinator: DayBoundaryCoordinator | None = None,
    ) -> None:
        self.agent_runtime = agent_runtime
        self.llm_call_writer = llm_call_writer or LlmCallWriter()
        self.day_boundary_coordinator = day_boundary_coordinator or DayBoundaryCoordinator()

    async def run(
        self,
        *,
        run_id: str,
        engine,
        intents: list[ActionIntent] | None = None,
    ) -> tuple[TickResult, Scenario]:
        with ExitStack() as scope:
            return await self._run(scope, run_id, engine, intents)

    async def _run(
        self, scope: ExitStack, run_id: str, engine, intents: list[ActionIntent] | None
    ) -> tuple[TickResult, Scenario]:
        read_started_at = perf_counter()
        async with AsyncSession(engine) as read_session:
            run = await read_session.get(SimulationRun, run_id)
            if run is None:
                msg = f"Run not found: {run_id}"
                raise ValueError(msg)
            scope.enter_context(frozen_run(run))
            self.agent_runtime.registry = AgentRegistry(
                resolve_agents_root_for_scenario(run.scenario_type)
            )
            scenario = create_scenario(run.scenario_type, read_session)
            scenario.configure_runtime(self.agent_runtime)
            loaded = await load_tick_data(
                session=read_session,
                run_id=run_id,
                scenario=scenario,
            )
            await load_controls(read_session, loaded.run, loaded.world)
            if bool((loaded.run.metadata_json or {}).get("dynamic_rules_enabled")):
                active_rule_overlays = list(
                    await DynamicRuleService(read_session).overlays.list_active(
                        run_id,
                        loaded.run.current_tick,
                    )
                )
            else:
                active_rule_overlays = []
        logger.debug(
            "tick_phase_completed run_id=%s tick_no=%s phase=load_tick_data duration_ms=%s "
            "agent_count=%s",
            run_id,
            loaded.run.current_tick,
            int((perf_counter() - read_started_at) * 1000),
            len(loaded.agent_data),
        )

        runtime_scenario = create_scenario(loaded.run.scenario_type)
        runtime_scenario.configure_runtime(self.agent_runtime)
        orchestrator = TickOrchestrator(
            agent_runtime=self.agent_runtime,
            scenario=runtime_scenario,
        )

        # ── 清晨边界：在 agent 决策前先执行 Planner，使当日第一个 tick 即可用新计划 ──
        planner_started_at = perf_counter()
        planner_plans = {}
        if intents is None:
            planner_plans = await self.day_boundary_coordinator.run_planner_if_needed(
                run_id=run_id,
                tick_no=loaded.run.current_tick,
                world=loaded.world,
                engine=engine,
                agent_runtime=self.agent_runtime,
            )
        logger.debug(
            "tick_phase_completed run_id=%s tick_no=%s phase=planner_boundary duration_ms=%s "
            "planner_plan_count=%s",
            run_id,
            loaded.run.current_tick,
            int((perf_counter() - planner_started_at) * 1000),
            len(planner_plans),
        )

        agent_data = loaded.agent_data
        for agent_snapshot in agent_data:
            if agent_snapshot.id in planner_plans:
                agent_snapshot.current_plan = planner_plans[agent_snapshot.id]

        if intents is None:
            intents, llm_records = await orchestrator.prepare_intents_from_data(
                loaded.world,
                agent_data,
                engine,
                run_id,
                loaded.run.current_tick,
            )
        else:
            llm_records = []

        result = orchestrator.execute_tick(
            run_id=run_id,
            world=loaded.world,
            current_tick=loaded.run.current_tick,
            intents=intents,
            rule_overlays=active_rule_overlays,
        )

        persist_started_at = perf_counter()
        async with (
            AsyncSession(engine, expire_on_commit=False) as write_session,
            write_session.begin(),
        ):
            if get_settings().dynamic_rule_auto_review_enabled and bool(
                (loaded.run.metadata_json or {}).get("dynamic_rule_proposals_pending")
            ):
                await DynamicRuleService(write_session).auto_review_pending(
                    run_id,
                    tick_no=loaded.run.current_tick,
                )
            if bool((loaded.run.metadata_json or {}).get("dynamic_rules_enabled")):
                await DynamicRuleService(write_session).expire_overlays(
                    run_id,
                    tick_no=loaded.run.current_tick,
                )
            persistence = PersistenceManager(write_session)
            persisted_events = await persistence.persist_tick_results(
                run_id,
                result,
                loaded.world,
                result.tick_no,
            )
            write_scenario = runtime_scenario.with_session(write_session)
            await write_scenario.update_state_from_events(run_id, persisted_events)
            if loaded.director_plan is not None:
                await write_scenario.persist_director_plan(run_id, loaded.director_plan)
            directive_results = result.accepted + result.rejected
            has_directive_result = any(
                item.event_payload.get("director_directive_id") for item in directive_results
            )
            if loaded.director_plan is not None or has_directive_result:
                directive_repo = DirectorDirectiveRepository(write_session)
                await directive_repo.apply_results(run_id, result.tick_no, directive_results)
                await directive_repo.expire_stale(run_id, result.tick_no)
        invalidate_world_reads(run_id)
        logger.debug(
            "tick_phase_completed run_id=%s tick_no=%s phase=persist_tick duration_ms=%s "
            "persisted_event_count=%s llm_call_count=%s",
            run_id,
            loaded.run.current_tick,
            int((perf_counter() - persist_started_at) * 1000),
            len(persisted_events),
            len(llm_records),
        )

        llm_write_started_at = perf_counter()
        await self.llm_call_writer.persist(
            run_id=run_id,
            llm_records=llm_records,
            engine=engine,
        )
        logger.debug(
            "tick_phase_completed run_id=%s tick_no=%s phase=persist_llm_calls duration_ms=%s "
            "llm_call_count=%s",
            run_id,
            loaded.run.current_tick,
            int((perf_counter() - llm_write_started_at) * 1000),
            len(llm_records),
        )
        # ── 夜晚边界：tick 结束后执行 Reflector ──
        reflector_started_at = perf_counter()
        await self.day_boundary_coordinator.run_reflector_if_needed(
            run_id=run_id,
            tick_no=result.tick_no,
            world=loaded.world,
            engine=engine,
            agent_runtime=self.agent_runtime,
        )
        logger.debug(
            "tick_phase_completed run_id=%s tick_no=%s phase=reflector_boundary duration_ms=%s",
            run_id,
            loaded.run.current_tick,
            int((perf_counter() - reflector_started_at) * 1000),
        )
        return result, runtime_scenario
