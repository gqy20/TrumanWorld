from datetime import datetime

from app.scenario.runtime.world_design_models import (
    PolicyConfig,
    RuleConditionConfig,
    RuleConfigItem,
    RuleOutcomeConfig,
    RuleTriggerConfig,
    RulesConfig,
    WorldDesignRuntimePackage,
)
from app.sim.action_resolver import ActionIntent, ActionResolver
from app.sim.conversation_scheduler import ConversationScheduler
from app.sim.runner import SimulationRunner
from app.sim.world import ActiveConversationState, AgentState, LocationState, WorldState


def build_world() -> WorldState:
    home = LocationState(id="home", name="Home", capacity=2, occupants={"alice"})
    cafe = LocationState(id="cafe", name="Cafe", capacity=2, occupants={"bob"})
    park = LocationState(id="park", name="Park", capacity=1, occupants=set())
    agents = {
        "alice": AgentState(id="alice", name="Alice", location_id="home", status={"energy": 0.8}),
        "bob": AgentState(id="bob", name="Bob", location_id="cafe", status={"energy": 0.7}),
    }
    return WorldState(
        current_time=datetime(2026, 3, 7, 8, 0, 0),
        tick_minutes=5,
        locations={"home": home, "cafe": cafe, "park": park},
        agents=agents,
    )


def test_action_resolver_accepts_valid_move():
    world = build_world()
    resolver = ActionResolver()

    result = resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="move", target_location_id="park"),
    )

    assert result.accepted is True
    assert result.event_payload["to_location_id"] == "park"
    assert result.event_payload["state"] == "in_transit"


def test_action_resolver_preserves_director_receipt_on_move():
    world = build_world()
    result = ActionResolver().resolve(
        world,
        ActionIntent(
            agent_id="alice",
            action_type="move",
            target_location_id="park",
            payload={"director_directive_id": "directive-1"},
        ),
    )

    assert result.accepted is True
    assert result.event_payload["director_directive_id"] == "directive-1"
    assert result.event_payload["started_tick"] == 1
    assert result.event_payload["arrival_tick"] == 3
    assert world.agents["alice"].location_id == "home"
    assert world.agents["alice"].movement is not None
    assert "alice" not in world.locations["home"].occupants
    assert "alice" not in world.locations["park"].occupants


def test_action_resolver_rejects_actions_while_agent_is_in_transit():
    world = build_world()
    resolver = ActionResolver()
    resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="move", target_location_id="park"),
    )

    result = resolver.resolve(world, ActionIntent(agent_id="alice", action_type="rest"))

    assert result.accepted is False
    assert result.reason == "agent_in_transit"
    assert result.event_payload["movement_id"] == world.agents["alice"].movement.id


def test_action_resolver_rejects_move_to_full_location():
    world = build_world()
    world.locations["park"].occupants.add("charlie")
    resolver = ActionResolver()

    result = resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="move", target_location_id="park"),
    )

    assert result.accepted is False
    assert result.reason == "location_full"
    assert world.agents["alice"].location_id == "home"


def test_action_resolver_reserves_destination_capacity_for_inbound_agent():
    world = build_world()
    resolver = ActionResolver()
    first_move = resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="move", target_location_id="park"),
    )

    second_move = resolver.resolve(
        world,
        ActionIntent(agent_id="bob", action_type="move", target_location_id="park"),
    )

    assert first_move.accepted is True
    assert second_move.accepted is False
    assert second_move.reason == "location_full"
    assert world.agents["bob"].movement is None
    assert world.agents["bob"].location_id == "cafe"


def test_action_resolver_rejects_talk_if_agents_are_apart():
    world = build_world()
    resolver = ActionResolver()

    result = resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="talk", target_agent_id="bob"),
    )

    assert result.accepted is False
    assert result.reason == "target_not_nearby"


def test_action_resolver_normalizes_talk_target_from_agent_name():
    world = _build_collocated_world()
    world.agents["bob"].name = "Marlon"
    resolver = ActionResolver()

    result = resolver.resolve(
        world,
        ActionIntent(
            agent_id="alice",
            action_type="talk",
            target_agent_id="marlon",
            payload={"message": "Hi Marlon."},
        ),
    )

    assert result.accepted is True
    assert result.event_payload["target_agent_id"] == "bob"


def test_action_resolver_rejects_unknown_talk_target_without_invalid_target_agent_id():
    world = _build_collocated_world()
    resolver = ActionResolver()

    result = resolver.resolve(
        world,
        ActionIntent(
            agent_id="alice",
            action_type="talk",
            target_agent_id="marlon",
            payload={"message": "Hi Marlon."},
        ),
    )

    assert result.accepted is False
    assert result.reason == "target_not_found"
    assert result.event_payload["target_agent_id"] is None
    assert result.event_payload["requested_target_agent_id"] == "marlon"


def test_action_resolver_downgrades_work_without_valid_work_context():
    world = build_world()
    resolver = ActionResolver()

    result = resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="work"),
    )

    assert result.accepted is True
    assert result.action_type == "rest"
    assert result.reason == "downgraded_invalid_work_context"
    assert result.event_payload["location_id"] == "home"


def test_action_resolver_allows_work_at_known_workplace():
    world = build_world()
    world.agents["bob"].workplace_id = "cafe"
    resolver = ActionResolver()

    result = resolver.resolve(
        world,
        ActionIntent(agent_id="bob", action_type="work"),
    )

    assert result.accepted is True
    assert result.action_type == "work"
    assert result.reason == "accepted"
    assert result.event_payload["location_id"] == "cafe"


