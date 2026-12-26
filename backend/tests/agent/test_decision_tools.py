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


def test_recall_orders_and_intersects_filters():
    first = dict(tick_no=8, summary="Tea", location_id="r-cafe", related_agent_id="bob")
    second = dict(first, tick_no=5, importance=1)
    third = dict(first, tick_no=3, location_id="park", related_agent_id="eve")
    rows = [first, second, third]
    cache = MemoryCache({"all": rows})
    assert cache.recall() == rows
    assert cache.recall(query="TEA") == [second, first, third]
    assert cache.recall(person_id="bob") == [first, second]
    assert cache.recall(location_id="park") == [third]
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


@pytest.mark.usefixtures("archive_inserted_test_runs")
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


async def test_mcp_is_bound_to_current_cache_and_uses_local_budget():
    cache = MemoryCache({"all": [{"summary": "private"}]})
    tools = DecisionTools(cache, budget=1)
    server = create_memory_mcp_server_cached(tools)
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


def test_no_mcp_server_without_granted_tools():
    provider = ClaudeSDKDecisionProvider(get_settings())
    invocation = Mock(run_id="r", agent_id="alice", max_budget_usd=1, max_turns=4, session_id="s")
    options = provider._build_sdk_options(invocation, RuntimeContext(memory_cache=MemoryCache()))
    assert not options.mcp_servers


def test_work_skill_is_driven_by_scenario_and_agent_config(tmp_path, monkeypatch):
    bundle = tmp_path / "scenarios" / "library"
    root = bundle / "agents" / "lin"
    directory = root / "skills" / "catalogue"
    directory.mkdir(parents=True)
    (bundle / "scenario.yml").write_text(
        "id: library\nname: Library\nversion: 1\nadapter: bundle_world\ndefault: true\n",
        encoding="utf-8",
    )
    (bundle / "world.yml").write_text(
        "occupation_names: {librarian: Archivist}\nlocation_id_map: {desk: counter}\n",
        encoding="utf-8",
    )
    (root / "agent.yml").write_text(
        "id: lin\nname: Lin\nhome: desk\noccupation: librarian\nworkplace: desk\nskills: [catalogue]\nskill_references: [shelf]\n",
        encoding="utf-8",
    )
    (directory / "SKILL.md").write_text("Find a book", encoding="utf-8")
    (directory / "shelf.md").write_text("Fiction", encoding="utf-8")
    monkeypatch.setattr(get_settings(), "project_root", tmp_path)
    tools = DecisionTools(
        MemoryCache(),
        run_id="r",
        agent_id="r-lin",
        scenario_id="library",
        location_id="r-counter",
        occupation="Archivist",
        task="work",
    )
    assert tools.skills() == [{"id": "catalogue", "description": "librarian"}]
    assert tools.call("load_skill", {"skill_id": "barista"}) == "error:denied"
    assert tools.call("load_skill", {"skill_id": "catalogue"}) == "Find a book"
    assert (
        tools.call("read_reference", {"skill_id": "catalogue", "reference_id": "shelf"})
        == "Fiction"
    )
