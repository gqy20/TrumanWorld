import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.routes.runs import create_run
from app.api.schemas.simulation import RunCreateRequest
from app.experiments.checkpoint import capture, fork
from app.sim.persistence import PersistenceManager
from app.sim.service import SimulationService
from app.sim.town import TownTick
from app.store.models import SimulationRun, LedgerEntry
from scripts.social_matrix import database


@pytest.mark.asyncio
async def test_town_rollback_retry_and_isolated_branch(monkeypatch):
    engine = await database()
    try:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            key = str(
                (
                    await create_run(
                        RunCreateRequest(
                            name="Retry",
                            scenario_type="narrative_world",
                            auto_start=False,
                            tick_minutes=5,
                        ),
                        session=db,
                    )
                ).id
            )
            service = SimulationService(db)

            async def fail(ctx):
                assert all(r["spent"] == 5 for r in ctx.residents.values())
                raise ValueError("interrupt settlement")

            with monkeypatch.context() as patch:
                patch.setattr(TownTick, "save", fail)
                with pytest.raises(ValueError, match="interrupt settlement"):
                    await service.run_tick(key, [])
            await db.rollback()
            run = await db.get(SimulationRun, key)
            assert run.current_tick == run.metadata_json["town_society"]["settled_tick"] == 0
            assert not await db.scalar(select(LedgerEntry).where(LedgerEntry.tick_no == 1))
            await db.commit()
            result = await service.run_tick(key, [])
            await db.commit()
            world = await service._load_world(key, 5)
            assert await PersistenceManager(db).persist_tick_results(key, result, world, 1) == []
            await db.commit()
            branch = await fork(engine, await capture(engine, key), label="town")
            await service.run_tick_isolated(branch.run_id, engine, [])
            db.expire_all()
            origin = (await db.get(SimulationRun, key)).metadata_json["town_society"]
            town = (await db.get(SimulationRun, branch.run_id)).metadata_json["town_society"]
            assert origin["settled_tick"] == 1 and town["settled_tick"] == 2
            assert all(person["spent"] == 10 for person in town["residents"].values())
            entries = list(
                await db.scalars(select(LedgerEntry).where(LedgerEntry.run_id == branch.run_id))
            )
            assert entries and all(key not in row.from_account + row.to_account for row in entries)
            assert {c["from_id"] for c in town["contracts"] if c["kind"] == "employment"} == {
                b["id"] for b in town["businesses"]
            }
            assert town["businesses"][0]["id"] == branch.run_id + "-shop"
    finally:
        await engine.dispose()


def test_job_review_stops_unpaid_work_and_only_renews_current_staff():
    from types import SimpleNamespace
    from app.sim.town import review_jobs, employment

    job = dict(
        kind="employment", id="job", from_id="o", to_id="a", amount=6, status="active", due=24
    )
    office = dict(id="o", location_id="office", wage_debts={"a": 60})
    worker = SimpleNamespace(id="a", workplace_id="office")
    history = []
    ctx = SimpleNamespace(
        state={"contracts": [job], "businesses": [office]},
        tick=25,
        run=SimpleNamespace(tick_minutes=60),
        world=SimpleNamespace(agents={"a": worker}),
        emit=lambda kind, **payload: history.append(payload["action"]),
    )
    review_jobs(ctx)
    assert job["status"] == "breached" and employment(ctx, "o", "a") is None
    office["wage_debts"].clear()
    ctx.tick = 49
    review_jobs(ctx)
    assert employment(ctx, "o", "a") == job
    worker.workplace_id = None
    ctx.tick = 73
    review_jobs(ctx)
    assert history == ["breached", "renewed", "fulfilled"]
    assert employment(ctx, "o", "a") is None