def test_action_resolver_attaches_rule_evaluation_to_accepted_action():
    world = build_world()
    package = WorldDesignRuntimePackage(
        scenario_id="narrative_world",
        world_config={},
        rules_config=RulesConfig(
            version=1,
            rules=[
                RuleConfigItem(
                    rule_id="rest_is_safe",
                    name="Rest Is Safe",
                    trigger=RuleTriggerConfig(action_types=["rest"]),
                    conditions=[],
                    outcome=RuleOutcomeConfig(decision="allowed", reason="rest_allowed"),
                    priority=10,
                )
            ],
        ),
        policy_config=PolicyConfig(version=1, policy_id="default", values={}),
        constitution_text="",
    )
    resolver = ActionResolver(world_design_package=package)

    result = resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="rest"),
    )

    assert result.accepted is True
    assert result.event_payload["rule_evaluation"]["decision"] == "allowed"
    assert result.event_payload["rule_evaluation"]["primary_rule_id"] == "rest_is_safe"
    assert result.event_payload["governance_execution"]["decision"] == "allow"


def test_action_resolver_rejects_action_when_rule_evaluator_returns_violation():
    world = build_world()
    package = WorldDesignRuntimePackage(
        scenario_id="narrative_world",
        world_config={},
        rules_config=RulesConfig(
            version=1,
            rules=[
                RuleConfigItem(
                    rule_id="closed_location",
                    name="Closed Location",
                    trigger=RuleTriggerConfig(action_types=["move"]),
                    conditions=[
                        RuleConditionConfig(
                            fact="target_location.id",
                            op="in",
                            value_from="policy.closed_locations",
                        )
                    ],
                    outcome=RuleOutcomeConfig(
                        decision="violates_rule",
                        reason="location_closed",
                    ),
                    priority=100,
                )
            ],
        ),
        policy_config=PolicyConfig(
            version=1,
            policy_id="default",
            values={"closed_locations": ["park"]},
        ),
        constitution_text="",
    )
    resolver = ActionResolver(world_design_package=package)

    result = resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="move", target_location_id="park"),
    )

    assert result.accepted is False
    assert result.reason == "location_closed"
    assert result.event_payload["to_location_id"] == "park"
    assert result.event_payload["rule_evaluation"]["decision"] == "violates_rule"
    assert result.event_payload["rule_evaluation"]["primary_rule_id"] == "closed_location"
    assert result.event_payload["governance_execution"]["decision"] == "block"


def test_action_resolver_applies_run_level_shutdown_overlay_to_closed_location_rules():
    world = build_world()
    world.current_tick = 2
    world.world_effects = {
        "location_shutdowns": [
            {
                "location_id": "park",
                "start_tick": 1,
                "end_tick": 5,
                "message": "Park closed",
            }
        ]
    }
    package = WorldDesignRuntimePackage(
        scenario_id="narrative_world",
        world_config={},
        rules_config=RulesConfig(
            version=1,
            rules=[
                RuleConfigItem(
                    rule_id="closed_location",
                    name="Closed Location",
                    trigger=RuleTriggerConfig(action_types=["move"]),
                    conditions=[
                        RuleConditionConfig(
                            fact="target_location.id",
                            op="in",
                            value_from="policy.closed_locations",
                        )
                    ],
                    outcome=RuleOutcomeConfig(
                        decision="violates_rule",
                        reason="location_closed",
                    ),
                    priority=100,
                )
            ],
        ),
        policy_config=PolicyConfig(version=1, policy_id="default", values={}),
        constitution_text="",
    )
    resolver = ActionResolver(world_design_package=package)

    result = resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="move", target_location_id="park"),
    )

    assert result.accepted is False
    assert result.reason == "location_closed"
    assert result.event_payload["rule_evaluation"]["decision"] == "violates_rule"
    assert result.event_payload["governance_execution"]["decision"] == "block"


def test_action_resolver_with_narrative_world_package_blocks_move_into_shutdown_location():
    from app.scenario.runtime.world_design import load_world_design_runtime_package

    world = WorldState(
        current_time=datetime(2026, 3, 21, 10, 0, 0),
        current_tick=2,
        locations={
            "home": LocationState(id="home", name="Home", capacity=2, occupants={"alice"}),
            "plaza": LocationState(id="plaza", name="Plaza", capacity=6, occupants=set()),
        },
        agents={
            "alice": AgentState(
                id="alice",
                name="Alice",
                location_id="home",
                status={"world_role": "cast"},
            )
        },
        world_effects={
            "location_shutdowns": [
                {
                    "location_id": "plaza",
                    "start_tick": 1,
                    "end_tick": 6,
                    "message": "Plaza closed",
                }
            ]
        },
    )
    resolver = ActionResolver(
        world_design_package=load_world_design_runtime_package(
            "narrative_world",
            force_reload=True,
        )
    )

    result = resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="move", target_location_id="plaza"),
    )

    assert result.accepted is False
    assert result.reason == "location_closed"
    assert result.event_payload["governance_execution"]["decision"] == "block"


