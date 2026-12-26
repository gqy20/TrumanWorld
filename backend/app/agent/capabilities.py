"""One decision's read-only capabilities, shared by local and MCP adapters."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from yaml import YAMLError
from mcp.types import Tool
from pydantic import BaseModel, ConfigDict

from app.agent.config_loader import AgentConfigLoader
from app.agent.memory_cache import MemoryCache, Recall
from app.infra.settings import get_settings


class LoadSkill(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skill_id: Literal["barista"]


class ReadReference(LoadSkill):
    reference_id: Literal["menu"]


_RECALL = Tool(
    name="recall",
    description="查询本人记忆。可组合关联人物 ID、关键词、地点 ID 和起始 tick（含）。",
    inputSchema=Recall.model_json_schema(),
)
_SKILL = Tool(
    name="load_skill",
    description="查看当前任务的技能说明。",
    inputSchema=LoadSkill.model_json_schema(),
)
_REFERENCE = Tool(
    name="read_reference",
    description="查看已加载技能的参考资料。",
    inputSchema=ReadReference.model_json_schema(),
)


def _barista_directory(run_id: str, occupation: str, location_id: str) -> Path | None:
    from app.scenario.bundle_registry import load_world_config_for_scenario
    from app.scenario.run_snapshot import effective_root

    root = effective_root(get_settings().project_root).resolve()
    directory = root / "scenarios/narrative_world/agents/alice"
    config_path = directory / "agent.yml"
    if config_path.resolve() != config_path:
        return None
    config = AgentConfigLoader().load(config_path)
    if config.id != "alice" or "barista" not in config.skills:
        return None
    world = load_world_config_for_scenario("narrative_world")
    title = world.get("occupation_names", {}).get(config.occupation, config.occupation)
    workplace = world.get("location_id_map", {}).get(config.workplace, config.workplace)
    if occupation in (config.occupation, title) and location_id == f"{run_id}-{workplace}":
        return directory / "skills/barista"
    return None


class DecisionTools:
    def __init__(
        self,
        cache: MemoryCache,
        *,
        scenario_id: str = "",
        agent_id: str = "",
        run_id: str = "",
        occupation: str = "",
        location_id: str = "",
        task: str = "",
        budget: int = 3,
    ) -> None:
        self.cache = cache
        self.trace: list[dict[str, Any]] = []
        self._remaining = budget
        self._loaded = False
        self._directory = None
        if (
            scenario_id == "narrative_world"
            and run_id
            and agent_id in {"alice", f"{run_id}-alice"}
            and task == "work"
        ):
            try:
                self._directory = _barista_directory(run_id, occupation, location_id)
            except (ValueError, OSError, RuntimeError, YAMLError):
                self._record("load_skill", "unavailable")

    def definitions(self) -> list[Tool]:
        return [_RECALL, _SKILL, _REFERENCE] if self._directory else [_RECALL]

    def skills(self) -> list[dict[str, str]]:
        if self._directory:
            return [{"id": "barista", "description": "咖啡馆接待、确认饮品和偏好"}]
        return []

    def _record(self, name: str, status: str, result: str = "") -> str:
        self.trace.append({"name": name, "status": status, "result_chars": len(result)})
        return result if status == "ok" else f"error:{status}"

    def call(self, name: str, arguments: dict[str, Any]) -> str:
        if not isinstance(name, str) or name not in {"recall", "load_skill", "read_reference"}:
            name = "unknown"
        if self._remaining <= 0:
            return self._record(name, "budget_exhausted")
        self._remaining -= 1
        if name not in {tool.name for tool in self.definitions()}:
            return self._record(name, "denied")
        if not isinstance(arguments, dict):
            return self._record(name, "invalid_arguments")
        try:
            if name == "recall":
                matches = self.cache.recall(**arguments)
                result = self.cache.format_for_display(matches)
                output = self._record(name, "ok", result[:2048])
                self.trace[-1]["matched_ids"] = [m["id"] for m in matches if m.get("id")]
                return output
            else:
                if name == "load_skill":
                    LoadSkill.model_validate(arguments)
                    path = self._directory / "SKILL.md"
                else:
                    ReadReference.model_validate(arguments)
                    if not self._loaded:
                        return self._record(name, "denied")
                    path = self._directory / "menu.md"
                if path.resolve() != path:
                    return self._record(name, "denied")
                with path.open(encoding="utf-8") as stream:
                    result = stream.read(2048)
                self._loaded = True
        except (TypeError, ValueError):
            return self._record(name, "invalid_arguments")
        except (OSError, RuntimeError):
            return self._record(name, "unavailable")
        return self._record(name, "ok", result[:2048])
