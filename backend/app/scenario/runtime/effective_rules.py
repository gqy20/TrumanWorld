"""Compose immutable bundle rules with active per-run rule overlays."""

from __future__ import annotations

from typing import Any
from collections.abc import Iterable

from app.scenario.runtime.world_design_models import (
    RuleConditionConfig,
    RuleConfigItem,
    RuleOutcomeConfig,
    RuleTriggerConfig,
    WorldDesignRuntimePackage,
)


def build_effective_world_design_package(
    package: WorldDesignRuntimePackage,
    overlays: Iterable[Any] = (),
) -> WorldDesignRuntimePackage:
    """Return a copy of ``package`` with active, validated overlay semantics.

    Bundle assets are never mutated. Overlay templates only project into the
    existing policy/facts namespace or add a deterministic rule item.
    """
    effective = package.model_copy(deep=True)
    policy_values = dict(effective.policy_config.values or {})
    dynamic_rules = []
    active_overlay_ids: list[str] = []

    for overlay in overlays:
        if getattr(overlay, "status", None) != "active":
            continue
        overlay_id = str(getattr(overlay, "id", ""))
        template_id = str(getattr(overlay, "template_id", ""))
        parameters = dict(getattr(overlay, "parameters", None) or {})
        scope = dict(getattr(overlay, "scope", None) or {})
        active_overlay_ids.append(overlay_id)

        if template_id == "location_shutdown":
            location_id = parameters["location_id"]
            _append_policy_location(policy_values, "closed_locations", location_id)
            dynamic_rules.extend(
                _location_overlay_rules(
                    overlay_id=overlay_id,
                    location_id=location_id,
                    action_types=["move", "start_activity"],
                    reason="dynamic_location_shutdown",
                    priority=getattr(overlay, "priority", 0),
                )
            )
        elif template_id == "power_outage":
            location_id = parameters["location_id"]
            _append_policy_location(policy_values, "power_outage_locations", location_id)
            dynamic_rules.append(
                _rule(
                    rule_id=f"dynamic_overlay:{overlay_id}:power_outage",
                    action_types=["work"],
                    conditions=[
                        RuleConditionConfig(fact="actor.location_id", op="eq", value=location_id)
                    ],
                    overlay=overlay,
                    reason="dynamic_power_outage_restriction",
                )
            )
        elif template_id == "action_restriction":
            action_type = parameters["action_type"]
            conditions = _scope_conditions(scope)
            dynamic_rules.append(
                _rule(
                    rule_id=f"dynamic_overlay:{overlay_id}:action_restriction",
                    action_types=[action_type],
                    conditions=conditions,
                    overlay=overlay,
                    reason=str(parameters.get("reason") or "dynamic_action_restriction"),
                )
            )

    effective.policy_config = effective.policy_config.model_copy(update={"values": policy_values})
    effective.rules_config = effective.rules_config.model_copy(
        update={"rules": [*effective.rules_config.rules, *dynamic_rules]}
    )
    effective.active_overlay_ids = active_overlay_ids
    return effective


def _append_policy_location(policy_values: dict[str, Any], key: str, location_id: str) -> None:
    values = list(policy_values.get(key) or [])
    if location_id not in values:
        values.append(location_id)
    policy_values[key] = values


def _location_overlay_rules(
    *,
    overlay_id: str,
    location_id: str,
    action_types: list[str],
    reason: str,
    priority: int,
) -> list[RuleConfigItem]:
    rules = [
        _rule(
            rule_id=f"dynamic_overlay:{overlay_id}:target_location",
            action_types=["move"],
            conditions=[RuleConditionConfig(fact="target_location.id", op="eq", value=location_id)],
            overlay=None,
            reason=reason,
            risk_level="medium",
            priority=priority,
        )
    ]
    if "start_activity" in action_types:
        rules.append(
            _rule(
                rule_id=f"dynamic_overlay:{overlay_id}:actor_location",
                action_types=["start_activity"],
                conditions=[
                    RuleConditionConfig(fact="actor.location_id", op="eq", value=location_id)
                ],
                overlay=None,
                reason=reason,
                risk_level="medium",
                priority=priority,
            )
        )
    return rules


def _scope_conditions(scope: dict[str, Any]) -> list[RuleConditionConfig]:
    conditions: list[RuleConditionConfig] = []
    mapping = {
        "agent_id": "actor.id",
        "location_id": "actor.location_id",
        "role": "actor.role",
    }
    for key, fact in mapping.items():
        value = scope.get(key)
        if value is not None:
            conditions.append(RuleConditionConfig(fact=fact, op="eq", value=value))
    return conditions


def _rule(
    *,
    rule_id: str,
    action_types: list[str],
    conditions: list[RuleConditionConfig],
    overlay: Any | None,
    reason: str,
    risk_level: str | None = None,
    priority: int | None = None,
) -> RuleConfigItem:
    resolved_risk = risk_level or str(getattr(overlay, "risk_level", "low"))
    resolved_priority = priority if priority is not None else int(getattr(overlay, "priority", 0))
    return RuleConfigItem(
        rule_id=rule_id,
        name="Dynamic rule overlay",
        description="Runtime rule overlay scoped to a single simulation run.",
        trigger=RuleTriggerConfig(action_types=action_types),
        conditions=conditions,
        outcome=RuleOutcomeConfig(
            decision="violates_rule",
            reason=reason,
            risk_level=resolved_risk,
            tags=["dynamic_overlay"],
        ),
        priority=max(900, resolved_priority),
        tags=["dynamic_overlay"],
    )
