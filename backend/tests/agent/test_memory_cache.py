"""Tests for MemoryCache - in-memory memory query for MCP tools."""

from app.agent.memory_cache import MemoryCache


def test_format_memory_result_handles_empty_and_populated_records():
    cache = MemoryCache()
    assert cache.format_for_display([]) == "没有找到相关记忆。"

    formatted = cache.format_for_display(
        [
            {
                "tick_no": 5,
                "memory_category": "long_term",
                "summary": "Talked with Bob",
                "related_agent_name": "Bob",
            }
        ]
    )

    assert "找到以下记忆：" in formatted
    assert "[Tick 5] [long_term] Talked with Bob" in formatted
    assert "相关人物: Bob" in formatted


def test_recall_ranks_summary_and_content_across_categories():
    rows = [
        dict(id="a", content="Cafe", importance=0.2, tick_no=2),
        dict(id="b", summary="CAFE", importance=0.8, tick_no=1),
        dict(id="c", content="cafe", importance=0.2, tick_no=3),
    ]
    cache = MemoryCache({"all": rows})
    assert [m["id"] for m in cache.recall(query="cafe")] == ["b", "c", "a"]
    assert cache.recall(query="missing") == []
    assert cache.recent(2) == rows[:2]
    assert MemoryCache().recall() == []
