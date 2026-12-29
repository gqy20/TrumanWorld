from datetime import UTC, datetime
from itertools import pairwise

from app.scenario.embodiment_config import (
    EncounterDefinition,
    PerceptionDefinition,
    SocialSpatialConfig,
)
from app.sim.movement import AgentMovementState
from app.sim.perception import build_encounter_candidates, nearby_observers, observe_world
from app.sim.runner import SimulationRunner
from app.sim.world import AgentState, LocationState, WorldState
from app.sim.world_map import WorldMapNode, WorldMapTopology


def _config(*, cooldown_minutes: int = 5) -> SocialSpatialConfig:
    return SocialSpatialConfig(
        perception=PerceptionDefinition(
            vision_range_meters=8,
            conversation_range_meters=1.8,
            hearing_range_meters=5,
        ),
        encounter=EncounterDefinition(
            candidate_distance_meters=2.5,
            candidate_timeout_seconds=15,
            cooldown_minutes=cooldown_minutes,
        ),
    )


def _world(*, tick: int = 0, second_zone: str = "zone-quad") -> WorldState:
    location_a = LocationState(id="run-quad", name="Quad", x=0, y=0)
    location_b = LocationState(id="run-quad-side", name="Quad Side", x=1, y=0)
    return WorldState(
        current_time=datetime(2026, 3, 2, 8, 0, tzinfo=UTC),
        current_tick=tick,
        tick_minutes=5,
        locations={location_a.id: location_a, location_b.id: location_b},
        agents={
            "alice": AgentState(id="alice", name="Alice", location_id=location_a.id),
            "bob": AgentState(id="bob", name="Bob", location_id=location_b.id),
        },
        topology=WorldMapTopology(
            nodes={
                "a": WorldMapNode(id="a", x=0, y=0),
                "b": WorldMapNode(id="b", x=1, y=0),
            },
            edges=(),
            location_entrances={location_a.id: "a", location_b.id: "b"},
        ),
        location_zone_ids={location_a.id: "zone-quad", location_b.id: second_zone},
        world_seed=7,
    )


def test_spatial_observations_use_authoritative_positions_and_zones() -> None:
    observations = observe_world(_world())

    assert [(item.agent_id, item.position, item.zone_id) for item in observations] == [
        ("alice", (0, 0.0, 0), "zone-quad"),
        ("bob", (1, 0.0, 0), "zone-quad"),
    ]


def test_spatial_observation_exposes_paused_route_state() -> None:
    world = _world()
    world.agents["alice"].movement = AgentMovementState(
        id="move-alice",
        from_location_id="run-quad",
        to_location_id="run-quad-side",
        started_tick=0,
        arrival_tick=2,
        state="paused",
        route_node_ids=("a", "b"),
        paused_progress=0.5,
    )

    observation = next(item for item in observe_world(world) if item.agent_id == "alice")

    assert observation.position == (0.5, 0.0, 0.0)
    assert observation.zone_id == "route"
    assert observation.state == "paused"


def test_encounter_candidates_are_deterministic_for_same_seed_and_tick() -> None:
    first = build_encounter_candidates(_world(), _config())
    second = build_encounter_candidates(_world(), _config())

    assert len(first) == 1
    assert first == second
    assert first[0].distance_meters == 1
    assert first[0].agent_id == "alice"
    assert first[0].target_agent_id == "bob"


def test_encounter_candidates_respect_zone_visibility() -> None:
    candidates = build_encounter_candidates(_world(second_zone="zone-library"), _config())

    assert candidates == []


