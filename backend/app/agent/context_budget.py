"""Bound the dynamic JSON, after scenario visibility filtering and before rendering."""

import json
from typing import Any

LIMITS = {"reactor": 16000, "planner": 20000, "reflector": 24000}


def size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, default=str))


def pack_context(context: dict, task: str, report: dict | None = None) -> dict:
    limit = LIMITS[task]
    seen: set[tuple[str, str]] = set()
    dropped = 0

    def compact(value, key=""):
        nonlocal dropped
        if isinstance(value, dict):
            return {k: compact(v, k) for k, v in value.items()}
        if isinstance(value, list):
            rows = []
            for row in value:
                if key in {
                    "recent_memories",
                    "recent_events",
                    "daily_events",
                    "recent",
                } and isinstance(row, dict):
                    identity = row.get("id") or row.get("event_id")
                    kind = "event" if key.endswith("events") else "memory"
                    if identity:
                        token = kind, str(identity)
                        if token in seen:
                            dropped += 1
                            continue
                        seen.add(token)
                rows.append(compact(row))
            return rows
        return value

    packed = compact(context)
    original = size(context)
    # Trim entire tail records first. Never cut a serialized ID or JSON object in half.
    world = packed.get("world", {})
    memory = packed.get("memory", {})
    for owner, key in (
        (world, "market_summary"),
        (world, "available_activities"),
        (packed, "daily_events"),
        (packed, "recent_events"),
        (memory, "recent"),
        (packed, "recent_memories"),
        (world, "recent_memories"),
    ):
        rows = owner.get(key) if isinstance(owner, dict) else None
        if isinstance(rows, list) and size(packed) > limit:
            excess = size(packed) - limit
            while len(rows) > 1 and excess > 0:
                excess -= size(rows.pop()) + 2
                dropped += 1
    if size(packed) > limit:
        for owner, keep in (
            (
                world,
                {"current_goal", "current_location_id", "self_status", "pending_reply", "skills"},
            ),
            (packed, {"task", "agent_id", "agent_name", "world_role", "occupation", "world"}),
        ):
            if not isinstance(owner, dict):
                continue
            for k in sorted(owner, key=lambda k: size(owner[k]), reverse=True):
                if size(packed) <= limit:
                    break
                if k not in keep:
                    del owner[k]
                    dropped += 1
    if size(packed) > limit:
        raise ValueError("Core decision context exceeds task budget")
    if report is not None:
        report.update(
            context_chars=size(packed),
            original_chars=original,
            budget_chars=limit,
            dropped=dropped,
            growth_ids=[
                r["id"]
                for r in packed.get("world", {}).get("growth", [])
                if isinstance(r, dict) and r.get("id")
            ],
            memory_ids=[
                r["id"]
                for r in packed.get("world", {}).get("recent_memories", [])
                if isinstance(r, dict) and r.get("id")
            ],
            observations=[
                r.get("id") or r.get("event_id") or r.get("tick_no")
                for r in packed.get("recent_events", [])
                if isinstance(r, dict)
            ],
        )
    return packed
