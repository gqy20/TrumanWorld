from shutil import copytree
from unittest.mock import AsyncMock, Mock

import pytest
from mcp.types import CallToolRequest, CallToolRequestParams

from app.agent.capabilities import DecisionTools
from app.agent.memory_cache import MemoryCache
from app.agent.memory_mcp_server_cached import create_memory_mcp_server_cached
from app.agent.runtime import RuntimeContext
from app.cognition.claude.decision_provider import ClaudeSDKDecisionProvider
from app.infra.settings import get_settings

WORK = dict(
    run_id="r",
    scenario_id="narrative_world",
    agent_id="r-alice",
    occupation="barista",
    location_id="r-cafe",
    task="work",
)


def test_recall_matches_legacy_and_intersects_filters():
    first = dict(tick_no=8, summary="Tea", location_id="r-cafe", related_agent_id="bob")
    second = dict(first, tick_no=5, importance=1)
    third = dict(first, tick_no=3, location_id="park", related_agent_id="eve")
    rows = [first, second, third]
    cache = MemoryCache({"all": rows, "about_others": {"bob": rows[:2]}})
    assert cache.recall() == cache.get_recent_memories()
    assert cache.recall(query="TEA") == cache.search_memories("tea", category="all")
    assert cache.recall(person_id="bob") == cache.get_memories_about_agent("bob")
    assert cache.recall(location_id="park") == cache.get_memories_by_location("park")
    assert cache.recall(
        person_id="bob", location_id="r-cafe", query="tea", since_tick=5, limit=1
    ) == [second]
    assert cache.recall(person_id="eve", location_id="r-cafe") == []
    assert cache.recall(person_id="eve", since_tick=4) == []


@pytest.mark.parametrize(
    "args",
    [
        {"agent_id": "eve"},
        {"limit": True},
        {"limit": 0},
        {"limit": 11},
        {"since_tick": -1},
        {"location_id": ""},
        {"query": " "},
        {"query": "x" * 129},
    ],
)
def test_recall_validates_and_redacts(args):
    tools = DecisionTools(MemoryCache(), budget=1)
    assert tools.call("recall", args) == "error:invalid_arguments"
    assert tools.call("recall", {}) == "error:budget_exhausted"
    assert tools.trace[0] == {"name": "recall", "status": "invalid_arguments", "result_chars": 0}


@pytest.mark.parametrize(
    "changes",
    [
        {"run_id": "other"},
        {"agent_id": "r-eve"},
        {"location_id": "other-cafe"},
        {"occupation": "actor"},
        {"task": "rest"},
        {"scenario_id": "../narrative_world"},
    ],
)
def test_skill_authorization_rechecked_on_call(changes):
    tools = DecisionTools(MemoryCache(), **(WORK | changes))
    assert [t.name for t in tools.definitions()] == ["recall"]
    assert tools.skills() == []
    assert tools.call("load_skill", {"skill_id": "barista"}) == "error:denied"
    assert (
        tools.call("read_reference", {"skill_id": "barista", "reference_id": "menu"})
        == "error:denied"
    )


async def test_seeded_alice_has_skill_at_mapped_workplace(db_session):
    from app.scenario.run_snapshot import frozen_run
    from app.sim.service import SimulationService
    from app.store.models import Agent
    from tests.factories import make_run

    run = make_run("real-seed", scenario_type="narrative_world")
    db_session.add(run)
    await db_session.commit()
    await SimulationService(db_session).seed_demo_run(run.id)
    alice = await db_session.get(Agent, "real-seed-alice")
    assert alice.occupation == "咖啡师"
    assert alice.current_location_id == "real-seed-cafe"
    with frozen_run(run):
        tools = DecisionTools(
            MemoryCache(),
            run_id=run.id,
            scenario_id=run.scenario_type,
            agent_id=alice.id,
            location_id=alice.current_location_id,
            occupation=alice.occupation,
            task="work",
        )
        assert tools.skills()[0]["id"] == "barista"


