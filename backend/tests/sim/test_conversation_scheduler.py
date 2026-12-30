from datetime import datetime

from app.sim.action_resolver import ActionIntent
from app.sim.conversation_scheduler import ConversationScheduler
from app.sim.world import ActiveConversationState, AgentState, LocationState, WorldState


def _build_collocated_world() -> WorldState:
    plaza = LocationState(id="plaza", name="Plaza", capacity=6, occupants={"alice", "bob", "carol"})
    agents = {
        "alice": AgentState(id="alice", name="Alice", location_id="plaza", status={}),
        "bob": AgentState(id="bob", name="Bob", location_id="plaza", status={}),
        "carol": AgentState(id="carol", name="Carol", location_id="plaza", status={}),
    }
    return WorldState(
        current_time=datetime(2026, 3, 7, 8, 0, 0),
        tick_minutes=5,
        locations={"plaza": plaza},
        agents=agents,
    )


def test_conversation_scheduler_creates_session_for_valid_talk_intent():
    world = _build_collocated_world()
    scheduler = ConversationScheduler()

    sessions, assignments = scheduler.schedule(
        [
            ActionIntent(agent_id="alice", action_type="talk", target_agent_id="bob"),
            ActionIntent(agent_id="carol", action_type="rest"),
        ],
        world,
    )

    assert len(sessions) == 1
    assert sessions[0].participant_ids == ["alice", "bob"]
    assert sessions[0].active_speaker_id == "alice"
    assert assignments["alice"].role == "speaker"
    assert assignments["bob"].role == "listener"
    assert assignments["bob"].conversation_id == sessions[0].id


def test_appointment_reserves_only_the_addressed_pair_even_if_a_bystander_speaks_first():
    from app.sim.runner import SimulationRunner
    from app.sim.social import REUNION

    for peer in ("alice", "bob"):
        runner = SimulationRunner(_build_collocated_world())
        result = runner.tick(
            [
                ActionIntent("carol", "talk", target_agent_id=peer, payload={"message": "嗨"}),
                ActionIntent(
                    "alice",
                    "talk",
                    target_agent_id="bob",
                    payload={"message": REUNION, "intent_source": "outing"},
                ),
                ActionIntent(
                    "bob",
                    "talk",
                    target_agent_id="alice",
                    payload={"message": REUNION, "intent_source": "outing"},
                ),
            ]
        )
        spoken = [r.event_payload for r in result.accepted if r.action_type == "talk"]
        assert len(spoken) == 1 and spoken[0]["message"] == REUNION
        assert set(spoken[0]["participant_ids"]) == {"alice", "bob"}
        assert runner.resolutions["carol"].reason == "target_busy"
        assert not any(r.action_type == "conversation_joined" for r in result.accepted)


def test_addressed_turn_cannot_bypass_a_previous_pair_as_they_close():
    from app.sim.runner import SimulationRunner

    runner = SimulationRunner(_build_collocated_world())
    runner.tick(
        [ActionIntent("alice", "talk", target_agent_id="bob", payload={"message": "再见。"})]
    )
    result = runner.tick(
        [
            ActionIntent("alice", "rest"),
            ActionIntent("bob", "rest"),
            ActionIntent(
                "carol",
                "talk",
                target_agent_id="alice",
                payload={"message": "昨天说到工作。", "intent_source": "shared_topic"},
            ),
        ]
    )
    assert not any(r.action_type == "talk" for r in result.accepted)
    assert runner.resolutions["carol"].reason == "target_busy"


def test_conversation_scheduler_converts_second_talk_into_join_for_busy_target():
    world = _build_collocated_world()
    scheduler = ConversationScheduler()

    sessions, assignments = scheduler.schedule(
        [
            ActionIntent(agent_id="alice", action_type="talk", target_agent_id="bob"),
            ActionIntent(agent_id="carol", action_type="talk", target_agent_id="bob"),
        ],
        world,
    )

    assert len(sessions) == 1
    assert assignments["alice"].role == "speaker"
    assert assignments["bob"].role == "listener"
    assert assignments["carol"].role == "listener"
    assert assignments["carol"].reason == "conversation_joiner"


def test_conversation_scheduler_adds_joiner_to_existing_session():
    world = _build_collocated_world()
    scheduler = ConversationScheduler()

    sessions, assignments = scheduler.schedule(
        [
            ActionIntent(agent_id="alice", action_type="talk", target_agent_id="bob"),
            ActionIntent(agent_id="carol", action_type="talk", target_agent_id="bob"),
        ],
        world,
    )

    assert len(sessions) == 1
    assert sessions[0].participant_ids == ["alice", "bob", "carol"]
    assert sessions[0].active_speaker_id == "alice"
    assert assignments["alice"].role == "speaker"
    assert assignments["bob"].role == "listener"
    assert assignments["carol"].role == "listener"
    assert assignments["carol"].reason == "conversation_joiner"
    assert assignments["carol"].conversation_id == sessions[0].id


