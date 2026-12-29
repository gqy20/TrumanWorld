from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.sim.action_resolver import ActionIntent
from app.sim.activity import ActivityInstance, create_activity
from app.scenario.embodiment_config import load_embodiment_catalog_for_scenario
from app.sim.runner import SimulationRunner
from app.sim.world import AgentState, LocationState, WorldState


def test_activity_round_trip_and_progress_are_world_time_based():
    started_at = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
    activity = create_activity(
        agent_id="mei",
        activity_type="drink_coffee",
        started_at_world_time=started_at,
        duration_seconds=600,
        target_entity_id="studio-cafe",
    )

    payload = activity.to_dict(world_time=started_at + timedelta(minutes=5))
    restored = ActivityInstance.from_dict(payload)

    assert payload["progress"] == 0.5
    assert restored is not None
    assert restored.expected_end_world_time == started_at + timedelta(minutes=10)


def test_fixed_duration_activity_survives_first_tick_and_completes_on_world_time():
    world = _world()
    runner = SimulationRunner(world)

    started = runner.tick(
        [
            ActionIntent(
                agent_id="mei",
                action_type="start_activity",
                payload={"activity_type": "drink_coffee", "duration_seconds": 480},
            )
        ]
    )

    assert [result.action_type for result in started.accepted] == ["activity_started"]
    assert world.agents["mei"].activity.status == "performing"
    assert world.agents["mei"].activity.progress_at(world.current_time) == 0.0

    still_performing = runner.tick([])
    assert still_performing.accepted == []
    assert world.agents["mei"].activity.progress_at(world.current_time) == 0.625

    completed = runner.tick([])

    assert [result.action_type for result in completed.accepted] == ["activity_completed"]
    assert completed.accepted[0].event_payload["occurred_at_world_time"] == (
        "2026-03-02T09:13:00+00:00"
    )
    assert world.agents["mei"].activity.status == "completed"


def test_active_interval_prevents_sleep_jump_from_consuming_whole_activity() -> None:
    world = _configured_world()
    world.current_time = datetime(2026, 3, 2, 6, 0, tzinfo=UTC)
    world.sleep_end_hour = 7
    runner = SimulationRunner(world)

    result = runner.tick(
        [
            ActionIntent(
                agent_id="mei",
                action_type="start_activity",
                target_location_id="run-cafe",
                payload={"activity_type": "drink_coffee"},
            )
        ]
    )

    assert result.tick_delta == 1
    assert world.current_time == datetime(2026, 3, 2, 6, 5, tzinfo=UTC)
    assert world.agents["mei"].activity is not None
    assert world.agents["mei"].activity.status == "performing"


def test_activity_navigation_and_performance_complete_in_timestamp_order():
    world = _world()
    runner = SimulationRunner(world)

    runner.tick(
        [
            ActionIntent(
                agent_id="mei",
                action_type="start_activity",
                target_location_id="cafe",
                payload={"activity_type": "drink_coffee", "duration_seconds": 60},
            )
        ]
    )
    assert world.agents["mei"].activity.status == "navigating"

    completed = runner.tick([])

    assert world.agents["mei"].location_id == "cafe"
    assert world.agents["mei"].activity.status == "completed"
    assert [result.action_type for result in completed.accepted] == [
        "move_arrived",
        "activity_step_completed",
        "activity_step_started",
        "activity_completed",
    ]
    assert [result.event_payload.get("activity_status") for result in completed.accepted[1:]] == [
        "navigating",
        "performing",
        "completed",
    ]
    assert [result.event_payload.get("step_index") for result in completed.accepted[1:]] == [
        0,
        1,
        1,
    ]
    timestamps = [result.event_payload["occurred_at_world_time"] for result in completed.accepted]
    assert timestamps == sorted(timestamps)


def test_activity_can_be_interrupted_without_advancing_world_time():
    world = _world()
    world.start_agent_activity("mei", "plaza_jog", duration_seconds=900)

    interrupted = world.interrupt_agent_activity("mei", "director_override")

    assert interrupted is not None
    assert interrupted.status == "interrupted"
    assert interrupted.interruption_reason == "director_override"
    assert world.current_time == datetime(2026, 3, 2, 9, 0, tzinfo=UTC)


def test_interrupt_activity_intent_emits_authoritative_transition():
    world = _world()
    world.start_agent_activity("mei", "plaza_jog", duration_seconds=900)

    result = SimulationRunner(world).resolver.resolve(
        world,
        ActionIntent(
            agent_id="mei",
            action_type="interrupt_activity",
            payload={"reason": "director_override"},
        ),
    )

    assert result.accepted is True
    assert result.action_type == "activity_interrupted"
    assert result.event_payload["interruption_reason"] == "director_override"


