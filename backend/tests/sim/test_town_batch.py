import json
import sqlite3
from argparse import Namespace

import pytest

from scripts import town_batch as batch
from scripts.town_api import StudyBudget
from scripts.town_audit import verify
from scripts.town_study import audit
from scripts.town_trial import registered

OFFLINE = dict(
    model="offline", steps=1, seeds=[11, 23], groups=["offline"], concurrency=1, budget_usd=0
)


def test_plan_matrix_and_validation():
    assert batch.validate(OFFLINE) == ["offline-11", "offline-23"]
    for patch in (
        dict(seeds=[1, 1]),
        dict(seeds=[True]),
        dict(groups=["after"]),
        dict(concurrency=0),
        dict(steps=3),
        dict(budget_usd=10),
        dict(groups=["../../escape"]),
    ):
        with pytest.raises(ValueError):
            batch.validate(OFFLINE | patch)


def test_worker_identity_and_abandoned_locks(tmp_path):
    path = tmp_path / "offline-11"
    assert batch.state(path)["state"] == "pending"
    with registered(path):
        assert batch.state(path)["state"] == "running"
        with pytest.raises(FileExistsError), registered(path):
            pass
        (path / "worker.json").write_text('{"pid":99999999,"started":0}')
        assert batch.state(path)["state"] == "interrupted"
    (path / "active.lock").touch()
    (path / "isolated/hybrid-1440-seed11").mkdir(parents=True)
    (path / "isolated/hybrid-1440-seed11/0425.json").touch()
    assert batch.state(path)["state"] == "locked"
    assert batch.state(path)["tick"] == 425
    assert (path / "active.lock").exists()


def test_stop_drains_current_and_never_starts_next(tmp_path, monkeypatch):
    started = []

    def fake(root, plan, name):
        started.append(name)
        (root / "stop.request").touch()
        return 0

    monkeypatch.setattr(batch, "run_one", fake)
    assert batch.dispatch(tmp_path, OFFLINE, batch.validate(OFFLINE))
    assert started == ["offline-11"]
    with (
        batch.controller(tmp_path),
        pytest.raises(sqlite3.OperationalError),
        batch.controller(tmp_path),
    ):
        pass


def test_circuit_breaker_pauses_queue_without_replaying(tmp_path, monkeypatch):
    def fake_run(command, **kwargs):
        assert command[command.index("--focus") + 1] == "blind"
        return Namespace(returncode=0)

    monkeypatch.setattr(batch.subprocess, "run", fake_run)
    monkeypatch.setattr(batch, "state", lambda _: {"fallback": True})
    assert batch.dispatch(tmp_path, OFFLINE | {"budget_usd": 1}, ["blind-11", "blind-23"])
    assert (tmp_path / "stop.request").exists()
    assert not (tmp_path / "blind-23").exists()


def test_paid_preview_has_no_side_effects(tmp_path, monkeypatch):
    root = tmp_path / "demo"
    monkeypatch.setattr(batch, "ROOT", tmp_path)
    (tmp_path / "experiments").mkdir()
    (tmp_path / "experiments/crossday-v2.toml").write_text(
        f'model="{batch.MODEL}"\nsteps=1440\nseeds=[11]\ngroups=["after"]\nconcurrency=1\nbudget_usd=10'
    )
    args = Namespace(action="batch", plan="crossday-v2", paid=False, budget_usd=None)
    batch.manage(root, args)
    assert not root.exists()
    args.paid = True
    monkeypatch.setenv("CI", "true")
    with pytest.raises(ValueError, match="disabled in CI"):
        batch.manage(root, args)
    assert not root.exists()


def test_resume_never_overwrites_interrupted_world(tmp_path, monkeypatch):
    root = tmp_path / "study"
    (root / "offline-11").mkdir(parents=True)
    (root / "stop.request").touch()
    started = []

    def fake(root, plan, pending):
        assert not (root / "stop.request").exists()
        started.extend(pending)
        return True

    monkeypatch.setattr(batch, "dispatch", fake)
    (root / "plan.json").write_text(json.dumps(dict(name="smoke", plan=OFFLINE, revision="test")))
    monkeypatch.setattr(batch.subprocess, "check_output", lambda *a, **kw: "test")
    batch.manage(root, Namespace(action="resume", plan="", paid=False, budget_usd=None))
    assert started == ["offline-23"]


def test_budget_retains_unreported_requests_and_partial_audit(tmp_path):
    path = tmp_path / "after-11"
    (path / "isolated").mkdir(parents=True)
    (path / "active.lock").touch()
    db = sqlite3.connect(tmp_path / "budget.sqlite")
    try:
        pool = StudyBudget(db, 10**9)
        pool.hold(123)
        assert batch.budget(tmp_path)["held_usd"] == 123 / 1e9
        report = audit(tmp_path, partial=True)
        assert report["model"] == batch.MODEL
        assert report["unmatched_requests"] == 1
        verify(tmp_path, partial=True)
        report["bound_usd"] = 0
        (tmp_path / "partial/report.json").write_text(json.dumps(report))
        with pytest.raises(ValueError, match="budget"):
            verify(tmp_path, partial=True)
    finally:
        db.close()
