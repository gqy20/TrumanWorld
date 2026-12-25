"""应用设置：前端设置界面的读写入口（单机模式使用）。

写入持久化 JSON 文件，由 launcher 在下次启动时注入环境变量，
复用统一的 pydantic-settings 管道。修改需重启生效。
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.infra.logging import get_logger
from app.infra.settings import get_settings

router = APIRouter()
logger = get_logger(__name__)

_DEFAULTS: dict[str, str | float] = {
    "llm_provider": "anthropic",
    "llm_api_key": "",
    "llm_base_url": "",
    "llm_model": "",
    "scheduler_interval_seconds": 1.0,
}


class AppSettingsPayload(BaseModel):
    llm_provider: str = Field(default="anthropic", pattern="^(anthropic|openai)$")
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""
    scheduler_interval_seconds: float = Field(default=1.0, ge=0.1, le=60)


class AppSettingsResponse(AppSettingsPayload):
    file_path: str = ""


def _settings_file() -> Path:
    settings = get_settings()
    if settings.app_settings_file is not None:
        return Path(settings.app_settings_file)
    return settings.project_root / ".trumanworld-settings.json"


def _read_settings_file() -> dict[str, str | float]:
    file_path = _settings_file()
    if not file_path.is_file():
        return {}
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning(
            "App settings file unreadable, using defaults",
            extra={"file_path": str(file_path)},
        )
        return {}
    if not isinstance(data, dict):
        return {}
    return {key: data[key] for key in _DEFAULTS if key in data}


@router.get(
    "/app-settings",
    response_model=AppSettingsResponse,
    summary="读取应用设置",
    description="读取设置界面持久化的配置（API Key、模型等）",
)
async def get_app_settings() -> AppSettingsResponse:
    data = {**_DEFAULTS, **_read_settings_file()}
    return AppSettingsResponse(**data, file_path=str(_settings_file()))


@router.put(
    "/app-settings",
    response_model=AppSettingsResponse,
    summary="保存应用设置",
    description="保存设置并持久化到本地文件；重启应用后生效",
)
async def update_app_settings(payload: AppSettingsPayload) -> AppSettingsResponse:
    file_path = _settings_file()
    file_path.parent.mkdir(parents=True, exist_ok=True)
    data = {key: getattr(payload, key) for key in _DEFAULTS}
    file_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info("App settings updated", extra={"file_path": str(file_path)})
    return AppSettingsResponse(**data, file_path=str(file_path))