def test_skill_references_are_validated_and_frozen(tmp_path):
    from app.agent.config_loader import AgentConfigLoader
    from app.scenario.run_snapshot import freeze_configuration, frozen_run
    from tests.factories import make_run

    source = get_settings().project_root / "scenarios/narrative_world"
    bundle = copytree(source, tmp_path / "narrative_world")
    directory = bundle / "agents/alice"
    menu = directory / "skills/barista/menu.md"
    menu.write_text("frozen menu", encoding="utf-8")
    run = make_run("r", scenario_type="narrative_world")
    freeze_configuration(run, bundle)
    menu.unlink()
    with pytest.raises(ValueError, match="Invalid barista resource"):
        AgentConfigLoader().load(directory / "agent.yml")
    with frozen_run(run):
        tools = DecisionTools(MemoryCache(), **WORK)
        tools.call("load_skill", {"skill_id": "barista"})
        assert (
            tools.call("read_reference", {"skill_id": "barista", "reference_id": "menu"})
            == "frozen menu"
        )


def test_alice_can_read_only_declared_resources_after_loading():
    tools = DecisionTools(MemoryCache(), **WORK, budget=6)
    assert tools.skills()[0]["id"] == "barista"
    skill = {"skill_id": "barista"}
    menu = {**skill, "reference_id": "menu"}
    assert tools.call("read_reference", menu) == "error:denied"
    assert tools.call("load_skill", {"skill_id": "../alice"}) == "error:invalid_arguments"
    assert "复述订单" in tools.call("load_skill", skill)
    assert (
        tools.call("read_reference", {**menu, "reference_id": "../../agent.yml"})
        == "error:invalid_arguments"
    )
    assert "拿铁" in tools.call("read_reference", menu)
    assert tools.call("sensitive", {}) == "error:denied"
    assert "sensitive" not in repr(tools.trace)
    assert "拿铁" not in repr(tools.trace)


async def test_legacy_mcp_still_supports_all_five_tools():
    row = {"summary": "tea", "related_agent_id": "bob", "location_id": "cafe"}
    cache = MemoryCache(
        {
            "all": [row],
            "short_term": [row],
            "long_term": [row],
            "about_others": {"bob": [row]},
        }
    ).with_working_memory({"current_focus": "tea"})
    server = create_memory_mcp_server_cached(cache)
    for name, arguments in (
        ("search_memories", {"query": "tea"}),
        ("get_recent_memories", {}),
        ("get_memories_about_agent", {"other_agent_id": "bob"}),
        ("get_memories_by_location", {"location_id": "cafe"}),
        ("get_working_memory", {}),
    ):
        request = CallToolRequest(params=CallToolRequestParams(name=name, arguments=arguments))
        result = await server.request_handlers[CallToolRequest](request)
        assert "tea" in result.root.content[0].text


async def test_mcp_is_bound_to_current_cache_and_uses_local_budget():
    cache = MemoryCache({"all": [{"summary": "private"}]})
    tools = DecisionTools(cache, budget=1)
    with pytest.raises(ValueError):
        create_memory_mcp_server_cached(MemoryCache(), tools=tools)
    server = create_memory_mcp_server_cached(cache, tools=tools)
    request = CallToolRequest(params=CallToolRequestParams(name="recall", arguments={}))
    result = await server.request_handlers[CallToolRequest](request)
    assert result.root.content[0].text == cache.format_for_display(cache.recall())
    assert tools.call("recall", {}) == "error:budget_exhausted"
    assert "private" not in repr(tools.trace)


async def test_warmed_client_does_not_replace_current_memory_tools():
    pool = Mock()
    pool.is_warmed_up.return_value = True
    provider = ClaudeSDKDecisionProvider(get_settings(), connection_pool=pool)
    provider._decide_with_query = AsyncMock()
    invocation = Mock(run_id="r", agent_id="r-alice", max_budget_usd=1, max_turns=4, session_id="s")
    cache = MemoryCache()
    cache.decision_tools = DecisionTools(cache)
    context = RuntimeContext(memory_cache=cache)
    await provider.decide(invocation, context)
    provider._decide_with_query.assert_awaited_once_with(invocation, runtime_ctx=context)
    options = provider._build_sdk_options(invocation, context)
    assert options.strict_mcp_config
    assert options.tools == []
    assert options.allowed_tools == ["mcp__trumanworld-memory__recall"]
