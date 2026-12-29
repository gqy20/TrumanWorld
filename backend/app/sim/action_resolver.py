from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from app.scenario.runtime.governance_executor import execute_governance
from app.scenario.runtime.rule_evaluator import evaluate_rules
from app.scenario.runtime.world_design_models import (
    GovernanceExecutionResult,
    RuleEvaluationResult,
    WorldDesignRuntimePackage,
)
from app.sim.town_civic import cafe_closed
from app.sim.world import AgentState, ListingState, WorldState
from app.sim.dynamic_rules import DynamicRuleError, validate_rule_spec

SUPPORTED_ACTIONS = frozenset(
    {
        "move",
        "talk",
        "work",
        "rest",
        "start_activity",
        "interrupt_activity",
        "encounter_resolved",
        "list_asset",
        "cancel_listing",
        "buy_listing",
        "propose_rule",
    }
)


def _parse_price_cents(raw: Any) -> int | None:
    """LLM 报价（货币单位 float）-> 整数分；非法/非正/非有限返回 None。"""
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None
    value = float(raw)
    if not math.isfinite(value) or value <= 0:
        return None
    cents = round(value * 100)
    return cents if cents > 0 else None


@dataclass
class PlanUpdate:
    """Represents a request to update the agent's current plan."""

    reason: str
    new_morning: str | None = None
    new_daytime: str | None = None
    new_evening: str | None = None


@dataclass
class ActionIntent:
    agent_id: str
    action_type: str
    target_location_id: str | None = None
    target_agent_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    plan_update: PlanUpdate | None = None  # Optional plan update request
    ignored_encounter: dict[str, str] | None = None


@dataclass
class ActionResult:
    accepted: bool
    action_type: str
    reason: str
    event_payload: dict[str, Any] = field(default_factory=dict)
    rule_evaluation: RuleEvaluationResult | None = None
    governance_execution: GovernanceExecutionResult | None = None
    observer_memories: dict[str, str] = field(default_factory=dict, repr=False)


