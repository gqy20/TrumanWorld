from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.cognition.protocols import LLMCallCallback, MemoryCacheProtocol


@dataclass
class BackendExecutionContext:
    run_id: str | None = None
    tick_no: int | None = None
    enable_memory_tools: bool = True
    on_llm_call: LLMCallCallback = None
    memory_cache: MemoryCacheProtocol | None = None


@dataclass
class AgentActionInvocation:
    agent_id: str
    prompt: str
    context: dict[str, Any]
    max_turns: int
    max_budget_usd: float
    allowed_actions: list[str] = field(default_factory=list)
    directives: list[dict[str, Any]] = field(default_factory=list)
    run_id: str | None = None
    session_id: str | None = None
    task: str = "reactor"


@dataclass
class PlanningInvocation:
    agent_id: str
    agent_name: str
    prompt: str
    context: dict[str, Any]


@dataclass
class ReflectionInvocation:
    agent_id: str
    agent_name: str
    prompt: str
    context: dict[str, Any]
    event_counts: dict[str, int] = field(default_factory=dict)


@dataclass
class DirectorDecisionInvocation:
    prompt: str
    context: dict[str, Any]  # World state context for director
    recent_goals: set[str]
    runtime_ctx: BackendExecutionContext | None = None


@dataclass
class AgentDecisionResult:
    action_type: str
    target_location_id: str | None = None
    target_agent_id: str | None = None
    message: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    plan_update: dict[str, Any] | None = None  # Optional plan update
    directive_id: str | None = None
    directive_disposition: str | None = None
    directive_reason: str | None = None
