from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Any

from app.evaluation.emotion_action import emotion_action_association
from app.protocol.simulation import DIRECTOR_EVENT_PREFIX
from app.sim.mental_state import derive_mental_state_summary

ACTION_TYPES = frozenset(
    {
        "move",
        "talk",
        "listen",
        "conversation_started",
        "conversation_joined",
        "work",
        "rest",
        "plan",
        "reflect",
    }
)
REJECTED_SUFFIX = "_rejected"


def _rounded(value: float) -> float:
    return round(value, 6)


def _action_type(event_type: str) -> tuple[str, bool] | None:
    rejected = event_type.endswith(REJECTED_SUFFIX)
    base_type = event_type[: -len(REJECTED_SUFFIX)] if rejected else event_type
    if base_type not in ACTION_TYPES:
        return None
    return base_type, rejected


def _normalized_entropy(counts: Counter[str]) -> float:
    if len(counts) <= 1:
        return 0.0
    total = sum(counts.values())
    entropy = -sum((count / total) * math.log2(count / total) for count in counts.values())
    return _rounded(entropy / math.log2(len(counts)))


def _actor_key(event: Mapping[str, Any]) -> str | None:
    payload = event.get("payload")
    if isinstance(payload, Mapping):
        for key in ("actor_agent_id", "actor_name"):
            value = payload.get(key)
            if value:
                return str(value)
    for key in ("actor_agent_id", "actor_name"):
        value = event.get(key)
        if value:
            return str(value)
    return None


