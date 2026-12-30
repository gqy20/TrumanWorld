"""Run-local decision diagnostics. Store only aggregate counts, never resident inputs."""

from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class SocialPolicy:
    multi_peer: bool = True
    rank_reports: bool = False
    report_weight: int = 56
    motives: bool = True
    decay: bool = False
    visits: bool = True
    repeat_weight: int = 48
    ordinary_topics: bool = True
    follow_up: bool = True


DEFAULT_POLICY = SocialPolicy()
policy = ContextVar("social_policy", default=DEFAULT_POLICY)
_counts: ContextVar[Counter | None] = ContextVar("social_counts", default=None)


def trace(reason: str, count: int = 1):
    counts = _counts.get()
    if counts is not None:
        counts[reason] += count


@contextmanager
def observe():
    counts = Counter()
    token = _counts.set(counts)
    try:
        yield counts
    finally:
        _counts.reset(token)


def cooling_down(world, peer=None):
    return any(
        (peer is None or m.get("related_agent_id") == peer)
        and m.get("location_id") == world.get("current_location_id")
        and 0
        <= (world.get("current_tick", 0) - m.get("tick_no", -10)) * world.get("tick_minutes", 5)
        < 20
        and m.get("event_type") in ("speech", "talk")
        for m in world.get("recent_memories", [])
    )
