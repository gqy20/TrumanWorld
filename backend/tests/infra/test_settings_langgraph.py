import pytest
from pydantic import ValidationError

from app.infra.settings import Settings


def test_settings_require_admin_password_outside_development() -> None:
    with pytest.raises(ValidationError, match="TRUMANWORLD_DEMO_ADMIN_PASSWORD"):
        Settings(
            app_env="production",
            database_url="postgresql+psycopg://user:password@example.invalid/app",
            demo_admin_password=None,
        )


def test_settings_accept_protected_production_configuration() -> None:
    settings = Settings(
        app_env="production",
        database_url="postgresql+psycopg://user:password@example.invalid/app",
        demo_admin_password="strong-password",
    )

    assert settings.demo_admin_password == "strong-password"


def test_settings_support_langgraph_specific_model_config() -> None:
    settings = Settings(
        agent_backend="langgraph",
        llm_model="claude-test",
        llm_api_key="langgraph-key",
        llm_base_url="https://example.invalid/anthropic",
    )

    assert settings.llm_model == "claude-test"
    assert settings.llm_api_key == "langgraph-key"
    assert settings.llm_base_url == "https://example.invalid/anthropic"


def test_settings_default_llm_provider_is_anthropic() -> None:
    settings = Settings(agent_backend="langgraph")

    assert settings.llm_provider == "anthropic"


def test_settings_support_openai_llm_provider() -> None:
    settings = Settings(
        agent_backend="langgraph",
        llm_provider="openai",
        llm_model="gpt-4.1-mini",
        llm_api_key="openai-key",
        llm_base_url="https://example.invalid/v1",
        llm_enable_thinking=False,
        llm_thinking_budget=128,
        llm_session_cache_enabled=True,
    )

    assert settings.llm_provider == "openai"
    assert settings.llm_model == "gpt-4.1-mini"
    assert settings.llm_api_key == "openai-key"
    assert settings.llm_base_url == "https://example.invalid/v1"
    assert settings.llm_enable_thinking is False
    assert settings.llm_thinking_budget == 128
    assert settings.llm_session_cache_enabled is True


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
def test_sdk_receives_only_anthropic_credentials(provider):
    from app.cognition.claude.sdk_options import build_sdk_env

    settings = Settings(
        llm_provider=provider,
        llm_api_key="provider-key",
        llm_base_url="https://proxy.invalid",
        claude_sdk_isolated_home_enabled=False,
    )
    env = build_sdk_env(settings)
    if provider == "anthropic":
        assert env == {
            "ANTHROPIC_API_KEY": "provider-key",
            "ANTHROPIC_BASE_URL": "https://proxy.invalid",
        }
    else:
        assert env == {}