def test_conversation_scheduler_prioritizes_pending_reply_and_skips_reciprocal_rejection():
    world = _build_collocated_world()
    scheduler = ConversationScheduler()

    sessions, assignments = scheduler.schedule(
        [
            ActionIntent(agent_id="alice", action_type="talk", target_agent_id="bob"),
            ActionIntent(
                agent_id="bob",
                action_type="talk",
                target_agent_id="alice",
                payload={"intent_source": "pending_reply_bias"},
            ),
        ],
        world,
    )

    assert len(sessions) == 1
    assert sessions[0].active_speaker_id == "bob"
    assert assignments["bob"].role == "speaker"
    assert assignments["alice"].role == "listener"
    assert assignments["alice"].reason == "reciprocal_talk_listener"


def test_conversation_scheduler_refreshes_existing_session_location_on_continuation():
    world = _build_collocated_world()
    world.current_tick = 6
    world.active_conversations = {
        "conv-1": ActiveConversationState(
            id="conv-1",
            location_id="dorm",
            participant_ids=["alice", "bob"],
            active_speaker_id="alice",
            last_tick_no=5,
        )
    }

    scheduler = ConversationScheduler()
    sessions, assignments = scheduler.schedule(
        [
            ActionIntent(agent_id="alice", action_type="talk", target_agent_id="bob"),
        ],
        world,
    )

    assert len(sessions) == 1
    assert sessions[0].id == "conv-1"
    assert sessions[0].location_id == "plaza"
    assert assignments["alice"].conversation_id == "conv-1"


def test_conversation_scheduler_closes_session_when_no_one_continues_talking():
    world = _build_collocated_world()
    world.current_tick = 6
    world.active_conversations = {
        "conv-1": ActiveConversationState(
            id="conv-1",
            location_id="plaza",
            participant_ids=["alice", "bob"],
            active_speaker_id="alice",
            last_tick_no=5,
            started_tick_no=1,
            turn_count=4,
        )
    }

    sessions, assignments = ConversationScheduler().schedule(
        [ActionIntent(agent_id="alice", action_type="move", target_location_id="elsewhere")],
        world,
    )

    assert sessions == []
    assert assignments == {}


def test_conversation_scheduler_does_not_reopen_session_at_turn_limit():
    world = _build_collocated_world()
    world.current_tick = 6
    world.active_conversations = {
        "conv-1": ActiveConversationState(
            id="conv-1",
            location_id="plaza",
            participant_ids=["alice", "bob"],
            active_speaker_id="alice",
            last_tick_no=5,
            started_tick_no=1,
            turn_count=6,
            phase="closing",
        )
    }

    sessions, _assignments = ConversationScheduler().schedule([], world)

    assert sessions == []


def test_continued_talk_cannot_keep_listener_from_work():
    world = _build_collocated_world()
    world.active_conversations["c"] = ActiveConversationState(
        id="c",
        location_id="plaza",
        participant_ids=["alice", "bob"],
        active_speaker_id="alice",
        last_tick_no=0,
    )
    sessions, assignments = ConversationScheduler().schedule(
        [ActionIntent("alice", "talk", target_agent_id="bob"), ActionIntent("bob", "work")], world
    )
    assert not sessions and assignments["bob"].role == "acting"


def test_first_greeting_cannot_displace_a_staffed_closing_shift():
    from app.sim.runner import SimulationRunner

    for reverse in (False, True):
        world = _build_collocated_world()
        world.current_time = world.current_time.replace(hour=21)
        world.agents["bob"].workplace_id = "plaza"
        world.town_business = dict(
            location_id="plaza", closing_hour=22, closing_shift=dict(day="2026-03-07")
        )
        intents = [
            ActionIntent("alice", "talk", target_agent_id="bob", payload={"message": "忙吗？"}),
            ActionIntent("bob", "work"),
        ]
        runner = SimulationRunner(world)
        result = runner.tick(intents[::-1] if reverse else intents)
        assert runner.resolutions["alice"].reason == "target_busy"
        assert runner.resolutions["bob"].accepted
        assert runner.resolutions["bob"].action_type == "work"
        assert not any(r.action_type in ("talk", "listen") for r in result.accepted)
        # Once the worker is free a new greeting is allowed, with no fabricated first turn.
        result = runner.tick([intents[0], ActionIntent("bob", "rest")])
        assert [r.action_type for r in result.accepted].count("talk") == 1


def test_closing_protection_does_not_capture_daytime_or_other_jobs():
    world = _build_collocated_world()
    world.town_business = dict(
        location_id="plaza", closing_hour=22, closing_shift=dict(day="2026-03-07")
    )
    for hour, job in ((8, "plaza"), (21, "office")):
        world.current_time = world.current_time.replace(hour=hour)
        world.agents["bob"].workplace_id = job
        _, assignments = ConversationScheduler().schedule(
            [ActionIntent("alice", "talk", target_agent_id="bob"), ActionIntent("bob", "work")],
            world,
        )
        assert assignments["bob"].role == "listener"
