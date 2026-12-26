"""One decision's read-only capabilities, shared by local and MCP adapters."""

from __future__ import annotations

from typing import Any

from yaml import YAMLError
from mcp.types import Tool
from pydantic import BaseModel, ConfigDict

from app.agent.config_loader import AgentConfigLoader, ResourceId
from app.agent.memory_cache import MemoryCache, Recall


class LoadSkill(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skill_id: ResourceId


class ReadReference(LoadSkill):
    reference_id: ResourceId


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


def _work_skill(scenario_id, agent_id, run_id, occupation, location_id):
    from app.scenario.bundle_registry import get_scenario_bundle, load_world_config_for_scenario

    if not agent_id.startswith(f"{run_id}-"):
        return None
    bundle = get_scenario_bundle(scenario_id)
    if not bundle or bundle.manifest.id != scenario_id:
        return None
    key = agent_id.removeprefix(f"{run_id}-")
    root = bundle.agents_root.resolve()
    path = root / key / "agent.yml"
    if not key or path.parent.parent != root or path.resolve() != path or not path.is_file():
        return None
    config = AgentConfigLoader().load(path)
    if config.id != key or not config.skills:
        return None
    world = load_world_config_for_scenario(scenario_id)
    title = world.get("occupation_names", {}).get(config.occupation, config.occupation)
    workplace = world.get("location_id_map", {}).get(config.workplace, config.workplace)
    if occupation in (config.occupation, title) and location_id == f"{run_id}-{workplace}":
        return config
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
        self._config = None
        if scenario_id and run_id and task == "work":
            try:
                self._config = _work_skill(scenario_id, agent_id, run_id, occupation, location_id)
            except (ValueError, OSError, RuntimeError, YAMLError):
                self._record("load_skill", "unavailable")

    def definitions(self) -> list[Tool]:
        if not self._config:
            return [_RECALL]
        return [_RECALL, _SKILL, _REFERENCE] if self._config.skill_references else [_RECALL, _SKILL]

    def skills(self) -> list[dict[str, str]]:
        if self._config:
            return [
                {
                    "id": self._config.skills[0],
                    "description": self._config.work_description or self._config.occupation,
                }
            ]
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
                request = (LoadSkill if name == "load_skill" else ReadReference).model_validate(
                    arguments
                )
                if request.skill_id not in self._config.skills:
                    return self._record(name, "denied")
                directory = self._config.root_dir / "skills" / request.skill_id
                path = directory / "SKILL.md"
                if isinstance(request, ReadReference):
                    if (
                        not self._loaded
                        or request.reference_id not in self._config.skill_references
                    ):
                        return self._record(name, "denied")
                    path = directory / f"{request.reference_id}.md"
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
