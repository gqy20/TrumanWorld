from dataclasses import replace
import pytest

from app.agent.social_policy import policy, observe
from app.scenario.bundle_world.heuristics import build_bundle_world_decision
from scripts.social_matrix import policies, measure, prepare
from tests.evaluation.test_social_visit import evening


def test_single_factor_arms_and_visit_dispatch():
    variants = policies()
    base = variants["A"]
    assert variants["K"] == policy.get()
    for key, delta in {
        "B": {"repeat_weight": 0},
        "C": {"rank_reports": True},
        "D": {"multi_peer": True},
        "E": {"motives": True},
        "F": {"decay": True},
        "H": {"visits": True},
    }.items():
        assert variants[key] == replace(base, **delta)
    with observe() as c:
        result = build_bundle_world_decision(
            world=evening(),
            scenario_id="narrative_world",
            nearby_agent_id=None,
            current_location_id="home",
            home_location_id="home",
        )
    assert result.target_location_id == "cafe" and c["visit_move"] == 1


@pytest.mark.asyncio
async def test_fixed_horizon_reuses_one_snapshot_and_restores_policy(monkeypatch):
    from app.infra.settings import get_settings

    settings = get_settings()
    for k, v in dict(
        agent_backend="heuristic",
        director_auto_intervention_enabled=False,
        dynamic_rule_llm_review_enabled=False,
    ).items():
        monkeypatch.setattr(settings, k, v)
    original = policy.get()
    cp = await prepare(42, 60, "shutdown")
    for label in ("A", "G"):
        row = await measure((42, cp, "shutdown", label, 2, 60))
        assert row["checkpoint"] == cp.digest and row["steps"] == row["tick"] == 2
        assert row["decisions"]["autonomous"] > 0
        assert row["unsupported"] == 0 and policy.get() == original