def _action_metrics(timeline_events: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    event_type_counts: Counter[str] = Counter()
    action_type_counts: Counter[str] = Counter()
    attempts: list[tuple[int, int, str | None, str, bool]] = []

    for index, event in enumerate(timeline_events):
        event_type = str(event.get("event_type") or "")
        if event_type:
            event_type_counts[event_type] += 1
        resolved_action = _action_type(event_type)
        if resolved_action is None:
            continue
        base_type, rejected = resolved_action
        action_type_counts[base_type] += 1
        attempts.append(
            (
                int(event.get("tick_no") or 0),
                index,
                _actor_key(event),
                base_type,
                rejected,
            )
        )

    attempts.sort(key=lambda item: (item[0], item[1]))
    previous_by_actor: dict[str, str] = {}
    repeat_count = 0
    repeat_opportunities = 0
    for _, _, actor, action_type, _ in attempts:
        if actor is None:
            continue
        if actor in previous_by_actor:
            repeat_opportunities += 1
            if previous_by_actor[actor] == action_type:
                repeat_count += 1
        previous_by_actor[actor] = action_type

    rejected_count = sum(1 for *_, rejected in attempts if rejected)
    attempt_count = len(attempts)
    return {
        "accepted_count": attempt_count - rejected_count,
        "rejected_count": rejected_count,
        "attempt_count": attempt_count,
        "rejection_rate": _rounded(rejected_count / attempt_count) if attempt_count else 0.0,
        "unique_action_types": len(action_type_counts),
        "action_type_entropy": _normalized_entropy(action_type_counts),
        "consecutive_repeat_count": repeat_count,
        "consecutive_repeat_rate": (
            _rounded(repeat_count / repeat_opportunities) if repeat_opportunities else 0.0
        ),
        "action_type_counts": dict(sorted(action_type_counts.items())),
        "event_type_counts": dict(sorted(event_type_counts.items())),
    }


def _subject_alert_metrics(
    director_observation: Mapping[str, Any] | None,
    tick_samples: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    observation = director_observation or {}
    tracking_enabled = bool(observation.get("subject_alert_tracking_enabled", True))
    current_score = observation.get("subject_alert_score") if tracking_enabled else None
    scores = [
        float(sample["subject_alert_score"])
        for sample in tick_samples
        if tracking_enabled and sample.get("subject_alert_score") is not None
    ]
    if not scores and current_score is not None:
        scores = [float(current_score)]

    if not scores:
        return {
            "tracking_enabled": tracking_enabled,
            "current_score": None,
            "sample_count": 0,
            "start_score": None,
            "end_score": None,
            "max_step_change": None,
            "mean_abs_step_change": None,
        }

    changes = [abs(current - previous) for previous, current in pairwise(scores)]
    return {
        "tracking_enabled": tracking_enabled,
        "current_score": _rounded(float(current_score))
        if current_score is not None
        else _rounded(scores[-1]),
        "sample_count": len(scores),
        "start_score": _rounded(scores[0]),
        "end_score": _rounded(scores[-1]),
        "max_step_change": _rounded(max(changes)) if changes else 0.0,
        "mean_abs_step_change": _rounded(sum(changes) / len(changes)) if changes else 0.0,
    }


def _memory_metrics(memory_snapshots: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if not memory_snapshots:
        return {
            "snapshot_count": 0,
            "start_observed_count": None,
            "end_observed_count": None,
            "observed_delta": None,
            "capped": False,
            "capped_agent_ids": [],
        }

    snapshots = sorted(memory_snapshots, key=lambda item: int(item.get("tick_no") or 0))

    def total(snapshot: Mapping[str, Any]) -> int:
        counts = snapshot.get("observed_counts") or {}
        if not isinstance(counts, Mapping):
            return 0
        return sum(int(value) for value in counts.values())

    start_count = total(snapshots[0])
    end_count = total(snapshots[-1])
    capped_agent_ids = sorted(
        {
            str(agent_id)
            for snapshot in snapshots
            for agent_id in (snapshot.get("capped_agent_ids") or [])
        }
    )
    return {
        "snapshot_count": len(snapshots),
        "start_observed_count": start_count,
        "end_observed_count": end_count,
        "observed_delta": end_count - start_count,
        "capped": bool(capped_agent_ids),
        "capped_agent_ids": capped_agent_ids,
    }


def _snapshot_agents(snapshot: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    raw = snapshot.get("agents")
    return [entry for entry in raw if isinstance(entry, Mapping)] if isinstance(raw, list) else []


def _mental_state_enabled(mental_state_snapshots: Sequence[Mapping[str, Any]]) -> bool:
    """emotion_action 指标只在 run 实际开启 mental_state 时计算（情绪曾进入决策上下文）。"""
    return any(
        isinstance(entry.get("mental_state"), Mapping)
        for snapshot in mental_state_snapshots
        for entry in _snapshot_agents(snapshot)
    )


def _mental_state_metrics(
    mental_state_snapshots: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """情感层指标：valence 均值趋势、主导情绪分布、last_change 变化密度。

    快照格式：{"tick_no": int, "agents": [{"agent_id": str, "mental_state": dict | None}]}。
    """
    empty = {
        "snapshot_count": 0,
        "agent_count": 0,
        "valence_start_mean": None,
        "valence_end_mean": None,
        "dominant_emotion_distribution": {},
        "changed_agent_count": 0,
        "change_density": None,
    }
    if not mental_state_snapshots:
        return empty

    snapshots = sorted(mental_state_snapshots, key=lambda item: int(item.get("tick_no") or 0))

    def entries(snapshot: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        raw = snapshot.get("agents")
        return (
            [entry for entry in raw if isinstance(entry, Mapping)] if isinstance(raw, list) else []
        )

    def agent_entries(snapshot: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
        return {str(entry.get("agent_id")): entry for entry in entries(snapshot)}

    def summary_of(entry: Mapping[str, Any]) -> Mapping[str, Any] | None:
        mental_state = entry.get("mental_state")
        if not isinstance(mental_state, Mapping):
            return None
        return derive_mental_state_summary({"mental_state": dict(mental_state)})

    def last_change(entry: Mapping[str, Any]) -> object:
        mental_state = entry.get("mental_state")
        return mental_state.get("last_change") if isinstance(mental_state, Mapping) else None

    def mean_valence(agent_entries_map: dict[str, Mapping[str, Any]]) -> float | None:
        valences = [
            float(summary["valence"])
            for entry in agent_entries_map.values()
            if (summary := summary_of(entry)) is not None
        ]
        return _rounded(sum(valences) / len(valences)) if valences else None

    start_entries = agent_entries(snapshots[0])
    end_entries = agent_entries(snapshots[-1])
    agent_ids = sorted(set(start_entries) | set(end_entries))

    distribution: Counter[str] = Counter()
    changed_agent_count = 0
    for entry in end_entries.values():
        summary = summary_of(entry)
        if summary is None:
            continue
        dominant = summary.get("dominant_emotion")
        distribution[str(dominant or "none")] += 1
        if summary.get("last_change"):
            changed_agent_count += 1

    change_count = 0
    transitions = 0
    for previous_snapshot, current_snapshot in pairwise(snapshots):
        previous_entries = agent_entries(previous_snapshot)
        for agent_id, entry in agent_entries(current_snapshot).items():
            if agent_id not in previous_entries:
                continue
            transitions += 1
            if last_change(previous_entries[agent_id]) != last_change(entry):
                change_count += 1

    return {
        "snapshot_count": len(snapshots),
        "agent_count": len(agent_ids),
        "valence_start_mean": mean_valence(start_entries),
        "valence_end_mean": mean_valence(end_entries),
        "dominant_emotion_distribution": dict(sorted(distribution.items())),
        "changed_agent_count": changed_agent_count,
        "change_density": (
            _rounded(change_count / transitions) if transitions and change_count else 0.0
        ),
    }


def _performance_metrics(tick_samples: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    durations = sorted(
        float(sample["duration_seconds"])
        for sample in tick_samples
        if sample.get("duration_seconds") is not None
    )
    if not durations:
        return {
            "sample_count": 0,
            "mean_tick_seconds": None,
            "p95_tick_seconds": None,
        }
    p95_index = max(0, math.ceil(0.95 * len(durations)) - 1)
    return {
        "sample_count": len(durations),
        "mean_tick_seconds": _rounded(sum(durations) / len(durations)),
        "p95_tick_seconds": _rounded(durations[p95_index]),
    }


def build_run_quality_report(
    *,
    run: Mapping[str, Any],
    timeline_events: Sequence[Mapping[str, Any]],
    director_observation: Mapping[str, Any] | None = None,
    tick_samples: Sequence[Mapping[str, Any]] = (),
    memory_snapshots: Sequence[Mapping[str, Any]] = (),
    mental_state_snapshots: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Build a deterministic, JSON-serializable quality report from API snapshots."""
    ticks = sorted({int(event.get("tick_no") or 0) for event in timeline_events})
    action_metrics = _action_metrics(timeline_events)
    director_event_count = sum(
        1
        for event in timeline_events
        if str(event.get("event_type") or "").startswith(DIRECTOR_EVENT_PREFIX)
        and not str(event.get("event_type") or "").endswith(REJECTED_SUFFIX)
    )
    evaluated_tick_count = int(run.get("current_tick") or 0) or len(ticks)
    run_fields = ("id", "name", "scenario_type", "current_tick", "tick_minutes")

    return {
        "schema_version": 1,
        "run": {key: run.get(key) for key in run_fields if key in run},
        "window": {
            "tick_from": ticks[0] if ticks else None,
            "tick_to": ticks[-1] if ticks else None,
            "distinct_ticks": len(ticks),
            "event_count": len(timeline_events),
        },
        "actions": action_metrics,
        "director": {
            "event_count": director_event_count,
            "events_per_tick": (
                _rounded(director_event_count / evaluated_tick_count)
                if evaluated_tick_count
                else 0.0
            ),
        },
        "subject_alert": _subject_alert_metrics(director_observation, tick_samples),
        "memory": _memory_metrics(memory_snapshots),
        "mental_state": _mental_state_metrics(mental_state_snapshots),
        "emotion_action": emotion_action_association(
            timeline_events,
            enabled=_mental_state_enabled(mental_state_snapshots),
        ),
        "performance": _performance_metrics(tick_samples),
    }