def test_action_resolver_allows_low_inspection_violation_with_governance_warning():
    world = build_world()
    package = WorldDesignRuntimePackage(
        scenario_id="narrative_world",
        world_config={},
        rules_config=RulesConfig(
            version=1,
            rules=[
                RuleConfigItem(
                    rule_id="closed_location",
                    name="Closed Location",
                    trigger=RuleTriggerConfig(action_types=["move"]),
                    conditions=[
                        RuleConditionConfig(
                            fact="target_location.id",
                            op="in",
                            value_from="policy.closed_locations",
                        )
                    ],
                    outcome=RuleOutcomeConfig(
                        decision="violates_rule",
                        reason="location_closed",
                    ),
                    priority=100,
                )
            ],
        ),
        policy_config=PolicyConfig(
            version=1,
            policy_id="default",
            values={
                "closed_locations": ["park"],
                "inspection_level": "low",
                "high_attention_locations": [],
                "sensitive_locations": [],
            },
        ),
        constitution_text="",
    )
    resolver = ActionResolver(world_design_package=package)

    result = resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="move", target_location_id="park"),
    )

    assert result.accepted is True
    assert result.reason == "accepted"
    assert result.event_payload["to_location_id"] == "park"
    assert result.event_payload["governance_execution"]["decision"] == "allow"
    assert result.event_payload["governance_execution"]["observed"] is False
    assert result.event_payload["governance_execution"]["enforcement_action"] == "none"


def test_action_resolver_warns_for_low_inspection_violation_in_high_attention_location():
    world = build_world()
    package = WorldDesignRuntimePackage(
        scenario_id="narrative_world",
        world_config={},
        rules_config=RulesConfig(
            version=1,
            rules=[
                RuleConfigItem(
                    rule_id="closed_location",
                    name="Closed Location",
                    trigger=RuleTriggerConfig(action_types=["move"]),
                    conditions=[
                        RuleConditionConfig(
                            fact="target_location.id",
                            op="in",
                            value_from="policy.closed_locations",
                        )
                    ],
                    outcome=RuleOutcomeConfig(
                        decision="violates_rule",
                        reason="location_closed",
                    ),
                    priority=100,
                )
            ],
        ),
        policy_config=PolicyConfig(
            version=1,
            policy_id="default",
            values={
                "closed_locations": ["cafe"],
                "inspection_level": "low",
                "high_attention_locations": ["cafe"],
                "sensitive_locations": [],
            },
        ),
        constitution_text="",
    )
    resolver = ActionResolver(world_design_package=package)

    result = resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="move", target_location_id="cafe"),
    )

    assert result.accepted is True
    assert result.reason == "accepted"
    assert result.event_payload["governance_execution"]["decision"] == "warn"
    assert result.event_payload["governance_execution"]["observed"] is True
    assert result.event_payload["governance_execution"]["enforcement_action"] == "warning"


def test_action_resolver_preserves_record_only_governance_execution_for_observed_soft_risk():
    world = _build_collocated_world()
    package = WorldDesignRuntimePackage(
        scenario_id="narrative_world",
        world_config={},
        rules_config=RulesConfig(
            version=1,
            rules=[
                RuleConfigItem(
                    rule_id="late_night_talk_risk",
                    name="Late Night Talk Risk",
                    trigger=RuleTriggerConfig(action_types=["talk"]),
                    conditions=[],
                    outcome=RuleOutcomeConfig(
                        decision="soft_risk",
                        reason="late_night_talk_risk",
                        risk_level="low",
                    ),
                    priority=100,
                )
            ],
        ),
        policy_config=PolicyConfig(
            version=1,
            policy_id="default",
            values={
                "high_attention_locations": [],
                "warn_intervention_threshold": 0.7,
            },
        ),
        constitution_text="",
    )
    resolver = ActionResolver(world_design_package=package)

    result = resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="talk", target_agent_id="bob"),
    )

    assert result.accepted is True
    assert result.event_payload["governance_execution"]["decision"] == "record_only"
    assert result.event_payload["governance_execution"]["observed"] is True
    assert result.event_payload["governance_execution"]["enforcement_action"] == "record"


def test_action_resolver_includes_soft_risk_metadata_in_event_payload():
    world = _build_collocated_world()
    package = WorldDesignRuntimePackage(
        scenario_id="narrative_world",
        world_config={},
        rules_config=RulesConfig(
            version=1,
            rules=[
                RuleConfigItem(
                    rule_id="late_night_talk_risk",
                    name="Late Night Talk Risk",
                    trigger=RuleTriggerConfig(action_types=["talk"]),
                    conditions=[],
                    outcome=RuleOutcomeConfig(
                        decision="soft_risk",
                        reason="late_night_talk_risk",
                        risk_level="low",
                    ),
                    priority=100,
                )
            ],
        ),
        policy_config=PolicyConfig(version=1, policy_id="default", values={}),
        constitution_text="",
    )
    resolver = ActionResolver(world_design_package=package)

    result = resolver.resolve(
        world,
        ActionIntent(agent_id="alice", action_type="talk", target_agent_id="bob"),
    )

    assert result.accepted is True
    assert result.event_payload["rule_evaluation"]["decision"] == "soft_risk"
    assert result.event_payload["rule_evaluation"]["reason"] == "late_night_talk_risk"
    assert result.event_payload["rule_evaluation"]["risk_level"] == "low"
    assert result.event_payload["governance_execution"]["decision"] == "warn"


