import subprocess
from pathlib import Path

import pytest

from app.agent import goals
from app.experiments.checkpoint import capture
from app.experiments.review import Review, diagnose, evaluate, propose
from app.infra.settings import get_settings
from app.sim.service import SimulationService
from tests.factories import make_run


def pair(split="optimization"):
    return dict(
        split=split,
        checkpoint=split,
        control_changes=[],
        control_score_changes=[],
        metrics=dict(
            unsupported=[0, 0],
            reports=[2, 2],
            repeated_outings=[2, 1],
            fulfilled=[3, 2],
            partner_pairs=[2, 2],
            recovered=[1, 1],
            productive=[2, 2],
            venues=[1, 1],
            initiators=[2, 2],
        ),
    )


@pytest.fixture(autouse=True)
def policy_baseline(tmp_path, monkeypatch):
    source = Path(goals.__file__).read_text(encoding="utf-8")
    path = tmp_path / "baseline.py"
    path.write_text(
        source.replace(
            f"DEFAULT_REPEAT_HOURS = {goals.DEFAULT_REPEAT_HOURS}", "DEFAULT_REPEAT_HOURS = 24"
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(goals, "__file__", str(path))
    monkeypatch.setattr(goals, "DEFAULT_REPEAT_HOURS", 24)


def test_review_requires_disjoint_evidence_gain_and_manual_approval(tmp_path):
    inputs = dict(
        unsupported=0, reports=0, repeated_outings=2, obstacles=1, recovered=0, partner_pairs=1
    )
    assert "no_disclosure_sample" in diagnose(inputs)
    assert propose(inputs) == 36
    assert propose(dict(inputs, unsupported=1)) is None
    with pytest.raises(ValueError, match="reused"):
        Review(36, [pair(), dict(pair("holdout"), checkpoint="optimization")]).report()
    unstable = Review(36, [pair(), dict(pair("holdout"), control_changes=[2])])
    assert "unstable_baseline" in unstable.report()["blocked_by"]
    for name, values in (
        ("unsupported", [0, 1]),
        ("productive", [3, 1]),
        ("fulfilled", [3, 1]),
        ("partner_pairs", [2, 1]),
        ("repeated_outings", [0, 2]),
    ):
        held = pair("holdout")
        held["metrics"][name] = values
        blocked = Review(36, [pair(), held])
        with pytest.raises(ValueError, match="failed"):
            blocked.decide(approve=True, reviewer="test")
        blocked.decide(approve=False, reviewer="test")
        with pytest.raises(ValueError):
            blocked.export(tmp_path)
    review = Review(36, [pair(), pair("holdout")])
    with pytest.raises(ValueError):
        review.export(tmp_path)
    review.decide(approve=True, reviewer="test")
    out = review.export(tmp_path)
    target = tmp_path / "backend/app/agent/goals.py"
    target.parent.mkdir(parents=True)
    original = Path(goals.__file__).read_text(encoding="utf-8")
    target.write_bytes(original.encode())
    for name in ("apply", "rollback"):
        subprocess.run(["git", "apply", str(out / f"{name}.patch")], cwd=tmp_path, check=True)
        if name == "apply":
            assert "DEFAULT_REPEAT_HOURS = 36" in target.read_text(encoding="utf-8")
    assert target.read_text(encoding="utf-8") == original
    review.value = 48
    with pytest.raises(ValueError, match="changed"):
        review.export(tmp_path)


@pytest.mark.asyncio
async def test_real_branches_cannot_promote_without_gain(
    db_session, archive_inserted_test_runs, monkeypatch
):
    monkeypatch.setattr(get_settings(), "director_auto_intervention_enabled", False)
    initial = goals.repeat_hours.get()
    cases = []
    for key in ("train", "holdout"):
        run = make_run(key, scenario_type="narrative_world")
        db_session.add(run)
        await db_session.commit()
        await SimulationService(db_session).seed_demo_run(key)
        cases.append((await capture(db_session.bind, key), key + "-truman"))
    review = await evaluate(
        db_session.bind, optimization=cases[:1], holdout=cases[1:], steps=1, value=36
    )
    assert "no_demonstrated_gain" in review.report()["blocked_by"]
    assert goals.repeat_hours.get() == initial
    assert len(review.pairs) == 2


@pytest.mark.parametrize("parameter", ["report_weight", "repeat_weight"])
def test_scoped_policy_export_and_bounds(parameter, tmp_path):
    review = Review(40, [pair(), pair("holdout")], parameter)
    assert "social_policy.py" in review.report()["patch"]
    assert f"+    {parameter}: int = 40" in review.report()["patch"]
    review.decide(approve=True, reviewer="tester")
    out = review.export(tmp_path)
    assert f"-    {parameter}: int = 40" in (out / "rollback.patch").read_text()
    with pytest.raises(ValueError):
        Review(1000, [], parameter)
    with pytest.raises(ValueError):
        Review(1, [], "multi_peer")
    noisy = Review(40, [pair(), dict(pair("holdout"), control_score_changes=["spoken"])], parameter)
    assert "unstable_baseline" in noisy.report()["blocked_by"]
