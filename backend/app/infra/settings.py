from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]

# 开发环境默认数据库 URL（仅用于本地开发，不包含生产密码）
_DEV_DATABASE_URL = "postgresql+psycopg://truman:truman@localhost:5432/trumanworld"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TRUMANWORLD_",
        env_file=PROJECT_ROOT / ".env",
        extra="ignore",
    )

    app_env: str = "development"
    api_prefix: str = "/api"
    demo_admin_password: str | None = None
    # 数据库 URL 必须通过环境变量 TRUMANWORLD_DATABASE_URL 提供
    # 开发环境可使用: postgresql+psycopg://truman:truman@localhost:5432/trumanworld
    database_url: str | None = None
    redis_url: str = "redis://localhost:6379/0"
    anthropic_api_key: str | None = None
    anthropic_base_url: str | None = None
    agent_backend: Literal["heuristic", "claude_sdk", "langgraph"] = "langgraph"
    agent_budget_usd: float = 1.0
    llm_provider: Literal["anthropic", "openai"] = "anthropic"
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_enable_thinking: bool | None = None
    llm_thinking_budget: int | None = None
    llm_session_cache_enabled: bool = False
    decision_tools_enabled: bool = True
    agent_learning_enabled: bool = True
    langgraph_reactor_structured_enabled: bool = False
    langgraph_reactor_prompt_cache_enabled: bool = True
    langgraph_reactor_max_concurrency: int = 4
    day_boundary_planner_enabled: bool = True
    day_boundary_planner_first_tick_enabled: bool = True
    anthropic_model: str | None = None
    log_level: str = "INFO"
    log_format: Literal["text", "json"] = "text"
    project_root: Path = PROJECT_ROOT
    world_seed: int = Field(default=0, ge=-(2**31), le=2**31 - 1)
    claude_sdk_isolated_home_enabled: bool = True
    claude_sdk_home_dir: Path | None = None
    claude_sdk_reactor_pool_enabled: bool = True

    # 导演智能体配置（实验性功能）
    director_auto_intervention_enabled: bool = False
    director_backend: Literal["heuristic", "claude_sdk", "langgraph"] = "langgraph"
    director_agent_model: str | None = None
    director_decision_interval: int = 5
    dynamic_rule_proposals_enabled: bool = False
    dynamic_rule_auto_review_enabled: bool = False
    dynamic_rule_llm_review_enabled: bool = False
    scheduler_interval_seconds: float = 1.0
    # 单机打包模式：静态前端目录（设置后由 FastAPI 同端口托管前端）
    static_dir: Path | None = None
    # 前端设置界面持久化文件（launcher 注入；未设置时写到 project_root）
    app_settings_file: Path | None = None
    # 连续失败多少次后自动暂停（0 表示不限制）
    scheduler_max_consecutive_errors: int = 5

    cors_allowed_origins: list[str] = Field(
        default_factory=lambda: [
            # Docker 环境
            "http://127.0.0.1:33100",
            "http://localhost:33100",
            # 默认 Next.js 端口
            "http://127.0.0.1:3000",
            "http://localhost:3000",
            # Makefile dev 端口
            "http://127.0.0.1:13000",
            "http://localhost:13000",
        ]
    )

    @model_validator(mode="before")
    @classmethod
    def normalize_empty_strings(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        for field_name in (
            "demo_admin_password",
            "database_url",
            "anthropic_api_key",
            "anthropic_base_url",
            "llm_model",
            "llm_api_key",
            "llm_base_url",
            "anthropic_model",
            "claude_sdk_home_dir",
            "director_agent_model",
            "static_dir",
            "app_settings_file",
        ):
            value = normalized.get(field_name)
            if isinstance(value, str) and not value.strip():
                normalized[field_name] = None
        return normalized

    @model_validator(mode="after")
    def normalize_agent_settings(self) -> "Settings":
        # 数据库 URL 验证：开发环境提供默认值，生产环境必须显式配置
        if self.database_url is None:
            if self.app_env == "development":
                self.database_url = _DEV_DATABASE_URL
            else:
                raise ValueError(
                    "TRUMANWORLD_DATABASE_URL must be set in non-development environments"
                )
        if self.app_env != "development" and self.demo_admin_password is None:
            raise ValueError(
                "TRUMANWORLD_DEMO_ADMIN_PASSWORD must be set in non-development environments"
            )

        if self.llm_model is None:
            self.llm_model = self.anthropic_model
        if self.llm_model is None:
            # 只填 key 即可用：按 provider 给默认模型名（OpenAI 兼容端点可能仍需手选）
            self.llm_model = (
                "claude-sonnet-4-5" if self.llm_provider == "anthropic" else "gpt-4o-mini"
            )
        if self.llm_provider == "anthropic":
            if self.anthropic_api_key is None:
                self.anthropic_api_key = self.llm_api_key
            if self.anthropic_base_url is None:
                self.anthropic_base_url = self.llm_base_url
        if self.llm_api_key is None:
            if self.llm_provider == "anthropic":
                self.llm_api_key = self.anthropic_api_key
        if self.llm_base_url is None:
            if self.llm_provider == "anthropic":
                self.llm_base_url = self.anthropic_base_url
        if self.claude_sdk_home_dir is None:
            self.claude_sdk_home_dir = self.project_root / ".claude-sdk-home"
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
