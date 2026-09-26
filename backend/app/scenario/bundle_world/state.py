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
    EMOTION_KEYS,
    MENTAL_STATE_DELTA_RULES,
    MENTAL_STATE_KEY,
    advance_emotions,
    classify_mental_state_trigger,
    involved_agent_ids,
    read_emotions,
)
from app.store.repositories import AgentRepository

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
        self._semantics = semantics or AlertStateSemantics()

    async def persist_subject_alert(self, run_id: str, events: list[Event]) -> None:
        await self.apply_subject_alert(run_id, events)
        await self.session.commit()

    async def apply_mental_state(self, run_id: str, events: list[Event]) -> None:
        """tick 内事件驱动的情感层更新：衰减 + 事件增量，flush 不 commit。

        所有居民每 tick 都参与衰减；有事件的居民叠加增量并记录 last_change。
        值未变化（基线稳定态）时跳过写入。纯函数见 app.sim.mental_state。
        """
        agents = await self.agent_repo.list_for_run(run_id)
        if not agents:
            return

        deltas: dict[str, dict[str, float]] = {}
        last_event_by_agent: dict[str, Event] = {}
        for event in events:
            trigger = classify_mental_state_trigger(event)
            if trigger is None:
                continue
            rules = MENTAL_STATE_DELTA_RULES[trigger]
            for agent_id in involved_agent_ids(event):
                merged = deltas.setdefault(agent_id, {key: 0.0 for key in EMOTION_KEYS})
                for key, value in rules.items():
                    merged[key] += value
                last_event_by_agent[agent_id] = event

        changed = False
        for agent in agents:
            status = dict(agent.status or {})
            existing = status.get(MENTAL_STATE_KEY)
            if not isinstance(existing, dict):
                existing = None
            emotions = read_emotions(existing)
            last_event = last_event_by_agent.get(agent.id)
            next_emotions = advance_emotions(emotions, deltas.get(agent.id))
            if last_event is not None:
                last_change: dict[str, object] | None = {
                    "tick": last_event.tick_no,
                    "reason": last_event.event_type,
                }
            elif existing is not None:
                last_change = existing.get("last_change")
            else:
                last_change = None
            if (
                existing is not None
                and next_emotions == emotions
                and last_change == existing.get("last_change")
            ):
                continue
            status[MENTAL_STATE_KEY] = {"emotions": next_emotions, "last_change": last_change}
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