def test_configured_coffee_activity_claims_resources_and_queues_deterministically():
    world = _configured_world()
    runner = SimulationRunner(world)

    started = runner.tick(
        [
            ActionIntent(
                agent_id="mei",
                action_type="start_activity",
                target_location_id="run-cafe",
                payload={"activity_type": "drink_coffee"},
            ),
            ActionIntent(
                agent_id="noah",
                action_type="start_activity",
                target_location_id="run-cafe",
                payload={"activity_type": "drink_coffee"},
            ),
        ]
    )

    assert [result.action_type for result in started.accepted[:2]] == [
        "activity_started",
        "activity_started",
    ]
    assert world.agents["mei"].activity.current_step_id == "order"
    assert world.agents["mei"].activity.claimed_resource_ids == (
        "slot:cafe:coffee-counter:service",
    )
    assert world.agents["noah"].activity.status == "waiting_for_resource"
    assert world.agents["noah"].activity.queue_position == 1

    runner.tick([])

    assert world.agents["mei"].activity.current_step_id == "drink"
    assert world.agents["mei"].activity.claimed_resource_ids == ("slot:cafe:window-chair-1:sit",)
    assert world.agents["noah"].activity.current_step_id == "take_seat"
    assert world.agents["noah"].activity.status == "waiting_for_resource"
    assert world.agents["noah"].activity.queue_position == 1


def test_interrupting_configured_activity_releases_resource_for_first_waiter():
    world = _configured_world()
    world.start_agent_activity("mei", "drink_coffee", target_location_id="run-cafe")
    world.start_agent_activity("noah", "drink_coffee", target_location_id="run-cafe")

    interrupted = world.interrupt_agent_activity("mei", "director_override")

    assert interrupted is not None
    assert interrupted.claimed_resource_ids == ()
    assert world.agents["noah"].activity.status == "performing"
    assert world.agents["noah"].activity.claimed_resource_ids == (
        "slot:cafe:coffee-counter:service",
    )


def test_activity_pause_round_trip_preserves_remaining_step_time_and_releases_resource():
    world = _configured_world()
    activity = world.start_agent_activity("mei", "drink_coffee", target_location_id="run-cafe")
    step = activity.current_step
    assert step is not None
    world.current_time = datetime(2026, 3, 2, 9, 5, 30, tzinfo=UTC)

    paused = world.pause_agent_activity(
        "mei",
        reason="encounter_conversation",
        encounter_id="encounter-1",
        conversation_id="conversation-1",
    )

    assert paused is activity
    assert activity.status == "paused"
    assert step.elapsed_seconds == 30
    assert activity.claimed_resource_ids == ()
    assert step.claimed_resource_id is None
    restored = ActivityInstance.from_dict(activity.to_dict(world_time=world.current_time))
    assert restored is not None
    assert restored.status == "paused"
    assert restored.paused_for_encounter_id == "encounter-1"
    assert restored.paused_for_conversation_id == "conversation-1"
    assert restored.current_step is not None
    assert restored.current_step.elapsed_seconds == 30


def test_activity_resume_reacquires_resource_and_uses_remaining_step_time():
    world = _configured_world()
    activity = world.start_agent_activity("mei", "drink_coffee", target_location_id="run-cafe")
    step = activity.current_step
    assert step is not None
    original_duration = step.duration_seconds
    world.current_time = datetime(2026, 3, 2, 9, 5, 30, tzinfo=UTC)
    world.pause_agent_activity(
        "mei",
        reason="encounter_conversation",
        encounter_id="encounter-1",
        conversation_id="conversation-1",
    )
    world.current_time = datetime(2026, 3, 2, 9, 8, tzinfo=UTC)

    resumed = world.resume_agent_activity("mei")

    assert resumed is activity
    assert activity.status == "performing"
    assert activity.pause_reason is None
    assert step.claimed_resource_id == "slot:cafe:coffee-counter:service"
    assert step.expected_end_world_time == world.current_time + timedelta(
        seconds=original_duration - 30
    )


def test_fixed_duration_activity_resume_preserves_total_progress():
    world = _world()
    activity = world.start_agent_activity("mei", "plaza_jog", duration_seconds=600)
    world.current_time = activity.started_at_world_time + timedelta(minutes=2)
    world.pause_agent_activity(
        "mei",
        reason="encounter_conversation",
        encounter_id="encounter-1",
        conversation_id="conversation-1",
    )

    assert activity.elapsed_seconds == 120
    assert activity.progress_at(world.current_time + timedelta(minutes=5)) == 0.2

    world.current_time += timedelta(minutes=3)
    world.resume_agent_activity("mei")

    assert activity.progress_at(world.current_time) == 0.2
    assert activity.expected_end_world_time == world.current_time + timedelta(minutes=8)


