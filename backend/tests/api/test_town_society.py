import pytest
from app.store.models import SimulationRun
from app.infra.read_cache import WORLD_READ_CACHE


@pytest.mark.asyncio
async def test_town_public_fields_hide_private_state_and_allow_old_runs(client, db_session):
    response = await client.post(
        "/api/runs",
        json={"name": "society", "scenario_type": "narrative_world", "auto_start": False},
    )
    key = response.raise_for_status().json()["id"]
    path = f"/api/runs/{key}/world"
    run = await db_session.get(SimulationRun, key)
    meta = dict(run.metadata_json)
    town = meta["town_society"]
    town["businesses"][0]["orders"] = {"secret": "private-order"}
    run.metadata_json = {**meta, "other": True}
    await db_session.commit()
    response = (await client.get(path)).raise_for_status()
    data = response.json()
    summary = data["town_society"]
    assert set(summary) == {
        "businesses",
        "residents",
        "issues",
        "contracts",
        "organizations",
        "projects",
    }
    assert len(summary["residents"]) == 6
    assert {r["id"] for r in summary["residents"]} == {a["id"] for a in data["agents"]}
    assert len(summary["businesses"]) == 2
    employers = {b["id"] for b in summary["businesses"]}
    jobs = [c for c in summary["contracts"] if c["kind"] == "employment"]
    assert {c["from_id"] for c in jobs} == employers
    assert all(c["status"] == "active" for c in jobs)
    assert {c["amount"] for c in jobs} == {2, 6}
    assert "private-order" not in response.text
    assert summary["businesses"][0]["location_id"] in {
        p["id"] for p in data["locations"] if p["location_type"] == "cafe"
    }
    assert summary["projects"] == []
    del town["projects"]
    run.metadata_json = {**meta, "other": False}
    from sqlalchemy.orm.attributes import flag_modified

    flag_modified(run, "metadata_json")
    await db_session.commit()
    WORLD_READ_CACHE.invalidate_prefix("world:")
    legacy = (await client.get(path)).raise_for_status().json()["town_society"]
    assert legacy.get("projects") is None
    run.metadata_json = {k: v for k, v in meta.items() if k != "town_society"}
    await db_session.commit()
    WORLD_READ_CACHE.invalidate_prefix("world:")
    assert (await client.get(path)).raise_for_status().json().get("town_society") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [6, 24])
async def test_optional_residents_share_rights_but_keep_unique_identities(client, extra):
    body = dict(
        name="population",
        scenario_type="narrative_world",
        auto_start=False,
        ordinary_residents=extra,
    )
    created = (await client.post("/api/runs", json=body)).raise_for_status().json()
    data = (await client.get(f"/api/runs/{created['id']}/world")).raise_for_status().json()
    town = data["town_society"]
    ordinary = {r["id"] for r in town["residents"] if r["tier"] == "ordinary"}
    assert len(ordinary) == extra
    assert len({a["config_id"] for a in data["agents"]}) == extra + 6
    assert all(a["visual_asset_id"] for a in data["agents"] if a["id"] in ordinary)
    assert any(j["to_id"] in ordinary for j in town["contracts"])
    assert (await client.post("/api/runs", json=dict(body, seed_demo=False))).status_code == 400
    assert (
        await client.post("/api/runs", json=dict(body, ordinary_residents=25))
    ).status_code == 422