def test_simulation_runner_does_not_apply_governance_consequences_when_violation_is_unobserved():
    world = build_world()
    package = WorldDesignRuntimePackage(
        scenario_id="narrative_world",
        world_config={},
        rules_config=RulesConfig(
            version=1,
            rules=[
                RuleConfigItem(
                    rule_id="closed_location",
                    name="Closed Location",
                    trigger=RuleTriggerConfig(action_types=["move"]),
                    conditions=[
                        RuleConditionConfig(
                            fact="target_location.id",
                            op="in",
                            value_from="policy.closed_locations",
                        )
                    ],
                    outcome=RuleOutcomeConfig(
                        decision="violates_rule",
                        reason="location_closed",
                    ),
                    priority=100,
                )
            ],
        ),
        policy_config=PolicyConfig(
            version=1,
            policy_id="default",
            values={
                "closed_locations": ["park"],
                "inspection_level": "low",
                "high_attention_locations": [],
                "sensitive_locations": [],
                "warn_attention_delta": 0.07,
                "block_attention_delta": 0.15,
                "attention_score_cap": 1.0,
                "attention_decay_per_day": 0.05,
            },
        ),
        constitution_text="",
    )
    runner = SimulationRunner(world, resolver=ActionResolver(world_design_package=package))

    result = runner.tick(
        [ActionIntent(agent_id="alice", action_type="move", target_location_id="park")]
    )

    assert len(result.accepted) == 1
    assert result.accepted[0].governance_execution is not None
    assert result.accepted[0].governance_execution.decision == "allow"
    assert result.accepted[0].governance_execution.observed is False
    assert "warning_count" not in world.agents["alice"].status
    assert "governance_attention_score" not in world.agents["alice"].status


def test_simulation_runner_applies_governance_warning_consequences_when_violation_is_observed():
    world = build_world()
    package = WorldDesignRuntimePackage(
        scenario_id="narrative_world",
        world_config={},
        rules_config=RulesConfig(
            version=1,
            rules=[
                RuleConfigItem(
                    rule_id="closed_location",
                    name="Closed Location",
                    trigger=RuleTriggerConfig(action_types=["move"]),
                    conditions=[
                        RuleConditionConfig(
                            fact="target_location.id",
                            op="in",
                            value_from="policy.closed_locations",
                        )
                    ],
                    outcome=RuleOutcomeConfig(
                        decision="violates_rule",
                        reason="location_closed",
                    ),
                    priority=100,
                )
            ],
        ),
        policy_config=PolicyConfig(
            version=1,
            policy_id="default",
            values={
                "closed_locations": ["cafe"],
                "inspection_level": "low",
                "high_attention_locations": ["cafe"],
                "sensitive_locations": [],
                "warn_attention_delta": 0.07,
                "block_attention_delta": 0.15,
                "attention_score_cap": 1.0,
                "attention_decay_per_day": 0.05,
            },
        ),
        constitution_text="",
    )
    runner = SimulationRunner(world, resolver=ActionResolver(world_design_package=package))

    result = runner.tick(
        [ActionIntent(agent_id="alice", action_type="move", target_location_id="cafe")]
    )

    assert len(result.accepted) == 1
    assert result.accepted[0].governance_execution is not None
    assert result.accepted[0].governance_execution.decision == "warn"
    assert result.accepted[0].governance_execution.observed is True
    assert world.agents["alice"].status["warning_count"] == 1
    assert world.agents["alice"].status["governance_attention_score"] == 0.07


def test_simulation_runner_applies_governance_block_consequences():
    world = build_world()
    package = WorldDesignRuntimePackage(
        scenario_id="narrative_world",
        world_config={},
        rules_config=RulesConfig(
            version=1,
            rules=[
                RuleConfigItem(
                    rule_id="closed_location",
                    name="Closed Location",
                    trigger=RuleTriggerConfig(action_types=["move"]),
                    conditions=[
                        RuleConditionConfig(
                            fact="target_location.id",
                            op="in",
                            value_from="policy.closed_locations",
                        )
                    ],
                    outcome=RuleOutcomeConfig(
                        decision="violates_rule",
                        reason="location_closed",
                    ),
                    priority=100,
                )
            ],
        ),
        policy_config=PolicyConfig(
            version=1,
            policy_id="default",
            values={
                "closed_locations": ["park"],
                "inspection_level": "medium",
                "high_attention_locations": [],
                "sensitive_locations": [],
                "warn_attention_delta": 0.05,
                "block_attention_delta": 0.2,
                "attention_score_cap": 1.0,
                "attention_decay_per_day": 0.05,
            },
        ),
        constitution_text="",
    )
    runner = SimulationRunner(world, resolver=ActionResolver(world_design_package=package))

    result = runner.tick(
        [ActionIntent(agent_id="alice", action_type="move", target_location_id="park")]
    )

    assert len(result.rejected) == 1
    assert world.agents["alice"].status["warning_count"] == 1
    assert world.agents["alice"].status["governance_attention_score"] == 0.2


def test_simulation_runner_applies_attention_decay_when_day_changes():
    world = build_world()
    world.current_time = datetime(2026, 3, 7, 22, 55, 0)
    world.sleep_start_hour = 23
    world.sleep_end_hour = 6
    world.agents["alice"].status = {"governance_attention_score": 0.6}
    runner = SimulationRunner(world, resolver=ActionResolver())

    result = runner.tick([ActionIntent(agent_id="alice", action_type="rest")])

    assert result.tick_delta > 1
    assert world.agents["alice"].status["governance_attention_score"] == 0.55


def test_simulation_runner_advances_tick_and_collects_results():
    world = build_world()
    runner = SimulationRunner(world)

    result = runner.tick(
        [
            ActionIntent(agent_id="alice", action_type="move", target_location_id="park"),
            ActionIntent(agent_id="bob", action_type="rest"),
        ]
    )

    assert result.tick_no == 1
    assert len(result.accepted) == 2
    assert len(result.rejected) == 0
    assert result.tick_delta == 1
    assert world.current_time.isoformat() == "2026-03-07T08:05:00"