def test_encounter_conversation_pauses_then_resumes_original_activity():
    world = _configured_world()
    activity = world.start_agent_activity("mei", "drink_coffee", target_location_id="run-cafe")
    world.current_time = datetime(2026, 3, 2, 9, 5, tzinfo=UTC)
    runner = SimulationRunner(world)

    encounter_tick = runner.tick(
        [
            ActionIntent(
                agent_id="mei",
                action_type="talk",
                target_agent_id="noah",
                payload={
                    "message": "刚好碰见你，要不要聊两句？",
                    "encounter_id": "encounter-1",
                    "encounter_outcome": "stop_and_talk",
                },
            )
        ]
    )

    assert activity.status == "paused"
    assert activity.paused_for_conversation_id is not None
    assert activity.claimed_resource_ids == ()
    assert any(item.action_type == "activity_paused" for item in encounter_tick.accepted)
    assert any(item.action_type == "resource_released" for item in encounter_tick.accepted)

    resumed_tick = runner.tick([])

    action_types = [item.action_type for item in resumed_tick.accepted]
    assert "conversation_closed" in action_types
    assert "activity_resumed" in action_types
    assert action_types.index("activity_resumed") < action_types.index("activity_step_started")
    assert activity.status == "performing"
    assert activity.paused_for_conversation_id is None


def _world() -> WorldState:
    return WorldState(
        current_time=datetime(2026, 3, 2, 9, 0, tzinfo=UTC),
        tick_minutes=5,
        locations={
            "quad": LocationState(id="quad", name="Quad", x=0, y=0, occupants={"mei"}),
            "cafe": LocationState(id="cafe", name="Cafe", x=4, y=2),
        },
        agents={"mei": AgentState(id="mei", name="Mei", location_id="quad")},
    )


def _configured_world() -> WorldState:
    catalog = load_embodiment_catalog_for_scenario("campus_world")
    assert catalog is not None
    return WorldState(
        current_time=datetime(2026, 3, 2, 9, 0, tzinfo=UTC),
        tick_minutes=5,
        world_seed=42,
        embodiment_catalog=catalog,
        locations={
            "run-cafe": LocationState(
                id="run-cafe",
                name="Studio Cafe",
                location_type="cafe",
                occupants={"mei", "noah"},
            )
        },
        agents={
            "mei": AgentState(id="mei", name="Mei", location_id="run-cafe"),
            "noah": AgentState(id="noah", name="Noah", location_id="run-cafe"),
        },
    )


def test_home_resources_and_waiting_lines_are_per_unit_even_after_reload():
    home = "run-apartment"
    catalog = load_embodiment_catalog_for_scenario("narrative_world")
    assert catalog
    actors = {
        name: AgentState(name, name, home, home_location_id=home, home_room=unit)
        for name, unit in (("a", "101"), ("b", "201"), ("c", "101"), ("d", "201"))
    }

    def load():
        return WorldState(
            current_time=datetime(2026, 3, 2, 9, 0, tzinfo=UTC),
            locations={
                home: LocationState(
                    id=home, name="Home", location_type="home", occupants=set(actors)
                )
            },
            agents=actors,
            embodiment_catalog=catalog,
        )

    world = load()
    jobs = [world.start_agent_activity(key, "prepare_meal") for key in actors]
    for _ in range(2):
        assert jobs[0].claimed_resource_ids == jobs[1].claimed_resource_ids
        assert jobs[0].claimed_resource_ids
        assert [job.queue_position for job in jobs[2:]] == [1, 1]
        world = load()
    world.interrupt_agent_activity("a", "test")
    assert jobs[2].claimed_resource_ids
    assert jobs[3].status == "waiting_for_resource"


def test_only_completed_activity_suppresses_same_resident_for_simulated_window():
    world = _world()
    runner = SimulationRunner(world)
    action = ActionIntent(
        agent_id="mei",
        action_type="start_activity",
        payload={"activity_type": "prepare_meal", "duration_seconds": 300},
    )
    runner.tick([action])
    assert not world.recent_completions("mei")
    runner.tick([])
    assert world.recent_completions("mei") == {"prepare_meal": world.current_tick}
    assert not world.recent_completions("other")
    assert runner.tick([action]).rejected[0].reason == "activity_recently_completed"
    world.current_tick += 23
    assert not world.recent_completions("mei")


def test_decision_only_offers_equipped_venues_and_own_unfinished_options():
    from app.sim.runtime_context_utils import build_agent_world_context
    from app.agent.prompt_loader import PromptLoader

    world = _configured_world()
    world.locations["empty"] = LocationState(id="empty", name="empty", location_type="cafe")
    world.agents["mei"].completed_ticks["drink_coffee"] = 0

    def context(owner):
        return build_agent_world_context(
            world=world,
            agent_id=owner,
            current_location_id="run-cafe",
            current_goal=None,
            home_location_id=None,
            nearby_agent_id=None,
        )

    mei = context("mei")
    assert mei["recent_activity_completions"] == {"drink_coffee": 0}
    assert all(a["activity_type"] != "drink_coffee" for a in mei["available_activities"])
    noah = context("noah")
    assert "recent_activity_completions" not in noah
    assert next(a for a in noah["available_activities"] if a["activity_type"] == "drink_coffee")[
        "target_location_ids"
    ] == ["run-cafe"]
    prompt = PromptLoader().render_decision_prompt("", {"world": mei}, ["start_activity", "talk"])
    assert "recent_activity_completions" in prompt and "无对应完成证据" in prompt
