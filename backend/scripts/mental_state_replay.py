"""心智状态情感层离线回放校准器（MENTAL_STATE_BASELINE_RUN.md §4 调参）。

用数据库里真实 run 的完整事件流，离线重放情绪动力学并计算验收指标，
不消耗任何 LLM 额度。用法（在 backend/ 下）：

    uv run python scripts/mental_state_replay.py <run_id> [--sweep]

指标定义见 _metrics：信息区间占比（不顶格不死寂）、mood 多样性、
显著事件后的峰值响应。--sweep 对 α 与衰减因子做网格搜索。
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.evaluation.emotion_action import emotion_action_association
from app.infra.db import async_engine
from app.sim import mental_state as ms
from app.store.models import Agent, Event

# 显著事件 -> 检查的情绪（用于峰值响应指标）
SIGNIFICANT_PEAK_EMOTIONS = {"governance_warn": "fear", "rejected": "sadness"}

OLD_DYNAMICS_DELTAS = {  # v2 实验（饱和问题）使用的旧线性增量表，仅作对照
    "social": {"joy": 0.05, "sadness": -0.03, "fear": -0.02, "anger": -0.02, "arousal": 0.02},
    "listen": {"joy": 0.05, "sadness": -0.03, "fear": -0.02, "anger": -0.02, "arousal": 0.02},
    "rejected": {"joy": -0.04, "sadness": 0.06, "fear": 0.01, "anger": 0.05, "arousal": 0.04},
    "governance_warn": {"joy": -0.05, "sadness": 0.02, "fear": 0.1, "anger": 0.06, "arousal": 0.06},
    "governance_notice": {"fear": 0.02, "arousal": 0.01},
    "director": {"fear": 0.03, "arousal": 0.05},
    "work": {"joy": 0.01, "arousal": -0.01},
    "rest": {"joy": 0.02, "arousal": -0.05},
    "move": {"arousal": 0.01},
}


def _advance_old(emotions: dict[str, float], triggers: Sequence[str]) -> dict[str, float]:
    """旧线性增量动力学（衰减 0.985/0.97 + 逐事件叠加），作对照列。"""
    next_emotions = dict(emotions)
    for key in ms.EMOTION_KEYS:
        if key == "arousal":
            next_emotions[key] = 0.3 + (next_emotions[key] - 0.3) * 0.97
        else:
            next_emotions[key] *= 0.985
    for trigger in triggers:
        for key, delta in OLD_DYNAMICS_DELTAS.get(trigger, {}).items():
            next_emotions[key] += delta
    return {key: round(min(1.0, max(0.0, value)), 4) for key, value in next_emotions.items()}


async def _load_run(run_id: str) -> tuple[list[str], dict[int, list[Event]]]:
    async with AsyncSession(async_engine) as session:
        agents = await session.execute(select(Agent).where(Agent.run_id == run_id))
        agent_ids = sorted(agent.id for agent in agents.scalars())
        result = await session.execute(
            select(Event)
            .where(Event.run_id == run_id)
            .order_by(Event.tick_no.asc(), Event.created_at.asc(), Event.id.asc())
        )
        events_by_tick: dict[int, list[Event]] = {}
        for event in result.scalars():
            events_by_tick.setdefault(event.tick_no, []).append(event)
    await async_engine.dispose()
    return agent_ids, events_by_tick


def _replay(
    agent_ids: list[str],
    events_by_tick: dict[int, list[Event]],
    advance,
) -> dict[str, list[dict[str, float]]]:
    trajectories = {agent_id: [] for agent_id in agent_ids}
    emotions = {agent_id: dict(ms.BASELINE_EMOTIONS) for agent_id in agent_ids}
    for tick_no in sorted(events_by_tick):
        triggers: dict[str, list[str]] = {agent_id: [] for agent_id in agent_ids}
        for event in events_by_tick[tick_no]:
            trigger = ms.classify_mental_state_trigger(event)
            if trigger is None:
                continue
            for agent_id in ms.involved_agent_ids(event):
                if agent_id in emotions:
                    triggers[agent_id].append(trigger)
        for agent_id in agent_ids:
            emotions[agent_id] = advance(emotions[agent_id], triggers[agent_id])
            trajectories[agent_id].append(dict(emotions[agent_id]))
    return trajectories


def _metrics(trajectories: dict[str, list[dict[str, float]]]) -> dict[str, object]:
    total = 0
    in_band = 0
    pegged = 0
    mood_counter: Counter[str] = Counter()
    for samples in trajectories.values():
        for emotions in samples:
            total += 1
            basic = [emotions[key] for key in ("joy", "sadness", "fear", "anger")]
            # 信息区间看主导情绪：既不死寂（<0.05）也不顶格（>0.9）
            if 0.05 <= max(basic) <= 0.9:
                in_band += 1
            if max(basic) >= 0.95:
                pegged += 1
            mood_counter[
                ms.derive_mental_state_summary({"mental_state": {"emotions": emotions}})[
                    "mood_label"
                ]
            ] += 1
    dominant = Counter()
    for samples in trajectories.values():
        for emotions in samples:
            basic = {key: emotions[key] for key in ("joy", "sadness", "fear", "anger")}
            dominant[max(basic, key=basic.get) if any(basic.values()) else "none"] += 1
    return {
        "samples": total,
        "in_band_pct": round(100.0 * in_band / total, 1) if total else 0.0,
        "pegged_pct": round(100.0 * pegged / total, 1) if total else 0.0,
        "mood_labels": dict(mood_counter.most_common()),
        "mood_diversity": len(mood_counter),
        "dominant_emotions": dict(dominant.most_common()),
    }


def _peak_metrics(
    agent_ids: list[str],
    events_by_tick: dict[int, list[Event]],
    trajectories: dict[str, list[dict[str, float]]],
) -> dict[str, float]:
    """显著事件（治理警告/被拒）发生当 tick 的对应情绪值。"""
    peaks: list[float] = []
    for tick_no, events in events_by_tick.items():
        for event in events:
            trigger = ms.classify_mental_state_trigger(event)
            emotion = SIGNIFICANT_PEAK_EMOTIONS.get(trigger or "")
            if emotion is None:
                continue
            for agent_id in ms.involved_agent_ids(event):
                if agent_id not in trajectories:
                    continue
                tick_index = sorted(events_by_tick).index(tick_no)
                if 0 <= tick_index < len(trajectories[agent_id]):
                    peaks.append(trajectories[agent_id][tick_index][emotion])
    if not peaks:
        return {"peak_count": 0, "mean_peak": 0.0}
    return {"peak_count": len(peaks), "mean_peak": round(sum(peaks) / len(peaks), 3)}


def _run_config(run_id: str, label: str, advance, agent_ids, events_by_tick) -> dict[str, object]:
    trajectories = _replay(agent_ids, events_by_tick, advance)
    metrics = _metrics(trajectories)
    metrics.update(_peak_metrics(agent_ids, events_by_tick, trajectories))
    metrics["label"] = label
    metrics["run_id"] = run_id
    return metrics


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("--sweep", action="store_true", help="对 α 与衰减因子网格搜索")
    parser.add_argument("--actions", action="store_true", help="输出情绪-动作联结分析")
    args = parser.parse_args()

    agent_ids, events_by_tick = await _load_run(args.run_id)
    total_events = sum(len(events) for events in events_by_tick.values())
    print(
        f"run={args.run_id} agents={len(agent_ids)} ticks={len(events_by_tick)} events={total_events}"
    )
    if not events_by_tick:
        print("no events; nothing to replay")
        return

    current = _run_config(
        args.run_id,
        "new(α=0.5, decay=0.8/0.85, calibrated)",
        ms.advance_emotions,
        agent_ids,
        events_by_tick,
    )
    old = _run_config(
        args.run_id, "old(v2 linear deltas, saturated)", _advance_old, agent_ids, events_by_tick
    )
    for metrics in (old, current):
        print(
            f"\n[{metrics['label']}] in_band={metrics['in_band_pct']}% pegged={metrics['pegged_pct']}% "
            f"mood_diversity={metrics['mood_diversity']} moods={metrics['mood_labels']} "
            f"peaks={metrics['peak_count']}@{metrics['mean_peak']}"
        )
        print(f"  dominant: {metrics['dominant_emotions']}")

    if args.actions:
        flat_events = [
            {
                "tick_no": event.tick_no,
                "event_type": event.event_type,
                "actor_agent_id": event.actor_agent_id,
                "target_agent_id": event.target_agent_id,
                "payload": event.payload or {},
            }
            for tick_events in events_by_tick.values()
            for event in tick_events
        ]
        metrics = emotion_action_association(flat_events, enabled=True)
        print(f"\n=== emotion-action association ({args.run_id}) ===")
        print(f"samples: {metrics['sample_count']}")
        for action, stats in metrics["per_action"].items():
            print(
                f"  {action:<6} n={stats['n']:<4} valence={stats['mean_valence']:+.3f} "
                f"arousal={stats['mean_arousal']:.3f}"
            )
        print(
            f"  action_rate_by_mood: {json.dumps(metrics['action_rate_by_mood'], ensure_ascii=False)}"
        )
        print(f"  correlations: {metrics['correlations']}")

    if not args.sweep:
        return

    print("\n=== sweep (alpha x emotion_decay) ===")
    print(
        f"{'alpha':>6} {'decay':>6} {'in_band%':>9} {'pegged%':>8} {'moods':>6} {'mean_peak':>10}"
    )
    original = (ms.EMOTION_APPROACH_ALPHA, ms.EMOTION_DECAY_FACTOR, ms.AROUSAL_DECAY_FACTOR)
    for alpha in (0.2, 0.35, 0.5):
        for decay in (0.7, 0.8, 0.9):
            ms.EMOTION_APPROACH_ALPHA = alpha
            ms.EMOTION_DECAY_FACTOR = decay
            ms.AROUSAL_DECAY_FACTOR = min(0.95, decay + 0.05)
            metrics = _run_config(
                args.run_id, "sweep", ms.advance_emotions, agent_ids, events_by_tick
            )
            print(
                f"{alpha:>6} {decay:>6} {metrics['in_band_pct']:>9} "
                f"{metrics['pegged_pct']:>8} {metrics['mood_diversity']:>6} {metrics['mean_peak']:>10}"
            )
    ms.EMOTION_APPROACH_ALPHA, ms.EMOTION_DECAY_FACTOR, ms.AROUSAL_DECAY_FACTOR = original


if __name__ == "__main__":
    asyncio.run(main())
