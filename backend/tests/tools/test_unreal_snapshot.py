"""通过真实 API 验证离线 UE 样本，避免后端协议演进后仍然误报通过。"""

import json
from pathlib import Path

import pytest

FIXTURE = Path(__file__).resolve().parents[3] / "tools/unreal/fixtures/narrative.json"


@pytest.mark.asyncio
async def test_narrative_snapshot_matches_unreal_fixture(client):
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))
    run = (await client.post("/api/runs", json={"name": "ue-fixture"})).raise_for_status().json()
    response = await client.get(f"/api/runs/{run['id']}/world")
    actual = json.loads(response.raise_for_status().text.replace(run["id"], "fixture"))
    for key in ("scenario_id", "map_id", "map_content_hash", "tick", "navigation"):
        assert actual[key] == expected[key], key
    for group in ("locations", "agents"):
        rows = {row["id"]: row for row in actual[group]}
        assert len(rows) == len(expected[group])
        for row in expected[group]:
            assert {k: rows[row["id"]][k] for k in row} == row