class ActionResolver:
    """Validates and applies agent action intents.

    Maintains a per-tick set of agents already involved in a talk exchange
    to enforce turn-based conversation: within a single tick only one side
    of a pair may initiate talk, so the other side will see the message in
    their next-tick recent_events and can reply naturally.
    """

    STANDARD_ACTIONS = SUPPORTED_ACTIONS

    def __init__(self, world_design_package: WorldDesignRuntimePackage | None = None) -> None:
        # Agents that have completed (accepted) a talk this tick — blocks further talk.
        self._talked_agents: set[str] = set()
        # Agents pre-registered as talk targets this tick — blocks non-talk actions.
        self._prefilled_targets: set[str] = set()
        # Scheduler-provided conversation roles for this tick.
        self._conversation_roles: dict[str, str] = {}
        self._conversation_ids: dict[str, str] = {}
        self._conversation_participants: dict[str, list[str]] = {}
        self._world_design_package = world_design_package

    def reset_tick(self) -> None:
        """Clear per-tick state at the start of each tick."""
        self._talked_agents.clear()
        self._prefilled_targets.clear()
        self._conversation_roles.clear()
        self._conversation_ids.clear()
        self._conversation_participants.clear()

    def prefill_conversation_assignments(
        self,
        conversation_assignments: dict[str, dict[str, object]],
    ) -> None:
        """Register scheduler assignments, including role and conversation id."""
        for agent_id, assignment in conversation_assignments.items():
            role = assignment.get("role")
            if isinstance(role, str):
                self._conversation_roles[agent_id] = role
            conversation_id = assignment.get("conversation_id")
            if isinstance(conversation_id, str):
                self._conversation_ids[agent_id] = conversation_id
            participant_ids = assignment.get("participant_ids")
            if isinstance(participant_ids, list):
                self._conversation_participants[agent_id] = [
                    participant_id
                    for participant_id in participant_ids
                    if isinstance(participant_id, str)
                ]

        listener_agent_ids = {
            agent_id
            for agent_id, assignment in conversation_assignments.items()
            if assignment.get("role") == "listener"
        }
        self._prefilled_targets.update(listener_agent_ids)

    def resolve(self, world: WorldState, intent: ActionIntent) -> ActionResult:
        rule_evaluation = self._evaluate_rules(world, intent)
        governance_execution = self._execute_governance(world, intent, rule_evaluation)
        agent = world.get_agent(intent.agent_id)
        if agent is None:
            return self._build_result(
                accepted=False,
                action_type=intent.action_type,
                reason="agent_not_found",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": None,
                    **intent.payload,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        if intent.action_type == "interrupt_activity":
            return self._resolve_interrupt_activity(
                world,
                intent,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        if intent.action_type == "propose_rule":
            return self._resolve_rule_proposal(
                world,
                intent,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        if intent.action_type not in self.STANDARD_ACTIONS:
            return self._build_result(
                accepted=False,
                action_type=intent.action_type,
                reason="unsupported_action",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": agent.location_id,
                    "target_agent_id": intent.target_agent_id,
                    **intent.payload,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        is_encounter_response = intent.action_type in {"talk", "encounter_resolved"} and isinstance(
            intent.payload.get("encounter_id"), str
        )
        is_conversation_response = (
            intent.action_type == "talk" and intent.agent_id in self._conversation_ids
        )
        is_social_response = is_encounter_response or is_conversation_response
        if agent.movement is not None and not is_social_response:
            return self._build_result(
                accepted=False,
                action_type=intent.action_type,
                reason="agent_in_transit",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": None,
                    "movement_id": agent.movement.id,
                    "from_location_id": agent.movement.from_location_id,
                    "to_location_id": agent.movement.to_location_id,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        if agent.activity is not None and agent.activity.is_active and not is_social_response:
            return self._build_result(
                accepted=False,
                action_type=intent.action_type,
                reason="agent_busy",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": agent.location_id,
                    "activity_id": agent.activity.id,
                    "activity_type": agent.activity.activity_type,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        if governance_execution is not None and governance_execution.decision == "block":
            return self._build_rule_rejection(
                agent.location_id,
                intent,
                rule_evaluation,
                governance_execution,
                world,
            )

        if intent.action_type in {"work", "move", "start_activity"}:
            destination = (
                agent.location_id
                if intent.action_type == "work"
                else intent.target_location_id or agent.location_id
            )
            if cafe_closed(world, destination):
                return self._build_result(
                    False,
                    intent.action_type,
                    "cafe_closed",
                    event_payload={"agent_id": agent.id, "location_id": destination},
                    rule_evaluation=rule_evaluation,
                    governance_execution=governance_execution,
                )

        return self._resolve_standard(
            world,
            intent,
            rule_evaluation=rule_evaluation,
            governance_execution=governance_execution,
        )

    def _resolve_rule_proposal(
        self,
        world: WorldState,
        intent: ActionIntent,
        *,
        rule_evaluation: RuleEvaluationResult | None,
        governance_execution: GovernanceExecutionResult | None,
    ) -> ActionResult:
        agent = world.get_agent(intent.agent_id)
        payload = dict(intent.payload)
        template_id = payload.get("template_id")
        parameters = payload.get("parameters")
        scope = payload.get("scope")
        duration_ticks = payload.get("duration_ticks", 12)
        if not isinstance(duration_ticks, int) or duration_ticks <= 0:
            return self._build_result(
                False,
                "propose_rule",
                "invalid_duration_ticks",
                event_payload={"agent_id": intent.agent_id, **payload},
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if duration_ticks > 288:
            return self._build_result(
                False,
                "propose_rule",
                "duration_ticks_exceeds_limit",
                event_payload={"agent_id": intent.agent_id, **payload},
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        try:
            normalized_parameters, normalized_scope = validate_rule_spec(
                template_id=template_id if isinstance(template_id, str) else "",
                parameters=parameters if isinstance(parameters, dict) else None,
                scope=scope if isinstance(scope, dict) else None,
                start_tick=world.current_tick,
                end_tick=world.current_tick + duration_ticks,
                priority=payload.get("priority", 0),
                risk_level=payload.get("risk_level", "low"),
            )
        except (DynamicRuleError, TypeError, ValueError) as exc:
            return self._build_result(
                False,
                "propose_rule",
                str(exc),
                event_payload={"agent_id": intent.agent_id, **payload},
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        return self._build_result(
            True,
            "propose_rule",
            "proposal_submitted",
            event_payload={
                "agent_id": intent.agent_id,
                "location_id": agent.location_id if agent else None,
                "template_id": template_id,
                "parameters": normalized_parameters,
                "scope": normalized_scope,
                "reason": str(payload.get("reason") or ""),
                "risk_level": payload.get("risk_level", "low"),
                "priority": payload.get("priority", 0),
                "duration_ticks": duration_ticks,
            },
            rule_evaluation=rule_evaluation,
            governance_execution=governance_execution,
        )

    def _resolve_standard(
        self,
        world: WorldState,
        intent: ActionIntent,
        *,
        rule_evaluation: RuleEvaluationResult | None,
        governance_execution: GovernanceExecutionResult | None,
    ) -> ActionResult:
        """Route standard actions to their dedicated resolvers.

        Standard actions are: move, talk, work, rest.
        """
        # Check work_ban restriction
        if intent.action_type == "work" and world.has_restriction(
            intent.agent_id, "work_ban", scope_value="work"
        ):
            return self._build_result(
                False,
                intent.action_type,
                "work_ban",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": actor.location_id
                    if (actor := world.get_agent(intent.agent_id))
                    else None,
                    **intent.payload,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        if self._conversation_roles.get(intent.agent_id) == "listener":
            if intent.action_type == "talk":
                # LLM 可能返回短 id（如 "alice"），事件 payload 的 target_agent_id
                # 必须是可落库的完整 id，否则触发外键违规。
                listener_target = (
                    self._resolve_target_agent(world, intent.target_agent_id)
                    if intent.target_agent_id
                    else None
                )
                event_payload = {
                    "agent_id": intent.agent_id,
                    "location_id": actor.location_id
                    if (actor := world.get_agent(intent.agent_id))
                    else None,
                    "target_agent_id": listener_target.id if listener_target else None,
                }
                if listener_target is None and intent.target_agent_id:
                    event_payload["requested_target_agent_id"] = intent.target_agent_id
                self._append_conversation_metadata(intent.agent_id, event_payload)
                return self._build_result(
                    False,
                    intent.action_type,
                    "conversation_turn_taken",
                    event_payload=event_payload,
                    rule_evaluation=rule_evaluation,
                    governance_execution=governance_execution,
                )

        # If this agent is pre-registered as a talk target this tick,
        # suppress non-talk actions so no spurious rest/work/move appears
        # alongside the talk event in the timeline.
        agent = world.get_agent(intent.agent_id)
        if intent.agent_id in self._prefilled_targets and intent.action_type != "talk":
            event_payload = {
                "agent_id": intent.agent_id,
                "location_id": agent.location_id if agent else None,
            }
            self._append_conversation_metadata(intent.agent_id, event_payload)
            return self._build_result(
                False,
                intent.action_type,
                "agent_in_conversation",
                event_payload=event_payload,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        if intent.action_type == "move":
            return self._resolve_move(
                world,
                intent,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if intent.action_type == "talk":
            return self._resolve_talk(
                world,
                intent,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if intent.action_type == "work":
            return self._resolve_work(
                world,
                intent,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if intent.action_type == "start_activity":
            return self._resolve_start_activity(
                world,
                intent,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if intent.action_type == "list_asset":
            return self._resolve_list_asset(
                world,
                intent,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if intent.action_type == "cancel_listing":
            return self._resolve_cancel_listing(
                world,
                intent,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if intent.action_type == "buy_listing":
            return self._resolve_buy_listing(
                world,
                intent,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if intent.action_type == "encounter_resolved":
            return self._build_result(
                accepted=True,
                action_type="encounter_resolved",
                reason="accepted",
                event_payload={
                    "agent_id": intent.agent_id,
                    "target_agent_id": intent.target_agent_id,
                    "location_id": agent.location_id if agent else None,
                    **intent.payload,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        # rest and other standard actions
        return self._build_result(
            accepted=True,
            action_type=intent.action_type,
            reason="accepted",
            event_payload={
                "agent_id": intent.agent_id,
                "location_id": agent.location_id if agent else None,
                **intent.payload,
            },
            rule_evaluation=rule_evaluation,
            governance_execution=governance_execution,
        )

    def _resolve_move(
        self,
        world: WorldState,
        intent: ActionIntent,
        *,
        rule_evaluation: RuleEvaluationResult | None,
        governance_execution: GovernanceExecutionResult | None,
    ) -> ActionResult:
        agent = world.get_agent(intent.agent_id)
        if agent is None:
            return self._build_result(
                False,
                "move",
                "agent_not_found",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": None,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        if intent.target_location_id is None:
            return self._build_result(
                False,
                "move",
                "missing_target_location",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": agent.location_id,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        destination = world.get_location(intent.target_location_id)
        if destination is None:
            return self._build_result(
                False,
                "move",
                "location_not_found",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": agent.location_id,
                    "to_location_id": intent.target_location_id,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        if agent.location_id == intent.target_location_id:
            return self._build_result(
                False,
                "move",
                "already_at_location",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": agent.location_id,
                    "to_location_id": intent.target_location_id,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        if world.destination_occupancy(destination.id) >= destination.capacity:
            return self._build_result(
                False,
                "move",
                "location_full",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": agent.location_id,
                    "to_location_id": intent.target_location_id,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        movement = world.start_agent_movement(intent.agent_id, intent.target_location_id)
        return self._build_result(
            accepted=True,
            action_type="move",
            reason="accepted",
            event_payload={
                **intent.payload,
                "agent_id": intent.agent_id,
                **movement.to_event_payload(),
            },
            rule_evaluation=rule_evaluation,
            governance_execution=governance_execution,
        )

    def _resolve_list_asset(
        self,
        world: WorldState,
        intent: ActionIntent,
        *,
        rule_evaluation: RuleEvaluationResult | None,
        governance_execution: GovernanceExecutionResult | None,
    ) -> ActionResult:
        agent = world.get_agent(intent.agent_id)
        location_id = agent.location_id if agent else None
        base_payload = {
            "agent_id": intent.agent_id,
            "location_id": location_id,
            **intent.payload,
        }
        asset_id = intent.payload.get("asset_id")
        asset = world.get_asset(asset_id) if isinstance(asset_id, str) else None
        if asset is None:
            return self._build_result(
                False,
                "list_asset",
                "asset_not_found",
                event_payload=base_payload,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if asset.owner_agent_id != intent.agent_id:
            return self._build_result(
                False,
                "list_asset",
                "not_asset_owner",
                event_payload=base_payload,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if world.open_listing_for_asset(asset.id) is not None:
            return self._build_result(
                False,
                "list_asset",
                "listing_exists",
                event_payload=base_payload,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        price_cents = _parse_price_cents(intent.payload.get("asking_price"))
        if price_cents is None:
            return self._build_result(
                False,
                "list_asset",
                "invalid_price",
                event_payload=base_payload,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        listing_id = f"listing-{asset.id}-{world.current_tick + 1}-{uuid4().hex[:12]}"
        world.market_listings[listing_id] = ListingState(
            id=listing_id,
            asset_id=asset.id,
            seller_agent_id=intent.agent_id,
            asking_price_cents=price_cents,
            status="open",
            created_tick=world.current_tick + 1,
        )
        return self._build_result(
            accepted=True,
            action_type="list_asset",
            reason="accepted",
            event_payload={
                "agent_id": intent.agent_id,
                "location_id": location_id,
                "asset_id": asset.id,
                "asset_kind": asset.kind,
                "listing_id": listing_id,
                "asking_price_cents": price_cents,
                "seller_agent_id": intent.agent_id,
            },
            rule_evaluation=rule_evaluation,
            governance_execution=governance_execution,
        )

    def _resolve_cancel_listing(
        self,
        world: WorldState,
        intent: ActionIntent,
        *,
        rule_evaluation: RuleEvaluationResult | None,
        governance_execution: GovernanceExecutionResult | None,
    ) -> ActionResult:
        agent = world.get_agent(intent.agent_id)
        location_id = agent.location_id if agent else None
        base_payload = {
            "agent_id": intent.agent_id,
            "location_id": location_id,
            **intent.payload,
        }
        listing_id = intent.payload.get("listing_id")
        listing = world.get_listing(listing_id) if isinstance(listing_id, str) else None
        if listing is None:
            return self._build_result(
                False,
                "cancel_listing",
                "listing_not_found",
                event_payload=base_payload,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if listing.status != "open":
            return self._build_result(
                False,
                "cancel_listing",
                "listing_not_open",
                event_payload=base_payload,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if listing.seller_agent_id != intent.agent_id:
            return self._build_result(
                False,
                "cancel_listing",
                "not_seller",
                event_payload=base_payload,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        listing.status = "cancelled"
        return self._build_result(
            accepted=True,
            action_type="cancel_listing",
            reason="accepted",
            event_payload={
                "agent_id": intent.agent_id,
                "location_id": location_id,
                "listing_id": listing.id,
                "asset_id": listing.asset_id,
            },
            rule_evaluation=rule_evaluation,
            governance_execution=governance_execution,
        )

    def _resolve_buy_listing(
        self,
        world: WorldState,
        intent: ActionIntent,
        *,
        rule_evaluation: RuleEvaluationResult | None,
        governance_execution: GovernanceExecutionResult | None,
    ) -> ActionResult:
        agent = world.get_agent(intent.agent_id)
        location_id = agent.location_id if agent else None
        base_payload = {
            "agent_id": intent.agent_id,
            "location_id": location_id,
            **intent.payload,
        }

        def reject(reason: str) -> ActionResult:
            return self._build_result(
                False,
                "buy_listing",
                reason,
                event_payload=dict(base_payload),
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        listing_id = intent.payload.get("listing_id")
        listing = world.get_listing(listing_id) if isinstance(listing_id, str) else None
        if listing is None:
            return reject("listing_not_found")
        if listing.status != "open":
            return reject("listing_not_open")
        if listing.seller_agent_id == intent.agent_id:
            return reject("cannot_buy_own_listing")
        price_cents = listing.asking_price_cents
        balance = world.economic_balances.get(intent.agent_id, 0)
        if balance < price_cents:
            return reject("insufficient_funds")
        asset = world.get_asset(listing.asset_id)
        if asset is None:
            return reject("asset_not_found")

        # In-memory settlement keeps same-tick races first-come-first-served;
        # the durable settlement rides the tick transaction (MarketPersistence).
        listing.status = "sold"
        listing.buyer_agent_id = intent.agent_id
        listing.sold_tick = world.current_tick + 1
        listing.sold_price_cents = price_cents
        asset.owner_agent_id = intent.agent_id
        world.economic_balances[intent.agent_id] = balance - price_cents
        world.economic_balances[listing.seller_agent_id] = (
            world.economic_balances.get(listing.seller_agent_id, 0) + price_cents
        )
        return self._build_result(
            accepted=True,
            action_type="buy_listing",
            reason="accepted",
            event_payload={
                "agent_id": intent.agent_id,
                "location_id": location_id,
                "listing_id": listing.id,
                "asset_id": asset.id,
                "asset_kind": asset.kind,
                "asset_location_id": asset.location_id,
                "seller_agent_id": listing.seller_agent_id,
                "price_cents": price_cents,
            },
            rule_evaluation=rule_evaluation,
            governance_execution=governance_execution,
        )

    def _resolve_start_activity(
        self,
        world: WorldState,
        intent: ActionIntent,
        *,
        rule_evaluation: RuleEvaluationResult | None,
        governance_execution: GovernanceExecutionResult | None,
    ) -> ActionResult:
        agent = world.get_agent(intent.agent_id)
        from app.sim.town_business import purchase_error

        activity_type = intent.payload.get("activity_type")
        duration_seconds = intent.payload.get("duration_seconds")
        if agent is None:
            reason = "agent_not_found"
        elif not isinstance(activity_type, str) or not activity_type:
            reason = "missing_activity_type"
        elif duration_seconds is not None and (
            not isinstance(duration_seconds, int | float) or duration_seconds < 0
        ):
            reason = "invalid_activity_duration"
        elif (
            intent.target_location_id is not None
            and world.get_location(intent.target_location_id) is None
        ):
            reason = "location_not_found"
        elif target_error := world.validate_activity_target(
            activity_type,
            intent.target_location_id,
            agent.location_id,
        ):
            reason = target_error
        elif (
            (place := world.locations.get(intent.target_location_id or agent.location_id))
            and place.location_type == "home"
            and place.id != agent.home_location_id
            and any(p.home_room and p.home_location_id == place.id for p in world.agents.values())
        ):
            reason = "not_own_residence"
        elif activity_type in world.recent_completions(agent.id):
            reason = "activity_recently_completed"
        elif world.get_activity_definition(activity_type) is None and duration_seconds is None:
            reason = "missing_activity_duration"
        elif error := purchase_error(
            world, agent.id, activity_type, intent.target_location_id or agent.location_id
        ):
            reason = error
        else:
            activity = world.start_agent_activity(
                intent.agent_id,
                activity_type,
                duration_seconds=(
                    float(duration_seconds) if isinstance(duration_seconds, int | float) else None
                ),
                target_location_id=intent.target_location_id,
                parent_intent_id=(
                    intent.payload.get("intent_id")
                    if isinstance(intent.payload.get("intent_id"), str)
                    else None
                ),
            )
            return self._build_result(
                True,
                "activity_started",
                "accepted",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": agent.location_id,
                    "activity_id": activity.id,
                    "activity_type": activity.activity_type,
                    "activity_status": activity.status,
                    "step_index": activity.step_index,
                    "target_entity_id": activity.target_entity_id,
                    "started_at_world_time": activity.started_at_world_time.isoformat(),
                    "expected_end_world_time": (
                        activity.expected_end_world_time.isoformat()
                        if activity.expected_end_world_time is not None
                        else None
                    ),
                    "duration_seconds": activity.duration_seconds,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        return self._build_result(
            False,
            "start_activity",
            reason,
            event_payload={
                "agent_id": intent.agent_id,
                "location_id": agent.location_id if agent else None,
                "activity_type": activity_type,
            },
            rule_evaluation=rule_evaluation,
            governance_execution=governance_execution,
        )

    def _resolve_interrupt_activity(
        self,
        world: WorldState,
        intent: ActionIntent,
        *,
        rule_evaluation: RuleEvaluationResult | None,
        governance_execution: GovernanceExecutionResult | None,
    ) -> ActionResult:
        reason = intent.payload.get("reason", "interrupted_by_intent")
        if not isinstance(reason, str) or not reason:
            reason = "interrupted_by_intent"
        agent = world.get_agent(intent.agent_id)
        if (
            agent is not None
            and agent.activity is not None
            and agent.activity.is_active
            and not agent.activity.interruptible
        ):
            return self._build_result(
                False,
                "interrupt_activity",
                "activity_not_interruptible",
                event_payload={"agent_id": intent.agent_id, "activity_id": agent.activity.id},
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        activity = world.interrupt_agent_activity(intent.agent_id, reason)
        if activity is None:
            return self._build_result(
                False,
                "interrupt_activity",
                "no_active_activity",
                event_payload={"agent_id": intent.agent_id},
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        return self._build_result(
            True,
            "activity_interrupted",
            reason,
            event_payload={
                "agent_id": intent.agent_id,
                "activity_id": activity.id,
                "activity_type": activity.activity_type,
                "activity_status": activity.status,
                "interruption_reason": activity.interruption_reason,
                "occurred_at_world_time": world.current_time.isoformat(),
            },
            rule_evaluation=rule_evaluation,
            governance_execution=governance_execution,
        )

    def _resolve_talk(
        self,
        world: WorldState,
        intent: ActionIntent,
        *,
        rule_evaluation: RuleEvaluationResult | None,
        governance_execution: GovernanceExecutionResult | None,
    ) -> ActionResult:
        agent = world.get_agent(intent.agent_id)
        target = self._resolve_target_agent(world, intent.target_agent_id)
        requested_target_agent_id = intent.target_agent_id
        if agent is None:
            return self._build_result(
                False,
                "talk",
                "agent_not_found",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": None,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if target is None:
            return self._build_result(
                False,
                "talk",
                "target_not_found",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": agent.location_id,
                    "target_agent_id": None,
                    "requested_target_agent_id": requested_target_agent_id,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        if agent.room_id != target.room_id or (
            agent.location_id != target.location_id and not intent.payload.get("encounter_id")
        ):
            event_payload: dict[str, Any] = {
                "agent_id": intent.agent_id,
                "location_id": agent.location_id,
                "target_agent_id": target.id,
            }
            if requested_target_agent_id and requested_target_agent_id != target.id:
                event_payload["requested_target_agent_id"] = requested_target_agent_id
            return self._build_result(
                False,
                "talk",
                "target_not_nearby",
                event_payload=event_payload,
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        reserved = self._conversation_ids.get(target.id)
        if (
            self._conversation_roles.get(target.id) == "acting"
            or self._conversation_roles.get(intent.agent_id) == "blocked"
            or (reserved and self._conversation_ids.get(intent.agent_id) != reserved)
        ):
            return self._build_result(
                False,
                "talk",
                "target_busy",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": agent.location_id,
                    "target_agent_id": target.id,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )
        # Enforce turn-based conversation: if either participant has already
        # spoken this tick, reject this intent so the other side receives the
        # message in next-tick recent_events and can reply coherently.
        if intent.agent_id in self._talked_agents or target.id in self._talked_agents:
            return self._build_result(
                False,
                "talk",
                "conversation_turn_taken",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": agent.location_id,
                    "target_agent_id": target.id,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        self._talked_agents.add(intent.agent_id)
        self._talked_agents.add(target.id)

        paused_activity_ids: list[str] = []
        paused_movement_ids: list[str] = []
        encounter_id = intent.payload.get("encounter_id")
        if isinstance(encounter_id, str):
            conversation_id = self._conversation_ids.get(intent.agent_id)
            for participant_id in (intent.agent_id, target.id):
                paused = world.pause_agent_activity(
                    participant_id,
                    reason="encounter_conversation",
                    encounter_id=encounter_id,
                    conversation_id=conversation_id,
                )
                if paused is not None:
                    paused_activity_ids.append(paused.id)
                paused_movement = world.pause_agent_movement(
                    participant_id,
                    encounter_id=encounter_id,
                    conversation_id=conversation_id,
                )
                if paused_movement is not None:
                    paused_movement_ids.append(paused_movement.id)
                else:
                    participant = world.get_agent(participant_id)
                    movement = participant.movement if participant is not None else None
                    if (
                        movement is not None
                        and movement.state == "paused"
                        and movement.paused_for_encounter_id == encounter_id
                        and movement.id not in paused_movement_ids
                    ):
                        paused_movement_ids.append(movement.id)

        event_payload = {
            **intent.payload,
            "agent_id": intent.agent_id,
            "target_agent_id": target.id,
            "location_id": agent.location_id,
            "message": intent.payload.get("message") or "",
            "conversation_event_type": "speech",
            "speaker_agent_id": intent.agent_id,
            "paused_activity_ids": paused_activity_ids,
            "paused_movement_ids": paused_movement_ids,
        }
        # Only the scheduler can grant access to a conversation.
        for key in ("participant_ids", "conversation_id", "conversation_role", "outing_id"):
            event_payload.pop(key, None)
        self._append_conversation_metadata(intent.agent_id, event_payload)

        return self._build_result(
            accepted=True,
            action_type="talk",
            reason="accepted",
            event_payload=event_payload,
            rule_evaluation=rule_evaluation,
            governance_execution=governance_execution,
        )

    def _resolve_target_agent(
        self,
        world: WorldState,
        raw_target_agent_id: str | None,
    ) -> AgentState | None:
        if raw_target_agent_id is None:
            return None

        candidate = raw_target_agent_id.strip()
        if not candidate:
            return None

        exact = world.get_agent(candidate)
        if exact is not None:
            return exact

        normalized_candidates = [candidate.lower()]
        candidate_tail = candidate.rsplit("-", 1)[-1].strip().lower()
        if candidate_tail and candidate_tail not in normalized_candidates:
            normalized_candidates.append(candidate_tail)

        matched = []
        for agent in world.agents.values():
            agent_id_lower = agent.id.lower()
            agent_name_lower = agent.name.lower()
            agent_suffix_lower = agent.id.rsplit("-", 1)[-1].lower()
            if any(
                normalized == agent_id_lower
                or normalized == agent_name_lower
                or normalized == agent_suffix_lower
                for normalized in normalized_candidates
            ):
                matched.append(agent)

        if len(matched) == 1:
            return matched[0]
        return None

    def _resolve_work(
        self,
        world: WorldState,
        intent: ActionIntent,
        *,
        rule_evaluation: RuleEvaluationResult | None,
        governance_execution: GovernanceExecutionResult | None,
    ) -> ActionResult:
        agent = world.get_agent(intent.agent_id)
        if agent is None:
            return self._build_result(
                False,
                "work",
                "agent_not_found",
                event_payload={
                    "agent_id": intent.agent_id,
                    "location_id": None,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        location = world.get_location(agent.location_id)
        location_type = location.location_type if location is not None else None
        is_at_workplace = bool(agent.workplace_id) and agent.location_id == agent.workplace_id
        work_friendly_location = location_type in {"office", "hospital", "cafe", "shop"}

        # Soft guard: if an agent is at home or otherwise lacks a credible work
        # context, convert the action into rest instead of persisting work@home.
        if not is_at_workplace and not work_friendly_location:
            return self._build_result(
                accepted=True,
                action_type="rest",
                reason="downgraded_invalid_work_context",
                event_payload={
                    **intent.payload,
                    "agent_id": intent.agent_id,
                    "location_id": agent.location_id,
                },
                rule_evaluation=rule_evaluation,
                governance_execution=governance_execution,
            )

        return self._build_result(
            accepted=True,
            action_type="work",
            reason="accepted",
            event_payload={
                **intent.payload,
                "agent_id": intent.agent_id,
                "location_id": agent.location_id,
            },
            rule_evaluation=rule_evaluation,
            governance_execution=governance_execution,
        )

    def _evaluate_rules(
        self,
        world: WorldState,
        intent: ActionIntent,
    ) -> RuleEvaluationResult | None:
        if self._world_design_package is None:
            return None
        return evaluate_rules(world=world, intent=intent, package=self._world_design_package)

    def _execute_governance(
        self,
        world: WorldState,
        intent: ActionIntent,
        rule_evaluation: RuleEvaluationResult | None,
    ) -> GovernanceExecutionResult | None:
        if self._world_design_package is None:
            return None
        return execute_governance(
            world=world,
            intent=intent,
            rule_evaluation=rule_evaluation,
            package=self._world_design_package,
        )

    def _build_rule_rejection(
        self,
        current_location_id: str | None,
        intent: ActionIntent,
        rule_evaluation: RuleEvaluationResult | None,
        governance_execution: GovernanceExecutionResult | None,
        world: WorldState,
    ) -> ActionResult:
        event_payload = {
            "agent_id": intent.agent_id,
            "location_id": current_location_id,
            **intent.payload,
        }
        if intent.target_location_id is not None:
            event_payload["to_location_id"] = intent.target_location_id
        if intent.target_agent_id is not None:
            # 事件 payload 的 target_agent_id 必须是完整可落库 id（外键约束），
            # 解析失败时保留原始值到 requested_target_agent_id 供上下文参考。
            rejection_target = self._resolve_target_agent(world, intent.target_agent_id)
            if rejection_target is not None:
                event_payload["target_agent_id"] = rejection_target.id
            else:
                event_payload["target_agent_id"] = None
                event_payload["requested_target_agent_id"] = intent.target_agent_id
        return self._build_result(
            accepted=False,
            action_type=intent.action_type,
            reason=(
                (governance_execution.reason if governance_execution is not None else None)
                or (rule_evaluation.reason if rule_evaluation is not None else None)
                or (
                    governance_execution.decision
                    if governance_execution is not None
                    else intent.action_type
                )
            ),
            event_payload=event_payload,
            rule_evaluation=rule_evaluation,
            governance_execution=governance_execution,
        )

    def _build_result(
        self,
        accepted: bool,
        action_type: str,
        reason: str,
        event_payload: dict[str, Any],
        *,
        rule_evaluation: RuleEvaluationResult | None,
        governance_execution: GovernanceExecutionResult | None,
    ) -> ActionResult:
        payload = dict(event_payload)
        if rule_evaluation is not None:
            payload["rule_evaluation"] = rule_evaluation.model_dump()
        if governance_execution is not None:
            payload["governance_execution"] = governance_execution.model_dump()
        return ActionResult(
            accepted=accepted,
            action_type=action_type,
            reason=reason,
            event_payload=payload,
            rule_evaluation=rule_evaluation,
            governance_execution=governance_execution,
        )

    def _append_conversation_metadata(
        self,
        agent_id: str,
        event_payload: dict[str, Any],
    ) -> None:
        if conversation_id := self._conversation_ids.get(agent_id):
            event_payload["conversation_id"] = conversation_id
        if conversation_role := self._conversation_roles.get(agent_id):
            event_payload["conversation_role"] = conversation_role
        if participant_ids := self._conversation_participants.get(agent_id):
            event_payload["participant_ids"] = participant_ids
