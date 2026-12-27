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
