from __future__ import annotations

from typing import TYPE_CHECKING

from app.protocol.simulation import (
    DIRECTOR_EVENT_PREFIX,
    EVENT_LISTEN,
    EVENT_MOVE,
    EVENT_REST,
    EVENT_SPEECH,
    EVENT_TALK,
    EVENT_WORK,
)
from app.scenario.bundle_world.types import get_world_role
from app.scenario.runtime_config import ScenarioRuntimeConfig, build_scenario_runtime_config
from app.sim.mental_state import (
    MENTAL_STATE_KEY,
    NEEDS_KEY,
    advance_emotions,
    advance_needs,
    classify_mental_state_trigger,
    involved_agent_ids,
    read_emotions,
    read_needs,
)
from app.store.repositories import AgentEconomicStateRepository, AgentRepository

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.store.models import Event

AlertStateSemantics = ScenarioRuntimeConfig


class BundleWorldStateUpdater:
    def __init__(
        self,
        session: AsyncSession,
        semantics: AlertStateSemantics | None = None,
    ) -> None:
        self.session = session
        self.agent_repo = AgentRepository(session)
        self.econ_repo = AgentEconomicStateRepository(session)
        self._semantics = semantics or AlertStateSemantics()

    async def persist_subject_alert(self, run_id: str, events: list[Event]) -> None:
        await self.apply_subject_alert(run_id, events)
        await self.session.commit()

    async def apply_mental_state(self, run_id: str, events: list[Event]) -> None:
        """tick 内事件驱动的心智层更新：情感（衰减 + 目标逼近）与需求
        （慢衰减 + 有界满足，经济事实只读调制），flush 不 commit。

        所有居民每 tick 都参与衰减；有事件的居民按事件顺序向情绪目标逼近
        并记录 last_change，需求按同一触发分类做有界满足。值未变化（基线
        稳定态）时跳过写入。纯函数见 app.sim.mental_state。
        """
        agents = await self.agent_repo.list_for_run(run_id)
        if not agents:
            return

        needs_enabled = self._semantics.needs_enabled
        economic_facts: dict[str, dict[str, object]] = {}
        if needs_enabled:
            # 经济调制只读，单次批量查询（FEATURE_NEEDS.md §4.3）。
            for econ in await self.econ_repo.list_for_run(run_id):
                economic_facts[econ.agent_id] = {
                    "food_security": econ.food_security,
                    "housing_security": econ.housing_security,
                    "cash_cents": econ.cash_cents,
                    "employment_status": econ.employment_status,
                }

        triggers_by_agent: dict[str, list[str]] = {}
        last_event_by_agent: dict[str, Event] = {}
        for event in events:
            trigger = classify_mental_state_trigger(event)
            if trigger is None:
                continue
            # 目标逼近按事件顺序应用，参与人排序保证确定性。
            for agent_id in sorted(involved_agent_ids(event)):
                triggers_by_agent.setdefault(agent_id, []).append(trigger)
                last_event_by_agent[agent_id] = event

        changed = False
        for agent in agents:
            status = dict(agent.status or {})
            existing = status.get(MENTAL_STATE_KEY)
            if not isinstance(existing, dict):
                existing = None
            emotions = read_emotions(existing)
            last_event = last_event_by_agent.get(agent.id)
            next_emotions = advance_emotions(emotions, triggers_by_agent.get(agent.id, ()))
            if last_event is not None:
                last_change: dict[str, object] | None = {
                    "tick": last_event.tick_no,
                    "reason": last_event.event_type,
                }
            elif existing is not None:
                last_change = existing.get("last_change")
            else:
                last_change = None
            next_mental: dict[str, object] = {
                "emotions": next_emotions,
                "last_change": last_change,
            }
            if needs_enabled:
                next_mental[NEEDS_KEY] = advance_needs(
                    read_needs(existing),
                    triggers_by_agent.get(agent.id, ()),
                    economic_facts.get(agent.id),
                )
            elif existing is not None and isinstance(existing.get(NEEDS_KEY), dict):
                # 门控关闭时保留既有 needs 数据，不推进不销毁。
                next_mental[NEEDS_KEY] = existing[NEEDS_KEY]
            if existing is not None and next_mental == existing:
                continue
            status[MENTAL_STATE_KEY] = next_mental
            agent.status = status
            changed = True
        if changed:
            await self.session.flush()

    async def persist_mental_state(self, run_id: str, events: list[Event]) -> None:
        await self.apply_mental_state(run_id, events)
        await self.session.commit()

    async def apply_subject_alert(self, run_id: str, events: list[Event]) -> None:
        agents = await self.agent_repo.list_for_run(run_id)
        changed = False
        for agent in agents:
            if get_world_role(agent.profile) != self._semantics.subject_role:
                continue
            delta = self.calculate_suspicion_delta(agent.id, events)
            if delta == 0.0:
                continue
            status = dict(agent.status or {})
            current = float(status.get(self._semantics.alert_metric, 0.0))
            status[self._semantics.alert_metric] = max(0.0, min(1.0, round(current + delta, 4)))
            agent.status = status
            changed = True
        if changed:
            await self.session.flush()

    @staticmethod
    def calculate_suspicion_delta(agent_id: str, events: list[Event]) -> float:
        delta = 0.0
        for event in events:
            payload = event.payload or {}
            involved = event.actor_agent_id == agent_id or event.target_agent_id == agent_id
            if not involved and payload.get("agent_id") != agent_id:
                continue
            if event.event_type.endswith("_rejected"):
                delta += 0.12
            elif event.event_type.startswith(DIRECTOR_EVENT_PREFIX):
                delta += 0.2
            elif event.event_type in {EVENT_TALK, EVENT_SPEECH, EVENT_LISTEN}:
                delta -= 0.02
            elif event.event_type in {EVENT_REST, EVENT_WORK}:
                delta -= 0.01
            elif event.event_type == EVENT_MOVE:
                delta -= 0.005
        return delta


def build_alert_state_semantics(scenario_id: str) -> AlertStateSemantics:
    return build_scenario_runtime_config(scenario_id)
