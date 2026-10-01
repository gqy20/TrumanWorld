"""心智状态情感层的纯函数与常量（FEATURE_MENTAL_STATE.md）。

模块保持零内部依赖（仅 protocol 事件常量），供 sim 层的上下文注入与
scenario 层的事件更新链共用，避免 sim 与 scenario 包互相导入。
"""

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

if TYPE_CHECKING:
    from app.store.models import Event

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
# 治理警告/拦截 > 动作被拒 > 治理观察 > 导演事件 > 社交 > 工作/休息/移动；
# governance "allow" / rule "allowed" 无治理后果，按动作类型归类。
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

# mood 标签与 reflector 输出词汇表对齐（day_boundary._mood_to_valence 的键），
# 按效价/唤醒象限映射：正面高唤醒 happy、正面低唤醒 satisfied、
# 负面高唤醒 anxious、负面低唤醒 lonely、低唤醒中性 tired、其余 neutral。
_MOOD_POSITIVE_THRESHOLD = 0.15
_MOOD_AROUSAL_THRESHOLD = 0.45
_MOOD_TIRED_AROUSAL = 0.2

# 反思 mood 对快层的对账锚点：情绪拉到至少映射强度；arousal 按方向收拢
# （锚点高于基线取 max，低于基线取 min）。
MOOD_EMOTION_ANCHORS: dict[str, dict[str, float]] = {
    "happy": {"joy": 0.5, "arousal": 0.45},
    "satisfied": {"joy": 0.3},
    "neutral": {},
    "tired": {"arousal": 0.15},
    "anxious": {"fear": 0.5, "sadness": 0.3, "arousal": 0.55},
    "lonely": {"sadness": 0.5},
}


def classify_mental_state_trigger(event: Event) -> str | None:
    """把单个事件归类到情绪增量规则的一个触发类别。

    优先级：治理警告/拦截 > 动作被拒 > 治理观察（record_only / 规则风险）>
    导演事件 > 社交 > 工作/休息/移动。governance_execution.decision == "allow"
    与 rule_evaluation.decision == "allowed" 表示无治理后果，不参与归类，
    继续按动作类型分类（live 事件 payload 常态携带这两个键）。
    """
    payload = event.payload or {}
    governance_execution = payload.get("governance_execution")
    if isinstance(governance_execution, dict):
        decision = governance_execution.get("decision")
        if decision in {"warn", "block"}:
            return "governance_warn"
        if decision == "record_only":
            return "governance_notice"
    if event.event_type.endswith("_rejected"):
        return "rejected"
    rule_evaluation = payload.get("rule_evaluation")
    if isinstance(rule_evaluation, dict):
        if rule_evaluation.get("decision") in {"violates_rule", "soft_risk"}:
            return "governance_notice"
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


def involved_agent_ids(event: Event) -> set[str]:
    """事件的参与居民：actor、target 与 payload.agent_id（与 subject_alert 口径一致）。"""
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


def derive_mental_state_summary(status: object) -> dict[str, object] | None:
    """从 Agent.status 派生注入决策上下文的摘要；无 mental_state 时返回 None。"""
    mental = status.get(MENTAL_STATE_KEY) if isinstance(status, dict) else None
    if not isinstance(mental, dict):
        return None
    emotions = read_emotions(mental)
    valence = round(
        emotions["joy"] - (emotions["sadness"] + emotions["anger"] + emotions["fear"]) / 3,
        4,
    )
    basic = {key: emotions[key] for key in EMOTION_KEYS if key != "arousal"}
    dominant = max(basic, key=basic.get) if any(basic.values()) else None
    arousal = emotions["arousal"]
    if valence >= _MOOD_POSITIVE_THRESHOLD:
        mood = "happy" if arousal > _MOOD_AROUSAL_THRESHOLD else "satisfied"
    elif valence <= -_MOOD_POSITIVE_THRESHOLD:
        mood = "anxious" if arousal > _MOOD_AROUSAL_THRESHOLD else "lonely"
    else:
        mood = "tired" if arousal < _MOOD_TIRED_AROUSAL else "neutral"
    return {
        "mood_label": mood,
        "dominant_emotion": dominant,
        "valence": valence,
        "arousal": arousal,
        "last_change": mental.get("last_change"),
    }


def reconcile_emotions_with_mood(
    emotions: dict[str, float],
    mood: str,
) -> dict[str, float]:
    """日界对账：把快层情绪向反思 mood 的映射锚点收拢。"""
    anchored = dict(emotions)
    for key, target in MOOD_EMOTION_ANCHORS.get(mood, {}).items():
        if key == "arousal" and target < AROUSAL_BASELINE:
            value = min(anchored[key], target)
        else:
            value = max(anchored[key], target)
        anchored[key] = round(_clamp_emotion(value), 4)
    return anchored