def test_home_rooms_separate_observers_encounters_and_dialogue():
    from app.sim.action_resolver import ActionIntent, ActionResolver
    from app.sim.conversation_scheduler import ConversationScheduler
    from app.sim.runtime_context_utils import build_agent_world_context
    from app.sim.world_queries import find_recent_conversation_partner, list_other_occupants

    world = _world()
    alice, bob = world.agents["alice"], world.agents["bob"]
    home = alice.location_id
    bob.location_id = home
    world.locations[home].occupants = {alice.id, bob.id}
    alice.home_location_id = bob.home_location_id = home
    alice.home_room, bob.home_room = "101", "102"
    intent = ActionIntent("alice", "talk", target_agent_id="bob", payload={"encounter_id": "stale"})
    history = [
        dict(
            event_type=kind,
            tick_no=world.current_tick,
            actor_agent_id="alice",
            target_agent_id="bob",
            encounter_id="stale",
        )
        for kind in ("speech", "encounter_candidate_created")
    ]
    context = build_agent_world_context(
        world=world,
        agent_id="alice",
        current_location_id=home,
        home_location_id=home,
        nearby_agent_id="bob",
        current_goal="talk",
        recent_events=history,
    )
    assert context["nearby_agent_id"] is None and "encounter_opportunity" not in context
    assert [a["id"] for a in context["location_occupants"]] == ["alice"]
    assert find_recent_conversation_partner(world, "alice", home, history) is None
    assert not nearby_observers(world, "alice", 10)
    assert not build_encounter_candidates(world, _config())
    assert not ConversationScheduler().schedule([intent], world)[0]
    assert ActionResolver().resolve(world, intent).reason == "target_not_nearby"
    bob.home_room = "101"
    assert list_other_occupants(world, "alice", home) == ["bob"]
    assert nearby_observers(world, "alice", 10) == {"bob"}
    bob.home_room = "102"
    for person in (alice, bob):
        world.move_agent(person.id, "run-quad-side")
        assert person.room_id is None
    assert list_other_occupants(world, "alice", "run-quad-side") == ["bob"]
    assert build_encounter_candidates(world, _config())


def test_encounter_candidates_use_a_seeded_cooldown_phase() -> None:
    generated_ticks = [
        tick
        for tick in range(12)
        if build_encounter_candidates(_world(tick=tick), _config(cooldown_minutes=15))
    ]

    assert len(generated_ticks) == 4
    assert all(right - left == 3 for left, right in pairwise(generated_ticks))


def test_runner_emits_authoritative_encounter_candidate_after_spatial_advance() -> None:
    world = _world()
    world.social_spatial_config = _config()

    result = SimulationRunner(world).tick([])

    candidate = next(
        item for item in result.accepted if item.action_type == "encounter_candidate_created"
    )
    assert candidate.event_payload["agent_id"] == "alice"
    assert candidate.event_payload["target_agent_id"] == "bob"
    assert candidate.event_payload["position_meters"] == [0.5, 0.0, 0.0]


def test_observers_must_be_in_range_and_in_the_same_zone():
    world = _world()
    assert nearby_observers(world, "alice", 1.0) == {"bob"}
    assert nearby_observers(world, "alice", 0.99) == set()
    assert nearby_observers(_world(second_zone="library"), "alice", 8) == set()


def test_arrival_is_visible_at_destination_without_disclosing_route():
    world = _world()
    world.social_spatial_config = _config()
    world.agents["alice"].movement = AgentMovementState(
        id="move",
        from_location_id="run-quad",
        to_location_id="run-quad-side",
        started_tick=0,
        arrival_tick=1,
    )
    result = SimulationRunner(world).tick([])
    (arrival,) = [item for item in result.accepted if item.action_type == "move_arrived"]
    assert arrival.observer_memories == {"bob": "Saw Alice arrive."}
    assert "observer_memories" not in arrival.event_payload


def test_encounter_phase_uses_unordered_scenario_keys_but_keeps_instance_ids():
    world = _world()
    config = _config(cooldown_minutes=30)

    def schedule():
        ticks = []
        for tick in range(12):
            world.current_tick = tick
            for pair in build_encounter_candidates(world, config):
                assert (pair.agent_id, pair.target_agent_id) == ("alice", "bob")
                ticks.append(tick)
        return ticks

    baseline = schedule()
    world.agents["alice"].scenario_agent_id = "bob"
    world.agents["bob"].scenario_agent_id = "alice"
    assert baseline and schedule() == baseline
    # Different seeds may collide in the same six-tick cooldown bucket.
    phases = set()
    for seed in range(12):
        world.world_seed = seed
        phases.add(tuple(schedule()))
    assert len(phases) > 1
