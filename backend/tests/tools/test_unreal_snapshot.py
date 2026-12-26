"""通过真实 API 验证离线 UE 样本，避免后端协议演进后仍然误报通过。"""

import json
import logging
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from scripts.export_contracts import MODELS, WORLD

from app.infra.logging import JsonFormatter

FIXTURE = Path(__file__).resolve().parents[3] / "tools/unreal/fixtures/narrative.json"


@pytest.mark.parametrize("name", MODELS)
def test_published_schema_matches_model(name):
    schema = json.loads((WORLD / f"{name}.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    assert schema == MODELS[name].model_json_schema(mode="serialization"), "make contracts-export"


def test_backend_log_envelope():
    path = WORLD.parent / "observability/event.schema.json"
    record = logging.makeLogRecord({"name": "app.api", "msg": "request complete"})
    record.request_id = "world-contract"
    payload = json.loads(JsonFormatter().format(record))
    Draft202012Validator(json.loads(path.read_text(encoding="utf-8"))).validate(payload)
    assert payload["request_id"] == "world-contract"


@pytest.mark.asyncio
async def test_narrative_snapshot_matches_unreal_fixture(client):
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))
    run = (await client.post("/api/runs", json={"name": "ue-fixture"})).raise_for_status().json()
    response = await client.get(
        f"/api/runs/{run['id']}/world", headers={"X-Request-ID": "world-contract"}
    )
    assert response.headers["x-request-id"] == "world-contract"
    body = response.raise_for_status().json()
    assert body["run"]["id"] == run["id"]
    for name, instance in (("snapshot", body), ("map", body["navigation"])):
        schema = json.loads((WORLD / f"{name}.schema.json").read_text(encoding="utf-8"))
        Draft202012Validator(schema).validate(instance)
    actual = json.loads(response.raise_for_status().text.replace(run["id"], "fixture"))
    for key in ("scenario_id", "map_id", "map_content_hash", "tick", "navigation"):
        assert actual[key] == expected[key], key
    for group in ("locations", "agents"):
        rows = {row["id"]: row for row in actual[group]}
        assert len(rows) == len(expected[group])
        for row in expected[group]:
            assert {k: rows[row["id"]][k] for k in row} == row
