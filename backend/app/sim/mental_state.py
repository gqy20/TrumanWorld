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

# --- 需求层（Mental State Phase 1.2 / FEATURE_NEEDS.md）---------------------
# 慢层：衰减半衰期以游戏日计（情感层快衰减半衰期 3-4 tick），匮乏是常态驱动力。
NEEDS_KEY = "needs"
# 马斯洛层次顺序：dominant_need 并列时按此顺序取低层，保证确定性。
NEED_KEYS: tuple[str, ...] = (
    "physiological",
    "safety",
    "belonging",
    "esteem",
    "self_actualization",
)
NEED_BASELINE = 0.7
BASELINE_NEEDS: dict[str, float] = {key: NEED_BASELINE for key in NEED_KEYS}
# 基础衰减率（每 tick 线性递减；初值，离线回放校准后调整）。
NEED_DECAY_RATES: dict[str, float] = {
    "physiological": 0.02,
    "safety": 0.01,
    "belonging": 0.01,
    "esteem": 0.006,
    "self_actualization": 0.004,
}
# 事件 -> 需求满足（正 α：目标逼近 V' = V + α×(1−V)，上界 1 天然有界；
# 负 α：直接扣减，下界 clamp 0）。触发类别复用电情感层分类器；move 不影响需求。
NEED_SATISFACTION: dict[str, dict[str, float]] = {
    "rest": {"physiological": 0.3},
    "work": {"esteem": 0.15},
    "social": {"belonging": 0.25},
    "listen": {"belonging": 0.1},
    "rejected": {"belonging": -0.15},
    "governance_warn": {"safety": -0.2, "esteem": -0.1},
    "director": {"safety": -0.1},
}
# 单 tick 单维正向 α 累计上限（防事件风暴瞬间顶满）。
NEED_TICK_SATISFACTION_CAP = 0.5
# 匮乏线：低于该值的维度进入 need_pressure 摘要（N2 注入用）。
NEED_DEPRIVATION_LINE = 0.35
# safety 现金缓冲线：约 1 个游戏日生存成本（单 tick 生活成本 600 分 × 10 tick）。
NEED_CASH_SAFETY_FLOOR_CENTS = 6000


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


def read_needs(existing: object) -> dict[str, float]:
    """读取 mental_state（或 seed override）里的原始需求满足度，补齐缺省；不做衰减或满足。"""
    needs = dict(BASELINE_NEEDS)
    if isinstance(existing, dict) and isinstance(existing.get(NEEDS_KEY), dict):
        for key in NEED_KEYS:
            value = existing[NEEDS_KEY].get(key)
            if isinstance(value, int | float):
                needs[key] = _clamp_emotion(float(value))
    return needs


def need_decay_multiplier(need_key: str, economic: Mapping[str, Any] | None) -> float:
    """经济事实对衰减率的调制系数（>= 1.0；只读经济状态，缺失时不调制）。

    food_security 低 -> physiological 衰减最快 x2；housing_security 低与现金
    低于生存线叠乘调制 safety（封顶 x2）；employment suspended 加速 esteem。
    """
    if economic is None:
        return 1.0
    multiplier = 1.0
    if need_key == "physiological":
        food_security = economic.get("food_security")
        if isinstance(food_security, int | float) and food_security < 0.5:
            multiplier *= 2.0 - float(food_security)
    elif need_key == "safety":
        housing_security = economic.get("housing_security")
        if isinstance(housing_security, int | float) and housing_security < 0.5:
            multiplier *= 1.5
        cash_cents = economic.get("cash_cents")
        if isinstance(cash_cents, int | float) and cash_cents < NEED_CASH_SAFETY_FLOOR_CENTS:
            multiplier *= 1.3
    elif need_key == "esteem":
        if economic.get("employment_status") == "suspended":
            multiplier *= 1.5
    return min(multiplier, 2.0)


def advance_needs(
    needs: Mapping[str, float] | None,
    triggers: Sequence[str] = (),
    economic: Mapping[str, Any] | None = None,
) -> dict[str, float]:
    """慢衰减（经济调制）一步，再按事件顺序做有界满足 / 匮乏加深。

    与情感层方向相反：衰减制造匮乏（常态驱动力），事件补充满足。满足用
    目标逼近式 V' = V + α×(1−V)，上界 1 天然有界（情感层饱和教训直接适用）；
    负 α 事件直接扣减，下界 clamp 0；单 tick 单维正向 α 累计有上限。
    """
    current = read_needs({NEEDS_KEY: dict(needs)} if needs is not None else None)
    for key in NEED_KEYS:
        current[key] -= NEED_DECAY_RATES[key] * need_decay_multiplier(key, economic)
    applied_alpha: dict[str, float] = {key: 0.0 for key in NEED_KEYS}
    for trigger in triggers:
        deltas = NEED_SATISFACTION.get(trigger)
        if not deltas:
            continue
        for key, alpha in deltas.items():
            if alpha > 0:
                effective = min(alpha, NEED_TICK_SATISFACTION_CAP - applied_alpha[key])
                if effective <= 0:
                    continue
                current[key] += effective * (1.0 - current[key])
                applied_alpha[key] += effective
            else:
                current[key] += alpha
    return {key: round(_clamp_emotion(current[key]), 4) for key in NEED_KEYS}


def dominant_need(needs: Mapping[str, float]) -> str | None:
    """最迫切需求 = 满足度最低维；并列按马斯洛层次取低层（NEED_KEYS 顺序保证确定性）。"""
    best_key: str | None = None
    best_value: float | None = None
    for key in NEED_KEYS:
        value = needs.get(key)
        if not isinstance(value, int | float):
            continue
        if best_value is None or float(value) < best_value:
            best_key, best_value = key, float(value)
    return best_key


def build_seed_mental_state(override: object, *, include_needs: bool = True) -> dict[str, object]:
    """seed 用：默认基线情绪（及需求），允许 initial.yml status.mental_state 覆盖部分键。"""
    emotions = read_emotions(override)
    seed: dict[str, object] = {"emotions": emotions, "last_change": None}
    if include_needs:
        seed[NEEDS_KEY] = read_needs(override)
    return seed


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
    summary: dict[str, object] = {
        "mood_label": mood,
        "dominant_emotion": dominant,
        "valence": valence,
        "arousal": arousal,
        "last_change": mental.get("last_change"),
    }
    # 需求层（Phase 1.2 N2）：仅当 needs 数据存在时注入，旧 run 摘要不变。
    if isinstance(mental.get(NEEDS_KEY), dict):
        needs = read_needs(mental)
        need_key = dominant_need(needs)
        if need_key is not None:
            satisfaction = needs[need_key]
            summary["dominant_need"] = need_key
            summary["dominant_need_satisfaction"] = satisfaction
            summary["need_pressure"] = satisfaction < NEED_DEPRIVATION_LINE
    return summary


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
