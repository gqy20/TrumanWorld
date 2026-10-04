"""情绪-动作联结指标（run_quality P2，MENTAL_STATE_BASELINE_RUN.md §4bis）。

聚合熵对"情绪→行为"耦合太钝（v3 每档 2 组显示分布差异在方差内）；本模块
逐 (居民, tick) 联结"决策前情绪 × 当 tick 实际动作"：决策上下文在 tick
开始时读取 Agent.status，即上一 tick 更新后的情绪，因此联结的是
"LLM 看到的状态 → 它的选择"。

情绪轨迹由确定性动力学从事件流回放（基线起步）。已知近似：回放不包含
日界反思 mood 的对账锚点，误差集中在跨日后的最初数 tick。

事件为 Mapping 形态（API 快照或 ORM 转换），复用 app.sim.mental_state
的分类与参与人判定（双形态兼容）。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from app.sim import mental_state as ms

CHOSEN_ACTION_TYPES = ("move", "talk", "work", "rest")


def replay_emotion_trajectories(
    events: Sequence[Mapping[str, Any]],
    agent_ids: Sequence[str],
) -> dict[str, list[dict[str, float]]]:
    """从事件流回放每居民每 tick 的情绪状态（确定性，基线起步）。"""
    ordered_ticks = sorted({int(event.get("tick_no") or 0) for event in events})
    events_by_tick: dict[int, list[Mapping[str, Any]]] = {}
    for event in events:
        events_by_tick.setdefault(int(event.get("tick_no") or 0), []).append(event)

    emotions = {agent_id: dict(ms.BASELINE_EMOTIONS) for agent_id in agent_ids}
    trajectories = {agent_id: [] for agent_id in agent_ids}
    for tick_no in ordered_ticks:
        tick_events = events_by_tick.get(tick_no, [])
        triggers: dict[str, list[str]] = {agent_id: [] for agent_id in agent_ids}
        for event in tick_events:
            trigger = ms.classify_mental_state_trigger(event)
            if trigger is None:
                continue
            for agent_id in sorted(ms.involved_agent_ids(event)):
                if agent_id in triggers:
                    triggers[agent_id].append(trigger)
        for agent_id in agent_ids:
            emotions[agent_id] = ms.advance_emotions(emotions[agent_id], triggers[agent_id])
            trajectories[agent_id].append(dict(emotions[agent_id]))
    return trajectories


def _action_group(event_type: str) -> str | None:
    base = event_type[: -len("_rejected")] if event_type.endswith("_rejected") else event_type
    return base if base in CHOSEN_ACTION_TYPES else None


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    if n < 3:
        return 0.0
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    if var_x == 0 or var_y == 0:
        return 0.0
    return round(cov / (var_x * var_y) ** 0.5, 3)


def emotion_action_association(
    events: Sequence[Mapping[str, Any]],
    *,
    enabled: bool,
) -> dict[str, Any]:
    """逐居民情绪-动作联结统计；enabled=False（mental_state 未开启）时跳过。"""
    if not enabled:
        return {"enabled": False, "sample_count": 0}
    agent_ids = sorted({agent_id for event in events for agent_id in ms.involved_agent_ids(event)})
    trajectories = replay_emotion_trajectories(events, agent_ids)
    ordered_ticks = sorted({int(event.get("tick_no") or 0) for event in events})
    tick_index = {tick_no: index for index, tick_no in enumerate(ordered_ticks)}

    samples: list[dict[str, Any]] = []
    for event in events:
        # 动作选择只归因 actor：talk 的目标方是被动卷入，不算它的选择
        actor_id = event.get("actor_agent_id") or (event.get("payload") or {}).get("agent_id")
        group = _action_group(str(event.get("event_type") or ""))
        if group is None or actor_id not in trajectories:
            continue
        index = tick_index.get(int(event.get("tick_no") or 0), 0)
        for agent_id in [actor_id]:
            before = (
                dict(ms.BASELINE_EMOTIONS)
                if index == 0
                else dict(trajectories[agent_id][index - 1])
            )
            summary = ms.derive_mental_state_summary({"mental_state": {"emotions": before}})
            samples.append(
                {
                    "agent_id": agent_id,
                    "action": group,
                    "valence": float(summary["valence"]),
                    "arousal": float(summary["arousal"]),
                    "mood": str(summary["mood_label"]),
                }
            )

    if not samples:
        return {"enabled": True, "sample_count": 0}

    by_action: dict[str, list[dict[str, Any]]] = {}
    for sample in samples:
        by_action.setdefault(sample["action"], []).append(sample)
    per_action = {
        action: {
            "n": len(items),
            "mean_valence": round(sum(item["valence"] for item in items) / len(items), 3),
            "mean_arousal": round(sum(item["arousal"] for item in items) / len(items), 3),
        }
        for action, items in sorted(by_action.items())
    }
    valences = [sample["valence"] for sample in samples]
    arousals = [sample["arousal"] for sample in samples]

    def _indicator(action: str) -> list[float]:
        return [1.0 if sample["action"] == action else 0.0 for sample in samples]

    mood_actions: dict[str, Counter[str]] = {}
    for sample in samples:
        mood_actions.setdefault(sample["mood"], Counter())[sample["action"]] += 1
    action_rate_by_mood = {
        mood: {
            "n": sum(counter.values()),
            **{
                action: round(count / sum(counter.values()), 3)
                for action, count in counter.most_common()
            },
        }
        for mood, counter in sorted(mood_actions.items())
    }
    return {
        "enabled": True,
        "sample_count": len(samples),
        "per_action": per_action,
        "action_rate_by_mood": action_rate_by_mood,
        "correlations": {
            "arousal_vs_talk": _pearson(arousals, _indicator("talk")),
            "valence_vs_talk": _pearson(valences, _indicator("talk")),
            "arousal_vs_rest": _pearson(arousals, _indicator("rest")),
            "valence_vs_rest": _pearson(valences, _indicator("rest")),
            "arousal_vs_move": _pearson(arousals, _indicator("move")),
        },
    }
