"""应用设置 API：读写持久化 JSON。"""

from __future__ import annotations

import json


from app.infra.settings import get_settings


def _configure_file_path(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("TRUMANWORLD_APP_SETTINGS_FILE", str(tmp_path / "settings.json"))
    get_settings.cache_clear()


async def test_get_returns_defaults_when_file_missing(client, monkeypatch, tmp_path):
    _configure_file_path(monkeypatch, tmp_path)
    resp = await client.get("/api/app-settings")
    assert resp.status_code == 200
    data = resp.json()
    assert data["llm_provider"] == "anthropic"
    assert data["llm_api_key"] == ""
    assert data["scheduler_interval_seconds"] == 1.0
    assert data["file_path"].endswith("settings.json")


async def test_put_then_get_roundtrip(client, monkeypatch, tmp_path):
    _configure_file_path(monkeypatch, tmp_path)
    payload = {
        "llm_provider": "openai",
        "llm_api_key": "sk-test",
        "llm_base_url": "https://api.deepseek.com/v1",
        "llm_model": "deepseek-chat",
        "scheduler_interval_seconds": 2.5,
    }
    resp = await client.put("/api/app-settings", json=payload)
    assert resp.status_code == 200
    saved = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert saved["llm_api_key"] == "sk-test"

    resp = await client.get("/api/app-settings")
    assert resp.status_code == 200
    for key, value in payload.items():
        assert resp.json()[key] == value


async def test_put_rejects_unknown_provider(client, monkeypatch, tmp_path):
    _configure_file_path(monkeypatch, tmp_path)
    resp = await client.put("/api/app-settings", json={"llm_provider": "azure"})
    assert resp.status_code == 422