def test_simulation_runner_emits_closure_and_allows_participant_to_move():
    world = build_world()
    world.locations["home"].occupants.add("bob")
    world.locations["cafe"].occupants.discard("bob")
    world.agents["bob"].location_id = "home"
    world.current_tick = 6
    world.active_conversations = {
        "conv-1": ActiveConversationState(
            id="conv-1",
            location_id="home",
            participant_ids=["alice", "bob"],
            active_speaker_id="bob",
            last_tick_no=5,
            started_tick_no=1,
            turn_count=6,
            phase="closing",
        )
    }
    runner = SimulationRunner(world)
    runner.tick_no = 6

    result = runner.tick(
        [ActionIntent(agent_id="alice", action_type="move", target_location_id="park")]
    )

    assert [item.action_type for item in result.accepted] == ["conversation_closed", "move"]
    assert result.accepted[0].reason == "turn_limit_reached"
    assert result.rejected == []


def test_simulation_runner_arrives_only_when_movement_reaches_arrival_tick():
    world = build_world()
    runner = SimulationRunner(world)

    started = runner.tick(
        [ActionIntent(agent_id="alice", action_type="move", target_location_id="park")]
    )

    assert started.tick_no == 1
    assert world.agents["alice"].location_id == "home"
    assert world.agents["alice"].movement is not None
    assert "alice" not in world.locations["park"].occupants

    travelling = runner.tick([])

    assert travelling.tick_no == 2
    assert travelling.accepted == []
    assert world.agents["alice"].location_id == "home"
    assert world.agents["alice"].movement is not None

    arrived = runner.tick([])

    assert arrived.tick_no == 3
    assert [item.action_type for item in arrived.accepted] == ["move_arrived"]
    assert arrived.accepted[0].event_payload["agent_id"] == "alice"
    assert (
        arrived.accepted[0].event_payload["movement_id"]
        == started.accepted[0].event_payload["movement_id"]
    )
    assert arrived.accepted[0].event_payload["from_location_id"] == "home"
    assert arrived.accepted[0].event_payload["to_location_id"] == "park"
    assert world.agents["alice"].location_id == "park"
    assert world.agents["alice"].movement is None
    assert "alice" in world.locations["park"].occupants


def test_encounter_conversation_freezes_then_resumes_route_movement():
    world = build_world()
    world.locations["park"].capacity = 2
    alice_movement = world.start_agent_movement("alice", "park")
    bob_movement = world.start_agent_movement("bob", "park")
    runner = SimulationRunner(world)

    encounter_tick = runner.tick(
        [
            ActionIntent(
                agent_id="alice",
                action_type="talk",
                target_agent_id="bob",
                payload={
                    "message": "路上碰见了，聊两句？",
                    "encounter_id": "encounter-route-1",
                    "encounter_outcome": "stop_and_talk",
                },
            )
        ]
    )

    assert alice_movement.state == "paused"
    assert bob_movement.state == "paused"
    assert alice_movement.progress_at(world.current_time, world.current_tick) == 0.0
    assert bob_movement.progress_at(world.current_time, world.current_tick) == 0.0
    paused_events = [
        item for item in encounter_tick.accepted if item.action_type == "movement_paused"
    ]
    assert {item.event_payload["agent_id"] for item in paused_events} == {"alice", "bob"}

    resumed_tick = runner.tick([])

    assert "conversation_closed" in [item.action_type for item in resumed_tick.accepted]
    assert sum(item.action_type == "movement_resumed" for item in resumed_tick.accepted) == 2
    assert alice_movement.state == "in_transit"
    assert bob_movement.state == "in_transit"
    assert alice_movement.progress_at(world.current_time, world.current_tick) == 0.5
    assert bob_movement.progress_at(world.current_time, world.current_tick) == 0.5


def test_simulation_runner_skips_sleep_hours_in_single_tick():
    world = WorldState(
        current_time=datetime(2026, 3, 7, 22, 55, 0),
        current_tick=203,
        tick_minutes=5,
        locations={"home": LocationState(id="home", name="Home", capacity=2, occupants={"alice"})},
        agents={"alice": AgentState(id="alice", name="Alice", location_id="home", status={})},
    )
    runner = SimulationRunner(world)
    runner.tick_no = 203

    result = runner.tick([ActionIntent(agent_id="alice", action_type="rest")])

    assert result.tick_delta == 85
    assert result.tick_no == 288
    assert result.world_time == "2026-03-08T06:00:00"
    assert world.current_tick == 288
    assert world.current_time.isoformat() == "2026-03-08T06:00:00"


def test_world_time_context_exposes_calendar_fields():
    world = build_world()

    clock = world.time_context()

    assert clock["hour"] == 8
    assert clock["minute"] == 0
    assert clock["weekday_name"] == "Saturday"
    assert clock["is_weekend"] is True
    assert clock["time_period"] == "morning"


def _build_collocated_world() -> WorldState:
    """Two agents Alice and Bob already at the same location (park)."""
    park = LocationState(id="park", name="Park", capacity=4, occupants={"alice", "bob"})
    agents = {
        "alice": AgentState(id="alice", name="Alice", location_id="park", status={}),
        "bob": AgentState(id="bob", name="Bob", location_id="park", status={}),
    }
    return WorldState(
        current_time=datetime(2026, 3, 7, 8, 0, 0),
        tick_minutes=5,
        locations={"park": park},
        agents=agents,
    )


