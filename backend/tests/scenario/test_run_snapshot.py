import asyncio
import json
import shutil

import pytest

from app.agent.registry import AgentRegistry
from app.agent.system_prompt import build_system_prompt
from app.infra.settings import get_settings
from app.scenario import run_snapshot
from app.scenario.bundle_registry import resolve_agents_root_for_scenario
from app.scenario.run_snapshot import (
    RunSnapshotError,
    effective_root,
    freeze_configuration,
    frozen_run,
    snapshot_summary,
)
from app.scenario.runtime.world_config import load_world_config
from app.store.models import SimulationRun


@pytest.mark.asyncio
async def test_parallel_snapshots_use_archived_prompts_agents_and_world(tmp_path, monkeypatch):
    settings = get_settings()
    source = settings.project_root / "scenarios/campus_world"
    bundle = tmp_path / "scenarios/campus_world"
    shutil.copytree(source, bundle)
    prompts = tmp_path / "prompts"
    shutil.copytree(run_snapshot._PROMPTS, prompts)
    monkeypatch.setattr(run_snapshot, "_PROMPTS", prompts)
    monkeypatch.setattr(settings, "project_root", tmp_path)
    monkeypatch.setattr(settings, "llm_api_key", "not-for-archive")
    (bundle / "credentials.json").write_text("not-for-archive", encoding="utf-8")
    runs = []
    for value in ("before", "after"):
        (bundle / "world.yml").write_text(f"marker: {value}", encoding="utf-8")
        (bundle / "agents/chen/bio.md").write_text(value, encoding="utf-8")
        (prompts / "system.md").write_text(value, encoding="utf-8")
        run = SimulationRun(scenario_type="campus_world", world_seed=12, tick_minutes=5)
        freeze_configuration(run, bundle)
        assert "not-for-archive" not in json.dumps(run.metadata_json)
        runs.append(run)
    shutil.rmtree(bundle)
    assert snapshot_summary(runs[0])["digest"] != snapshot_summary(runs[1])["digest"]
    monkeypatch.setattr(settings, "llm_model", "changed")
    assert snapshot_summary(runs[0])["model_drift"] == ["llm_model"]

    async def inspect(run, expected):
        with frozen_run(run):
            await asyncio.sleep(0)
            registry = AgentRegistry(resolve_agents_root_for_scenario("campus_world"))
            assert registry.get_bio("chen") == expected
            assert load_world_config("campus_world")["marker"] == expected
            assert build_system_prompt() == expected
            missing = SimulationRun()
            assert snapshot_summary(missing) == {"status": "invalid"}
            with pytest.raises(RunSnapshotError), frozen_run(missing):
                pass
            assert build_system_prompt() == expected
        assert effective_root(tmp_path) == tmp_path

    await asyncio.gather(inspect(runs[0], "before"), inspect(runs[1], "after"))


@pytest.mark.asyncio
async def test_new_run_persists_seed_and_refuses_corrupt_resume(client, db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "world_seed", 63)
    response = await client.post(
        "/api/runs", json={"name": "frozen", "auto_start": False, "seed_demo": False}
    )
    assert response.status_code == 200
    assert "run_snapshot" not in response.text
    run_id = response.json()["id"]
    db_session.expire_all()
    run = await db_session.get(SimulationRun, run_id)
    assert run.world_seed == 63
    assert snapshot_summary(run)["status"] == "frozen"
    with frozen_run(run) as root:
        assert (root / "scenarios/narrative_world/activities.yml").is_file()
        assert (root / "scenarios/narrative_world/rules.yml").is_file()
        assert (root / "scenarios/narrative_world/director_prompt.md").is_file()
    run.metadata_json = {}
    await db_session.commit()
    assert (await client.post(f"/api/runs/{run_id}/start")).status_code == 409
    assert (await client.get(f"/api/runs/{run_id}/world")).status_code == 409
    assert (await client.post(f"/api/runs/{run_id}/tick")).status_code == 409
    run.metadata_json = {"run_snapshot": {"digest": "broken"}}
    await db_session.commit()
    assert snapshot_summary(run) == {"status": "invalid"}
    with pytest.raises(RunSnapshotError), frozen_run(run):
        pass
    start = await client.post(f"/api/runs/{run_id}/start")
    assert start.status_code == 409
    assert run.status == "created"


@pytest.mark.asyncio
async def test_manual_tick_and_public_projection_survive_removed_source(
    client, tmp_path, monkeypatch
):
    settings = get_settings()
    bundle = tmp_path / "scenarios/campus_world"
    shutil.copytree(settings.project_root / "scenarios/campus_world", bundle)
    monkeypatch.setattr(settings, "project_root", tmp_path)
    response = await client.post(
        "/api/runs",
        json={
            "name": "campus",
            "scenario_type": "campus_world",
            "auto_start": False,
            "seed_demo": False,
        },
    )
    run_id = response.json()["id"]
    shutil.rmtree(bundle)
    assert (await client.post(f"/api/runs/{run_id}/tick")).status_code == 200
    world = await client.get(f"/api/runs/{run_id}/world")
    assert world.status_code == 200
    assert "run_snapshot" not in world.text
