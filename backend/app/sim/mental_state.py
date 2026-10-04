"""心智状态情感层的纯函数与常量（FEATURE_MENTAL_STATE.md）。

模块保持零内部依赖（仅 protocol 事件常量），供 sim 层的上下文注入与
scenario 层的事件更新链共用，避免 sim 与 scenario 包互相导入。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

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
# 快衰减：情绪半衰期约 3 tick、arousal 约 4 tick（模拟 3-4 小时），
# 对应情感层"即时反应、快速变化"的定位；慢演化属于认知层职责。
EMOTION_DECAY_FACTOR = 0.8
AROUSAL_DECAY_FACTOR = 0.85
# 单次事件把情绪向目标推进的比例（校准定参 0.5）；重复同类事件的稳态收敛到目标档位本身。
EMOTION_APPROACH_ALPHA = 0.5

BASELINE_EMOTIONS: dict[str, float] = {
    "joy": 0.0,
    "sadness": 0.0,
    "fear": 0.0,
    "anger": 0.0,
    "arousal": AROUSAL_BASELINE,
}

# 事件 -> 情绪目标档位（不是增量）。目标逼近式更新 V' = V + α×(target−V)
# 天然有界：值永远是事件目标与基线的凸组合，不会像线性增量那样饱和
# （基线实验 v2 实证：稳态 ≈ 输入率/(1−衰减) ≈ 66× 单 tick 输入，必然顶格）。
# listen（被动倾听）档位显著低于 talk/speech（主动社交）。
MENTAL_STATE_TARGETS: dict[str, dict[str, float]] = {
    "social": {"joy": 0.5, "arousal": 0.55},
    "listen": {"joy": 0.25, "arousal": 0.4},
    "rejected": {"sadness": 0.8, "anger": 0.7, "arousal": 0.7},
    "governance_warn": {"fear": 0.85, "anger": 0.65, "arousal": 0.8},
    "governance_notice": {"fear": 0.45, "arousal": 0.5},
    "director": {"fear": 0.4, "arousal": 0.6},
    "work": {"joy": 0.35, "arousal": 0.55},
    "rest": {"joy": 0.35, "arousal": 0.12},
    "move": {"arousal": 0.45},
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


def _event_field(event: Event | Mapping[str, Any], name: str) -> Any:
    """ORM Event 与 API 快照 Mapping 双形态读取（run_quality 直接消费 dict 事件）。"""
    if isinstance(event, Mapping):
        return event.get(name)
    return getattr(event, name, None)


def classify_mental_state_trigger(event: Event) -> str | None:
    """把单个事件归类到情绪增量规则的一个触发类别。

    优先级：治理警告/拦截 > 动作被拒 > 治理观察（record_only / 规则风险）>
    导演事件 > 社交 > 工作/休息/移动。governance_execution.decision == "allow"
    与 rule_evaluation.decision == "allowed" 表示无治理后果，不参与归类，
    继续按动作类型分类（live 事件 payload 常态携带这两个键）。
    """
    payload = _event_field(event, "payload") or {}
    event_type = str(_event_field(event, "event_type") or "")
    governance_execution = payload.get("governance_execution")
    if isinstance(governance_execution, dict):
        decision = governance_execution.get("decision")
        if decision in {"warn", "block"}:
            return "governance_warn"
        if decision == "record_only":
            return "governance_notice"
    if event_type.endswith("_rejected"):
        return "rejected"
    rule_evaluation = payload.get("rule_evaluation")
    if isinstance(rule_evaluation, dict):
        if rule_evaluation.get("decision") in {"violates_rule", "soft_risk"}:
            return "governance_notice"
    if event_type.startswith(DIRECTOR_EVENT_PREFIX):
        return "director"
    if event_type in {EVENT_TALK, EVENT_SPEECH}:
        return "social"
    if event_type == EVENT_LISTEN:
        return "listen"
    if event_type == EVENT_WORK:
        return "work"
    if event_type == EVENT_REST:
        return "rest"
    if event_type == EVENT_MOVE:
        return "move"
    return None


def involved_agent_ids(event: Event | Mapping[str, Any]) -> set[str]:
    """事件的参与居民：actor、target 与 payload.agent_id（与 subject_alert 口径一致）。"""
    agent_ids = set()
    for agent_id in (
        _event_field(event, "actor_agent_id"),
        _event_field(event, "target_agent_id"),
    ):
        if agent_id:
            agent_ids.add(agent_id)
    payload_agent_id = (_event_field(event, "payload") or {}).get("agent_id")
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
    triggers: Sequence[str] = (),
) -> dict[str, float]:
    """向基线衰减一步，再按事件顺序向各触发的情绪目标逼近。

    目标逼近式更新 V' = V + α×(target − V) 天然有界：值永远是事件目标与
    基线的凸组合，不会像线性增量那样在持续输入下饱和。事件目标未提及的
    情绪只参与衰减，向基线回归。
    """
    next_emotions = dict(emotions)
    for key in EMOTION_KEYS:
        if key == "arousal":
            next_emotions[key] = AROUSAL_BASELINE + (
                (next_emotions[key] - AROUSAL_BASELINE) * AROUSAL_DECAY_FACTOR
            )
        else:
            next_emotions[key] = next_emotions[key] * EMOTION_DECAY_FACTOR
    for trigger in triggers:
        target = MENTAL_STATE_TARGETS.get(trigger)
        if not target:
            continue
        for key, target_value in target.items():
            next_emotions[key] = next_emotions[key] + EMOTION_APPROACH_ALPHA * (
                target_value - next_emotions[key]
            )
    return {key: round(_clamp_emotion(next_emotions[key]), 4) for key in EMOTION_KEYS}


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