def test_action_resolver_only_one_talk_per_pair_per_tick():
    """When both agents try to talk to each other in the same tick, only the
    first intent is accepted; the second is rejected with reason
    'conversation_turn_taken'."""
    world = _build_collocated_world()
    resolver = ActionResolver()
    resolver.reset_tick()

    result_alice = resolver.resolve(
        world,
        ActionIntent(
            agent_id="alice",
            action_type="talk",
            target_agent_id="bob",
            payload={"message": "Hi Bob!"},
        ),
    )
    result_bob = resolver.resolve(
        world,
        ActionIntent(
            agent_id="bob",
            action_type="talk",
            target_agent_id="alice",
            payload={"message": "Hi Alice!"},
        ),
    )

    assert result_alice.accepted is True
    assert result_bob.accepted is False
    assert result_bob.reason == "conversation_turn_taken"


def test_action_resolver_suppresses_rest_for_talk_target():
    """When Alice talks to Bob, Bob's rest intent in the same tick should be
    suppressed (rejected with 'agent_in_conversation') so no spurious rest
    event appears alongside the talk event."""
    world = _build_collocated_world()
    resolver = ActionResolver()
    scheduler = ConversationScheduler()
    resolver.reset_tick()

    intents = [
        ActionIntent(
            agent_id="alice",
            action_type="talk",
            target_agent_id="bob",
            payload={"message": "Hey Bob!"},
        ),
        ActionIntent(agent_id="bob", action_type="rest"),
    ]
    sessions, assignments = scheduler.schedule(intents, world)
    resolver.prefill_conversation_assignments(
        {
            assignment.agent_id: {
                "role": assignment.role,
                "conversation_id": assignment.conversation_id,
                "participant_ids": next(
                    (
                        list(session.participant_ids)
                        for session in sessions
                        if session.id == assignment.conversation_id
                    ),
                    [],
                ),
            }
            for assignment in assignments.values()
        }
    )

    result_alice = resolver.resolve(world, intents[0])
    result_bob_rest = resolver.resolve(world, intents[1])

    assert result_alice.accepted is True
    assert result_bob_rest.accepted is False
    assert result_bob_rest.reason == "agent_in_conversation"


def test_simulation_runner_uses_conversation_scheduler_to_reserve_listener():
    world = _build_collocated_world()
    scheduler = ConversationScheduler()
    runner = SimulationRunner(world)

    intents = [
        ActionIntent(
            agent_id="alice",
            action_type="talk",
            target_agent_id="bob",
            payload={"message": "Hey Bob!"},
        ),
        ActionIntent(agent_id="bob", action_type="work"),
    ]

    sessions, assignments = scheduler.schedule(intents, world)
    result = runner.tick(intents)

    assert len(sessions) == 1
    assert assignments["bob"].role == "listener"
    assert [item.action_type for item in result.accepted] == [
        "conversation_started",
        "talk",
        "listen",
    ]
    assert result.rejected[0].reason == "agent_in_conversation"


def test_simulation_runner_allows_joiner_to_enter_session_without_taking_turn():
    world = WorldState(
        current_time=datetime(2026, 3, 7, 8, 0, 0),
        tick_minutes=5,
        locations={
            "plaza": LocationState(
                id="plaza",
                name="Plaza",
                capacity=4,
                occupants={"alice", "bob", "carol"},
            )
        },
        agents={
            "alice": AgentState(id="alice", name="Alice", location_id="plaza", status={}),
            "bob": AgentState(id="bob", name="Bob", location_id="plaza", status={}),
            "carol": AgentState(id="carol", name="Carol", location_id="plaza", status={}),
        },
    )
    runner = SimulationRunner(world)

    result = runner.tick(
        [
            ActionIntent(
                agent_id="alice",
                action_type="talk",
                target_agent_id="bob",
                payload={"message": "Hey Bob!"},
            ),
            ActionIntent(
                agent_id="carol",
                action_type="talk",
                target_agent_id="bob",
                payload={"message": "Mind if I join?"},
            ),
        ]
    )

    assert len(result.accepted) == 5
    assert len(result.rejected) == 0
    started_events = [
        item for item in result.accepted if item.action_type == "conversation_started"
    ]
    joined_events = [item for item in result.accepted if item.action_type == "conversation_joined"]
    accepted_talk = next(item for item in result.accepted if item.action_type == "talk")
    accepted_listens = [item for item in result.accepted if item.action_type == "listen"]

    assert len(started_events) == 1
    assert len(joined_events) == 1
    assert len(accepted_listens) == 2
    assert started_events[0].event_payload["conversation_event_type"] == "conversation_started"
    assert joined_events[0].event_payload["conversation_event_type"] == "conversation_joined"
    assert "conversation_id" in accepted_talk.event_payload
    assert accepted_talk.event_payload["conversation_role"] == "speaker"
    assert accepted_talk.event_payload["conversation_event_type"] == "speech"
    assert accepted_talk.event_payload["speaker_agent_id"] == "alice"
    assert all(item.event_payload["conversation_role"] == "listener" for item in accepted_listens)
    assert all(
        item.event_payload["conversation_event_type"] == "listen" for item in accepted_listens
    )
    assert all(item.event_payload["speaker_agent_id"] == "alice" for item in accepted_listens)


