"""Memory cache for in-process MCP tools.

This module provides a memory cache implementation that allows MCP tools
to query agent memories without creating database sessions, avoiding
greenlet conflicts with anyio task groups.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from app.agent.capabilities import DecisionTools


Filter = Annotated[str, Field(min_length=1, max_length=128)]


class Recall(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    person_id: Filter | None = None
    query: Filter | None = None
    location_id: Filter | None = None
    since_tick: int | None = Field(None, ge=0)
    limit: int = Field(5, ge=1, le=10)


class MemoryCache:
    """In-memory cache for agent memories.

    This cache is pre-loaded during Phase 1 (read_session) and used
    during Phase 2 (SDK calls) to avoid creating AsyncSession in
    anyio task groups, which causes greenlet_spawn conflicts.
    """

    def __init__(self, cache_data: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self._cache = cache_data or {}
        self.decision_tools: DecisionTools | None = None

    @property
    def agreeableness(self):
        return next(iter(self._cache.get("preferences", [])), {}).get("agreeableness", 0.5)

    @property
    def growth(self):
        return self._cache.get("growth", [])

    @property
    def last_outing(self):
        return next(iter(self._cache.get("last_outing", [])), None)

    def shared_topics(self, day: str) -> dict[str, dict]:
        from app.sim.shared_topics import QUESTIONS

        return {
            row["related_agent_id"]: {
                "topic": row["content"],
                "venue": row["location_id"],
                "name": row["name"],
            }
            for row in self._cache.get("shared_topics", [])
            if row["day"] == day and row["content"] in QUESTIONS
        }

    def work_tip(self, location_id: str | None, peer: str) -> str | None:
        from app.sim.knowledge import choose_account, public_tip

        return public_tip(choose_account(self._cache.get("work_evidence", []), location_id, peer))

    def recent(self, limit: int):
        return self._cache.get("all", [])[:limit]

    @staticmethod
    def _memory_score(memory: dict[str, Any]) -> tuple[float, float, int]:
        return (
            float(memory.get("importance") or 0.0),
            float(memory.get("self_relevance") or 0.0),
            int(memory.get("tick_no") or 0),
        )

    def recall(
        self,
        *,
        person_id: str | None = None,
        query: str | None = None,
        location_id: str | None = None,
        since_tick: int | None = None,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """Filter this resident's snapshot. A person is a subject, never the reader."""
        filters = Recall(
            person_id=person_id,
            query=query,
            location_id=location_id,
            since_tick=since_tick,
            limit=limit,
        )
        memories = [
            m
            for m in [
                *self._cache.get("all", []),
                *(
                    {**r, "memory_category": r["kind"], "summary": r["content"]}
                    for r in self.growth
                ),
            ]
            if (filters.person_id is None or m.get("related_agent_id") == filters.person_id)
            and (filters.location_id is None or m.get("location_id") == filters.location_id)
            and (filters.since_tick is None or (m.get("tick_no") or 0) >= filters.since_tick)
        ]
        if filters.query:
            memories = self._search(memories, filters.query)
        return memories[: filters.limit]

    def _search(self, memories: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
        query_lower = query.lower()

        # Collect matching memories with their importance scores
        matching = []
        for mem in memories:
            content = (mem.get("content") or "").lower()
            summary = (mem.get("summary") or "").lower()
            if query_lower in content or query_lower in summary:
                matching.append(mem)

        # Sort by importance (descending), then by tick_no (most recent first)
        matching.sort(key=lambda m: self._memory_score(m), reverse=True)

        return matching

    def format_for_display(self, memories: list[dict[str, Any]]) -> str:
        """Format memory records for display to agent.

        Args:
            memories: List of memory records

        Returns:
            Formatted string for display
        """
        if not memories:
            return "没有找到相关记忆。"

        lines = ["找到以下记忆："]
        for i, mem in enumerate(memories, 1):
            tick_info = f"Tick {mem.get('tick_no', '?')}"
            category_info = mem.get("memory_category", "unknown")
            summary = mem.get("summary") or mem.get("content", "")[:50]
            lines.append(f"{i}. [{tick_info}] [{category_info}] {summary}")
            if mem.get("related_agent_name"):
                lines.append(f"   相关人物: {mem['related_agent_name']}")

        return "\n".join(lines)
