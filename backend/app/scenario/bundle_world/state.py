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
from app.store.repositories import AgentRepository

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.store.models import Event

AlertStateSemantics = ScenarioRuntimeConfig

# ---- 心智状态情感层（FEATURE_MENTAL_STATE.md §4.1 / §4.2 / §4.4） ----

MENTAL_STATE_KEY = "mental_state"
EMOTION_KEYS: tuple[str, ...] = ("joy", "sadness", "fear", "anger", "arousal")
AROUSAL_BASELINE = 0.3
EMOTION_DECAY_FACTOR = 0.985
AROUSAL_DECAY_FACTOR = 0.97

BASELINE_EMOTIONS: dict[str, float] = {
    "joy": 0.0,
    "sadness": 0.0,
    "fear": 0.0,
    "anger": 0.0,
    "arousal": AROUSAL_BASELINE,
}

# 事件 -> 情绪增量。单事件只归入一个触发类别，优先级：
# 治理反馈 > 动作被拒 > 导演事件 > 社交 > 工作/休息/移动。
MENTAL_STATE_DELTA_RULES: dict[str, dict[str, float]] = {
    "social": {"joy": 0.05, "sadness": -0.03, "fear": -0.02, "anger": -0.02, "arousal": 0.02},
    "rejected": {"joy": -0.04, "sadness": 0.06, "fear": 0.01, "anger": 0.05, "arousal": 0.04},
    "governance_warn": {"joy": -0.05, "sadness": 0.02, "fear": 0.1, "anger": 0.06, "arousal": 0.06},
    "governance_notice": {"fear": 0.02, "arousal": 0.01},
    "director": {"fear": 0.03, "arousal": 0.05},
    "work": {"joy": 0.01, "arousal": -0.01},
    "rest": {"joy": 0.02, "arousal": -0.05},
    "move": {"arousal": 0.01},
}


def classify_mental_state_trigger(event: Event) -> str | None:
    """把单个事件归类到情绪增量规则的一个触发类别。"""
    payload = event.payload or {}
    governance_execution = payload.get("governance_execution")
    if isinstance(governance_execution, dict):
        decision = governance_execution.get("decision")
        if decision in {"warn", "block"}:
            return "governance_warn"
        return "governance_notice"
    if isinstance(payload.get("rule_evaluation"), dict):
        return "governance_notice"
    if event.event_type.endswith("_rejected"):
        return "rejected"
    if event.event_type.startswith(DIRECTOR_EVENT_PREFIX):
        return "director"
    if event.event_type in {EVENT_TALK, EVENT_SPEECH, EVENT_LISTEN}:
        return "social"
    if event.event_type == EVENT_WORK:
        return "work"
    if event.event_type == EVENT_REST:
        return "rest"
    if event.event_type == EVENT_MOVE:
        return "move"
    return None


def _involved_agent_ids(event: Event) -> set[str]:
    agent_ids = set()
    for agent_id in (event.actor_agent_id, event.target_agent_id):
        if agent_id:
            agent_ids.add(agent_id)
    payload_agent_id = (event.payload or {}).get("agent_id")
    if isinstance(payload_agent_id, str):
        agent_ids.add(payload_agent_id)
    return agent_ids


def _clamp_emotion(value: float) -> float:
    return max(0.0, min(1.0, value))


def read_emotions(existing: object) -> dict[str, float]:
    """读取 mental_state 里的原始情绪值，补齐缺省；不做衰减或增量。"""
    emotions = dict(BASELINE_EMOTIONS)
    if isinstance(existing, dict) and isinstance(existing.get("emotions"), dict):
        for key in EMOTION_KEYS:
            value = existing["emotions"].get(key)
            if isinstance(value, int | float):
                emotions[key] = _clamp_emotion(float(value))
    return emotions


def advance_emotions(
    emotions: dict[str, float],
    delta: dict[str, float] | None,
) -> dict[str, float]:
    """先衰减再叠加事件增量：基础情绪向 0 衰减，arousal 向基线回归。"""
    next_emotions: dict[str, float] = {}
    for key in EMOTION_KEYS:
        value = emotions[key]
        if key == "arousal":
            value = AROUSAL_BASELINE + (value - AROUSAL_BASELINE) * AROUSAL_DECAY_FACTOR
        else:
            value = value * EMOTION_DECAY_FACTOR
        if delta is not None:
            value += delta.get(key, 0.0)
        next_emotions[key] = round(_clamp_emotion(value), 4)
    return next_emotions


def build_seed_mental_state(override: object) -> dict[str, object]:
    """seed 用：默认基线情绪，允许 initial.yml status.mental_state 覆盖部分键。"""
    emotions = read_emotions(override)
    return {"emotions": emotions, "last_change": None}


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
        值未变化（基线稳定态）时跳过写入。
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
            for agent_id in _involved_agent_ids(event):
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