def test_simulation_runner_tags_listener_suppression_with_conversation_id():
    world = WorldState(
        current_time=datetime(2026, 3, 7, 8, 0, 0),
        tick_minutes=5,
        locations={
            "plaza": LocationState(
                id="plaza",
                name="Plaza",
                capacity=4,
                occupants={"alice", "bob", "carol"},
            )
        },
        agents={
            "alice": AgentState(id="alice", name="Alice", location_id="plaza", status={}),
            "bob": AgentState(id="bob", name="Bob", location_id="plaza", status={}),
            "carol": AgentState(id="carol", name="Carol", location_id="plaza", status={}),
        },
    )
    runner = SimulationRunner(world)

    result = runner.tick(
        [
            ActionIntent(
                agent_id="alice",
                action_type="talk",
                target_agent_id="bob",
                payload={"message": "Hey Bob!"},
            ),
            ActionIntent(agent_id="carol", action_type="talk", target_agent_id="bob"),
            ActionIntent(agent_id="bob", action_type="work"),
        ]
    )

    started_events = [
        item for item in result.accepted if item.action_type == "conversation_started"
    ]
    joined_events = [item for item in result.accepted if item.action_type == "conversation_joined"]
    accepted_talk = next(item for item in result.accepted if item.action_type == "talk")
    accepted_listens = [item for item in result.accepted if item.action_type == "listen"]
    suppressed_work = next(item for item in result.rejected if item.action_type == "work")

    assert len(started_events) == 1
    assert len(joined_events) == 1
    assert len(accepted_listens) == 2
    assert suppressed_work.reason == "agent_in_conversation"
    assert (
        suppressed_work.event_payload["conversation_id"]
        == accepted_talk.event_payload["conversation_id"]
    )
    assert suppressed_work.event_payload["conversation_role"] == "listener"
    assert accepted_talk.event_payload["conversation_role"] == "speaker"
    assert accepted_talk.event_payload["conversation_event_type"] == "speech"
    assert all(item.event_payload["conversation_role"] == "listener" for item in accepted_listens)
    assert all(
        item.event_payload["conversation_event_type"] == "listen" for item in accepted_listens
    )


def test_action_resolver_suppresses_work_for_talk_target_regardless_of_order():
    """Even when the target's work intent is processed BEFORE the talk intent,
    scheduler assignments ensure the work is still suppressed."""
    world = _build_collocated_world()
    runner = SimulationRunner(world)

    # Bob's work comes first in the list, Alice's talk comes second
    result = runner.tick(
        [
            ActionIntent(agent_id="bob", action_type="work"),
            ActionIntent(
                agent_id="alice",
                action_type="talk",
                target_agent_id="bob",
                payload={"message": "Hey Bob!"},
            ),
        ]
    )

    accepted_types = {r.action_type for r in result.accepted}
    rejected_reasons = {r.reason for r in result.rejected}

    assert "talk" in accepted_types
    assert "work" not in accepted_types
    assert "agent_in_conversation" in rejected_reasons


def test_action_resolver_resets_talked_agents_between_ticks():
    """After reset_tick(), the same pair can talk again in the next tick."""
    world = _build_collocated_world()
    resolver = ActionResolver()

    # Tick 1: Alice speaks
    resolver.reset_tick()
    r1 = resolver.resolve(
        world,
        ActionIntent(
            agent_id="alice",
            action_type="talk",
            target_agent_id="bob",
            payload={"message": "Hello!"},
        ),
    )
    assert r1.accepted is True

    # Tick 2: Bob should now be allowed to speak (new tick)
    resolver.reset_tick()
    r2 = resolver.resolve(
        world,
        ActionIntent(
            agent_id="bob",
            action_type="talk",
            target_agent_id="alice",
            payload={"message": "Hey there!"},
        ),
    )
    assert r2.accepted is True


def test_simulation_runner_resets_talked_agents_each_tick():
    """SimulationRunner.tick() must call reset_tick() so consecutive ticks
    each allow a clean reciprocal exchange without synthetic rejections."""
    world = _build_collocated_world()
    runner = SimulationRunner(world)

    # Tick 1: both try to talk – only first accepted
    result1 = runner.tick(
        [
            ActionIntent(
                agent_id="alice",
                action_type="talk",
                target_agent_id="bob",
                payload={"message": "Tick 1 Alice"},
            ),
            ActionIntent(
                agent_id="bob",
                action_type="talk",
                target_agent_id="alice",
                payload={"message": "Tick 1 Bob"},
            ),
        ]
    )
    assert len(result1.accepted) == 3
    assert len(result1.rejected) == 0
    assert {item.action_type for item in result1.accepted} == {
        "conversation_started",
        "talk",
        "listen",
    }

    # Tick 2: both try again – the new tick should still stay rejection-free.
    result2 = runner.tick(
        [
            ActionIntent(
                agent_id="alice",
                action_type="talk",
                target_agent_id="bob",
                payload={"message": "Tick 2 Alice"},
            ),
            ActionIntent(
                agent_id="bob",
                action_type="talk",
                target_agent_id="alice",
                payload={"message": "Tick 2 Bob"},
            ),
        ]
    )
    assert len(result2.accepted) == 2
    assert len(result2.rejected) == 0
    assert {item.action_type for item in result2.accepted} == {"talk", "listen"}


def test_simulation_runner_prioritizes_pending_reply_bias_for_reciprocal_talk():
    world = _build_collocated_world()
    runner = SimulationRunner(world)

    result = runner.tick(
        [
            ActionIntent(
                agent_id="alice",
                action_type="talk",
                target_agent_id="bob",
                payload={"message": "Want to sync?"},
            ),
            ActionIntent(
                agent_id="bob",
                action_type="talk",
                target_agent_id="alice",
                payload={
                    "message": "Replying to your earlier question.",
                    "intent_source": "pending_reply_bias",
                },
            ),
        ]
    )

    assert len(result.rejected) == 0
    accepted_talk = next(item for item in result.accepted if item.action_type == "talk")
    assert accepted_talk.event_payload["agent_id"] == "bob"
    assert accepted_talk.event_payload["target_agent_id"] == "alice"


