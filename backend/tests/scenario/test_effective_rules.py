from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

from app.scenario.runtime.effective_rules import build_effective_world_design_package
from app.scenario.runtime.rule_evaluator import evaluate_rules
from app.scenario.runtime.world_design import load_world_design_runtime_package
from app.sim.action_resolver import ActionIntent
from app.sim.world import AgentState, LocationState, WorldState


def _overlay(
    overlay_id: str,
    template_id: str,
    parameters: dict,
    *,
    scope: dict | None = None,
    priority: int = 950,
    risk_level: str = "medium",
):
    return SimpleNamespace(
        id=overlay_id,
        status="active",
        template_id=template_id,
        parameters=parameters,
        scope=scope or {},
        priority=priority,
        risk_level=risk_level,
    )


def _world() -> WorldState:
    return WorldState(
        current_time=datetime(2026, 3, 2, 12, 0),
        locations={
            "home": LocationState(id="home", name="Home", location_type="home"),
            "cafe": LocationState(id="cafe", name="Cafe", location_type="cafe"),
        },
        agents={
            "alice": AgentState(
                id="alice",
                name="Alice",
                location_id="home",
                status={"world_role": "resident"},
            )
        },
    )


def test_location_shutdown_overlay_is_composed_without_mutating_bundle():
    package = load_world_design_runtime_package("narrative_world", force_reload=True)
    effective = build_effective_world_design_package(
        package,
        [_overlay("overlay-1", "location_shutdown", {"location_id": "cafe"})],
    )

    assert "cafe" in effective.policy_config.values["closed_locations"]
    assert "cafe" not in package.policy_config.values["closed_locations"]
    assert effective.active_overlay_ids == ["overlay-1"]

    result = evaluate_rules(
        world=_world(),
        intent=ActionIntent(agent_id="alice", action_type="move", target_location_id="cafe"),
        package=effective,
    )
    assert result.decision == "violates_rule"
    assert result.matched_overlay_ids == ["overlay-1"]


def test_action_restriction_overlay_matches_scoped_actor():
    package = load_world_design_runtime_package("narrative_world", force_reload=True)
    effective = build_effective_world_design_package(
        package,
        [
            _overlay(
                "overlay-2",
                "action_restriction",
                {"action_type": "work"},
                scope={"agent_id": "alice"},
            )
        ],
    )

    result = evaluate_rules(
        world=_world(),
        intent=ActionIntent(agent_id="alice", action_type="work"),
        package=effective,
    )
    assert result.decision == "violates_rule"
    assert result.matched_overlay_ids == ["overlay-2"]


def test_inactive_overlay_is_ignored():
    package = load_world_design_runtime_package("narrative_world", force_reload=True)
    overlay = _overlay("overlay-3", "power_outage", {"location_id": "home"})
    overlay.status = "revoked"
    effective = build_effective_world_design_package(package, [overlay])

    assert effective.active_overlay_ids == []
    assert "home" not in effective.policy_config.values["power_outage_locations"]
