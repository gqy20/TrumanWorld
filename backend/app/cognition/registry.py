from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from app.cognition import town_ai
from app.cognition.heuristic.agent_backend import HeuristicAgentBackend
from app.cognition.heuristic.director_backend import HeuristicDirectorBackend
from app.cognition.langgraph.agent_backend import LangGraphAgentBackend
from app.cognition.langgraph.director_backend import LangGraphDirectorBackend
from app.infra.logging import get_logger
from app.infra.settings import Settings, get_settings
from app.scenario.types import get_agent_config_id
from app.store.repositories import AgentRepository

logger = get_logger(__name__)

if TYPE_CHECKING:
    from app.cognition.claude.connection_pool import AgentConnectionPool

_MISSING_SDK_MSG = (
    "claude_sdk backend 需要 claude-agent-sdk（当前环境未安装）。"
    "请安装可选依赖（uv sync --group claude-sdk），"
    "或改用 TRUMANWORLD_AGENT_BACKEND=langgraph / heuristic"
)


def _require_claude_sdk() -> None:
    try:
        import claude_agent_sdk  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(_MISSING_SDK_MSG) from exc


def _langgraph_ready(settings: Settings) -> bool:
    # 模型工厂要求 model 名和 api key 都存在；缺失时降级 heuristic，避免 run 被暂停
    return bool(settings.llm_model and settings.llm_api_key)


class CognitionRegistry:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._claude_pool: AgentConnectionPool | None = None

    def build_agent_backend(self):
        agent_backend = self._settings.agent_backend or "heuristic"
        if agent_backend == "claude_sdk":
            _require_claude_sdk()
            from app.cognition.claude.agent_backend import ClaudeSdkAgentBackend

            return ClaudeSdkAgentBackend(self._settings, connection_pool=self._claude_pool)
        if agent_backend == "langgraph":
            if not _langgraph_ready(self._settings):
                logger.warning(
                    "langgraph backend 未配置 llm_model/llm_api_key，降级为 heuristic",
                    extra={"event": "langgraph_fallback_to_heuristic"},
                )
                return HeuristicAgentBackend()
            return LangGraphAgentBackend(self._settings)
        session = town_ai.get()
        return session.backend() if session is not None else HeuristicAgentBackend()

    def build_director_backend(self):
        director_backend = self._settings.director_backend or "heuristic"
        if director_backend == "claude_sdk":
            _require_claude_sdk()
            from app.cognition.claude.director_backend import ClaudeSdkDirectorBackend

            return ClaudeSdkDirectorBackend()
        if director_backend == "langgraph":
            if not _langgraph_ready(self._settings):
                logger.warning(
                    "langgraph director backend 未配置 llm_model/llm_api_key，降级为 heuristic",
                    extra={"event": "langgraph_director_fallback_to_heuristic"},
                )
                return HeuristicDirectorBackend()
            return LangGraphDirectorBackend(self._settings)
        return HeuristicDirectorBackend()

    async def warmup_for_run(self, session, run_id: str) -> None:
        if self._settings.agent_backend != "claude_sdk":
            return
        if not bool(getattr(self._settings, "claude_sdk_reactor_pool_enabled", True)):
            return
        if self._claude_pool is None:
            from app.cognition.claude.connection_pool import get_connection_pool

            self._claude_pool = await get_connection_pool()

        agents = await AgentRepository(session).list_for_run(run_id)
        pool_keys = sorted(
            {f"{run_id}:{get_agent_config_id(agent.profile) or agent.id}" for agent in agents}
        )
        if pool_keys:
            await self._claude_pool.warmup(pool_keys)

    async def cleanup(self) -> None:
        # connection_pool 已改为惰性导入 SDK，未安装 claude-agent-sdk 时可安全调用。
        from app.cognition.claude.connection_pool import close_connection_pool

        await close_connection_pool()
        self._claude_pool = None

    async def cleanup_idle(self) -> None:
        if self._claude_pool is not None:
            await self._claude_pool.cleanup_idle()

    async def cleanup_run(self, run_id: str) -> int:
        if not bool(getattr(self._settings, "claude_sdk_reactor_pool_enabled", True)):
            return 0
        if self._claude_pool is None:
            from app.cognition.claude.connection_pool import peek_connection_pool

            self._claude_pool = peek_connection_pool()
        if self._claude_pool is None:
            return 0
        return await self._claude_pool.cleanup_run(run_id)


@lru_cache(maxsize=1)
def get_cognition_registry() -> CognitionRegistry:
    return CognitionRegistry()