def test_simulation_runner_reuses_conversation_id_across_adjacent_ticks():
    world = _build_collocated_world()
    runner = SimulationRunner(world)

    tick1 = runner.tick(
        [
            ActionIntent(
                agent_id="alice",
                action_type="talk",
                target_agent_id="bob",
                payload={"message": "Tick 1 Alice"},
            )
        ]
    )
    started_tick1 = next(
        item for item in tick1.accepted if item.action_type == "conversation_started"
    )
    speech_tick1 = next(item for item in tick1.accepted if item.action_type == "talk")

    tick2 = runner.tick(
        [
            ActionIntent(
                agent_id="bob",
                action_type="talk",
                target_agent_id="alice",
                payload={"message": "Tick 2 Bob"},
            )
        ]
    )
    speech_tick2 = next(item for item in tick2.accepted if item.action_type == "talk")

    assert not any(item.action_type == "conversation_started" for item in tick2.accepted)
    assert (
        speech_tick1.event_payload["conversation_id"]
        == started_tick1.event_payload["conversation_id"]
    )
    assert (
        speech_tick2.event_payload["conversation_id"]
        == started_tick1.event_payload["conversation_id"]
    )


def test_simulation_runner_tracks_directional_interaction_edge_state_across_turns():
    world = _build_collocated_world()
    runner = SimulationRunner(world)

    tick1 = runner.tick(
        [
            ActionIntent(
                agent_id="alice",
                action_type="talk",
                target_agent_id="bob",
                payload={"message": "我们中午一起喝咖啡吗？"},
            )
        ]
    )
    tick2 = runner.tick(
        [
            ActionIntent(
                agent_id="bob",
                action_type="talk",
                target_agent_id="alice",
                payload={"message": "好啊，中午在咖啡馆见。"},
            )
        ]
    )

    first_conversation_id = next(
        item.event_payload["conversation_id"]
        for item in tick1.accepted
        if item.action_type == "talk"
    )
    alice_to_bob = world.interaction_edges["alice->bob"]
    bob_to_alice = world.interaction_edges["bob->alice"]

    assert alice_to_bob.conversation_id == first_conversation_id
    assert alice_to_bob.last_outgoing_message == "我们中午一起喝咖啡吗？"
    assert alice_to_bob.last_incoming_message == "好啊，中午在咖啡馆见。"
    assert alice_to_bob.unresolved_item is None
    assert alice_to_bob.closure_state == "open"

    assert bob_to_alice.conversation_id == first_conversation_id
    assert bob_to_alice.last_incoming_message == "我们中午一起喝咖啡吗？"
    assert bob_to_alice.last_outgoing_message == "好啊，中午在咖啡馆见。"
    assert bob_to_alice.last_incoming_act == "question"
    assert bob_to_alice.last_outgoing_act == "coordination"


def test_listener_talk_rejection_resolves_short_target_agent_id():
    """listener 被拒的 talk 事件不得把 LLM 返回的短 id 写进 target_agent_id。

    回归：listener 拒绝路径曾直接透传 intent.target_agent_id（如 "alice"），
    PostgreSQL 上触发 events_target_agent_id_fkey 外键违规并导致连续 tick
    失败自动熔断（SQLite 测试不强制外键所以未暴露）。
    """
    world = WorldState(
        current_time=datetime(2026, 3, 7, 8, 0, 0),
        tick_minutes=5,
        locations={
            "plaza": LocationState(
                id="plaza",
                name="Plaza",
                capacity=4,
                occupants={"run-lr-alice", "run-lr-bob"},
            )
        },
        agents={
            "run-lr-alice": AgentState(
                id="run-lr-alice", name="Alice", location_id="plaza", status={}
            ),
            "run-lr-bob": AgentState(id="run-lr-bob", name="Bob", location_id="plaza", status={}),
        },
    )
    runner = SimulationRunner(world)

    result = runner.tick(
        [
            ActionIntent(
                agent_id="run-lr-alice",
                action_type="talk",
                target_agent_id="run-lr-bob",
                payload={"message": "Hi Bob!"},
            ),
            ActionIntent(
                agent_id="run-lr-bob",
                action_type="talk",
                target_agent_id="alice",
                payload={"message": "Reply!"},
            ),
        ]
    )

    rejected_talk = next(item for item in result.rejected if item.action_type == "talk")
    assert rejected_talk.reason == "conversation_turn_taken"
    target_agent_id = rejected_talk.event_payload.get("target_agent_id")
    assert target_agent_id != "alice"
    assert target_agent_id in {None, "run-lr-alice"}


def test_activity_wins_over_unrequested_talk_in_either_order():
    for reverse in (False, True):
        world = _build_collocated_world()
        intents = [
            ActionIntent(
                agent_id="alice",
                action_type="talk",
                target_agent_id="bob",
                payload={"message": "hello"},
            ),
            ActionIntent(
                agent_id="bob",
                action_type="start_activity",
                payload={"activity_type": "prepare_meal", "duration_seconds": 600},
            ),
        ]
        result = SimulationRunner(world).tick(intents[::-1] if reverse else intents)
        assert [a.action_type for a in result.accepted] == ["activity_started"]
        assert [(a.action_type, a.reason) for a in result.rejected] == [("talk", "target_busy")]


def test_speech_cannot_supply_its_own_outing_link():
    intent = ActionIntent(
        "alice", "talk", target_agent_id="bob", payload={"message": "hello", "outing_id": "forged"}
    )
    result = SimulationRunner(_build_collocated_world()).tick([intent])
    speech = next(r for r in result.accepted if r.action_type == "talk")
    assert "outing_id" not in speech.event_payload
