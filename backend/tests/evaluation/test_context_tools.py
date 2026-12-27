import json

import pytest

from app.agent.capabilities import DecisionTools
from app.agent.context_budget import pack_context, size, LIMITS
from app.agent.memory_cache import MemoryCache
from app.cognition.langgraph.agent_backend import LangGraphAgentBackend
from app.cognition.types import BackendExecutionContext, AgentActionInvocation
from app.infra.settings import get_settings


@pytest.mark.parametrize("task", LIMITS)
def test_pack_context_preserves_goal_and_fits_task(task):
    rows = [{"id": str(i), "content": "private" * 100} for i in range(90)]
    context = {"world": {"recent_memories": [rows[0], *rows], "current_goal": "work"}}
    report = {}
    result = pack_context(context, task, report)
    assert result["world"]["current_goal"] == "work"
    assert len(context["world"]["recent_memories"]) == 91
    assert size(result) <= LIMITS[task]
    assert report["memory_ids"][0] == "0" and report["memory_ids"].count("0") == 1
    assert "private" not in str(report)


@pytest.mark.parametrize("structured", [False, True])
@pytest.mark.asyncio
async def test_langgraph_can_recall_evicted_promise(structured):
    cache = MemoryCache(
        {
            "all": [
                {"id": "1", "content": "MEET_TOMORROW_1600", "tick_no": 1, "memory_type": "episode"}
            ]
        }
    )
    cache.decision_tools = DecisionTools(cache)
    prompts, calls = [], []

    class Model:
        def with_structured_output(self, *args, **kwargs):
            return self

        async def ainvoke(self, prompt):
            prompts.append(str(prompt))
            result = (
                {
                    "action_type": "tool",
                    "payload": {"name": "recall", "arguments": {"query": "MEET"}},
                }
                if len(prompts) == 1
                else {"action_type": "rest"}
            )
            return result if structured else json.dumps(result)

    settings = get_settings().model_copy(
        update={"langgraph_reactor_structured_enabled": structured}
    )
    backend = LangGraphAgentBackend(settings=settings, decision_model=Model())
    result = await backend.decide_action(
        AgentActionInvocation("truman", "Act", {}, 4, 0.1, ["rest"]),
        BackendExecutionContext(memory_cache=cache, on_llm_call=lambda **kw: calls.append(kw)),
    )
    assert result.action_type == "rest"
    assert len(prompts) == 2 and "MEET_TOMORROW_1600" not in prompts[0]
    assert "MEET_TOMORROW_1600" in prompts[1]
    assert [c["node_name"] for c in calls] == ["tool_request", "model_decide"]
    assert "MEET" not in str(cache.decision_tools.trace)
    assert cache.decision_tools.trace[0]["matched_ids"] == ["1"]


def test_private_report_migration_round_trip_preserves_old_rows():
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    path = Path(__file__).parents[2] / "alembic/versions/20261226_000001_decision_report.py"
    spec = spec_from_file_location("migration", path)
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    with create_engine("sqlite://", poolclass=NullPool).begin() as conn:
        conn.exec_driver_sql("CREATE TABLE llm_calls (id TEXT PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO llm_calls VALUES ('old')")
        migration.op = Operations(MigrationContext.configure(conn))
        migration.upgrade()
        assert conn.exec_driver_sql("SELECT * FROM llm_calls").one() == ("old", None)
        migration.downgrade()
        assert conn.exec_driver_sql("SELECT * FROM llm_calls").one() == ("old",)
