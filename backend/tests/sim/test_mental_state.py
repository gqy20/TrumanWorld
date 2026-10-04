from __future__ import annotations

import pytest

from app.scenario.bundle_world.scenario import BundleWorldScenario
from app.scenario.factory import create_scenario
from app.store.models import Agent, SimulationRun
from app.store.repositories import AgentRepository
from tests.factories import make_agent, make_event, make_location, make_run

from .helpers import configure_project_root, write_hero_bundle

BASELINE_EMOTIONS = {"joy": 0.0, "sadness": 0.0, "fear": 0.0, "anger": 0.0, "arousal": 0.3}


def _seeded_agent(
    db_session, run, *, agent_id: str, name: str, status: dict | None = None
) -> Agent:
    agent = make_agent(
        agent_id,
        run_id=run.id,
        location_id=None,
        name=name,
        profile={"world_role": "cast", "agent_config_id": agent_id},
        status=status,
    )
    db_session.add(agent)
    return agent


@pytest.mark.asyncio
async def test_mental_state_applies_rejection_deltas_and_last_change(db_session):
    run = make_run("run-mental-rejected")
    home = make_location("loc-mental-rejected", run_id=run.id, name="Home", location_type="home")
    truman = make_agent(
        "truman-mental-rejected",
        run_id=run.id,
        location_id=home.id,
        name="Truman",
        profile={"world_role": "truman", "agent_config_id": "truman"},
        status={"suspicion_score": 0.1},
    )
    bob = _seeded_agent(db_session, run, agent_id="bob-mental-rejected", name="Bob", status={})
    db_session.add_all([run, home, truman])
    await db_session.commit()

    event = make_event(
        "evt-mental-rejected",
        run_id=run.id,
        event_type="move_rejected",
        tick_no=7,
        actor_agent_id=truman.id,
        payload={"agent_id": truman.id},
    )

    await BundleWorldScenario(db_session).update_state_from_events(run.id, [event])
    await db_session.refresh(truman)
    await db_session.refresh(bob)

    mental_state = truman.status["mental_state"]
    assert mental_state["emotions"] == {
        "joy": 0.0,
        "sadness": 0.4,
        "fear": 0.0,
        "anger": 0.35,
        "arousal": 0.5,
    }
    assert mental_state["last_change"] == {"tick": 7, "reason": "move_rejected"}
    assert bob.status["mental_state"]["emotions"] == BASELINE_EMOTIONS


@pytest.mark.asyncio
async def test_mental_state_governance_warning_dominates_fear(db_session):
    run = make_run("run-mental-governance")
    truman = make_agent(
        "truman-mental-governance",
        run_id=run.id,
        location_id=None,
        name="Truman",
        profile={"world_role": "truman", "agent_config_id": "truman"},
        status={},
    )
    db_session.add_all([run, truman])
    await db_session.commit()

    event = make_event(
        "evt-mental-governance",
        run_id=run.id,
        event_type="work",
        tick_no=3,
        actor_agent_id=truman.id,
        payload={
            "agent_id": truman.id,
            "governance_execution": {"decision": "warn", "reason": "curfew"},
        },
    )

    await BundleWorldScenario(db_session).update_state_from_events(run.id, [event])
    await db_session.refresh(truman)

    assert truman.status["mental_state"]["emotions"] == {
        "joy": 0.0,
        "sadness": 0.0,
        "fear": 0.425,
        "anger": 0.325,
        "arousal": 0.55,
    }
    assert truman.status["mental_state"]["last_change"]["reason"] == "work"


@pytest.mark.asyncio
async def test_mental_state_decays_when_no_matching_events(db_session):
    run = make_run("run-mental-decay")
    truman = make_agent(
        "truman-mental-decay",
        run_id=run.id,
        location_id=None,
        name="Truman",
        profile={"world_role": "truman", "agent_config_id": "truman"},
        status={
            "mental_state": {
                "emotions": {
                    "joy": 0.12,
                    "sadness": 0.0,
                    "fear": 0.4,
                    "anger": 0.0,
                    "arousal": 0.5,
                },
                "last_change": {"tick": 2, "reason": "talk"},
            }
        },
    )
    db_session.add_all([run, truman])
    await db_session.commit()

    await BundleWorldScenario(db_session).update_state_from_events(run.id, [])
    await db_session.refresh(truman)

    emotions = truman.status["mental_state"]["emotions"]
    assert emotions["joy"] == pytest.approx(0.096)
    assert emotions["fear"] == pytest.approx(0.32)
    assert emotions["arousal"] == pytest.approx(0.47)
    assert truman.status["mental_state"]["last_change"] == {"tick": 2, "reason": "talk"}


@pytest.mark.asyncio
async def test_mental_state_updates_are_deterministic(db_session):
    run = make_run("run-mental-deterministic")
    initial = {
        "mental_state": {
            "emotions": {"joy": 0.2, "sadness": 0.1, "fear": 0.15, "anger": 0.05, "arousal": 0.4},
            "last_change": None,
        }
    }
    alice = _seeded_agent(
        db_session, run, agent_id="alice-mental-det", name="Alice", status=dict(initial)
    )
    carol = _seeded_agent(
        db_session, run, agent_id="carol-mental-det", name="Carol", status=dict(initial)
    )
    db_session.add(run)
    await db_session.commit()

    events = [
        make_event(
            "evt-mental-det-a",
            run_id=run.id,
            event_type="talk",
            tick_no=4,
            actor_agent_id=alice.id,
        ),
        make_event(
            "evt-mental-det-c",
            run_id=run.id,
            event_type="talk",
            tick_no=4,
            actor_agent_id=carol.id,
        ),
    ]

    await BundleWorldScenario(db_session).update_state_from_events(run.id, events)
    await db_session.refresh(alice)
    await db_session.refresh(carol)

    assert alice.status["mental_state"] == carol.status["mental_state"]


@pytest.mark.asyncio
async def test_mental_state_rolls_back_with_external_transaction(db_session):
    run = make_run("run-mental-rollback", name="original")
    truman = make_agent(
        "truman-mental-rollback",
        run_id=run.id,
        location_id=None,
        name="Truman",
        profile={"world_role": "truman", "agent_config_id": "truman"},
        status={
            "suspicion_score": 0.1,
            "mental_state": {
                "emotions": {"joy": 0.0, "sadness": 0.0, "fear": 0.2, "anger": 0.0, "arousal": 0.3},
                "last_change": None,
            },
        },
    )
    db_session.add_all([run, truman])
    await db_session.commit()
    run_id = run.id
    truman_id = truman.id

    run.name = "pending-change"
    event = make_event(
        "evt-mental-rollback",
        run_id=run_id,
        event_type="move_rejected",
        actor_agent_id=truman_id,
        payload={"agent_id": truman_id},
    )

    await BundleWorldScenario(db_session).update_state_from_events(run_id, [event])
    await db_session.rollback()

    refreshed_run = await db_session.get(SimulationRun, run_id)
    refreshed_truman = await db_session.get(Agent, truman_id)

    assert refreshed_run is not None
    assert refreshed_run.name == "original"
    assert refreshed_truman is not None
    assert refreshed_truman.status["suspicion_score"] == 0.1
    assert refreshed_truman.status["mental_state"]["emotions"]["fear"] == 0.2


def test_mental_state_defaults_enabled():
    assert BundleWorldScenario().mental_state_enabled is True


@pytest.mark.asyncio
async def test_mental_state_skipped_when_capability_disabled(
    db_session, tmp_path, monkeypatch: pytest.MonkeyPatch
):
    write_hero_bundle(
        tmp_path,
        "alt_world_no_mental",
        scenario_lines=[
            "id: alt_world_no_mental",
            "name: Alt World No Mental",
            "version: 1",
            "adapter: bundle_world",
            "semantics:",
            "  subject_role: protagonist",
            "  alert_metric: anomaly_score",
            "capabilities:",
            "  subject_alert_tracking: false",
            "  mental_state: false",
        ],
        world_lines=[
            "locations:",
            "  - id_suffix: library",
            "    name: 静水图书馆",
            "    location_type: library",
            "    capacity: 4",
            "    x: 5",
            "    y: 6",
            "    attributes:",
            "      kind: quiet",
            "location_id_map:",
            "  apartment: library",
            "occupation_names:",
            "  resident: 住户",
        ],
        agent_lines=[
            "id: hero",
            "name: Hero",
            "world_role: protagonist",
            "occupation: resident",
            "home: apartment",
        ],
        bio="Alt bundle hero",
    )
    configure_project_root(tmp_path, monkeypatch)

    run = make_run(
        "run-alt-world-no-mental",
        name="alt-world-no-mental",
        scenario_type="alt_world_no_mental",
    )
    db_session.add(run)
    await db_session.commit()

    scenario = create_scenario("alt_world_no_mental", db_session)
    await scenario.seed_demo_run(run)

    protagonist = next(agent for agent in await AgentRepository(db_session).list_for_run(run.id))
    starting_score = float((protagonist.status or {}).get("anomaly_score", 0.0))
    event = make_event(
        "evt-alt-world-no-mental",
        run_id=run.id,
        event_type="move_rejected",
        actor_agent_id=protagonist.id,
        payload={"agent_id": protagonist.id},
    )

    await scenario.update_state_from_events(run.id, [event])
    await db_session.refresh(protagonist)

    assert scenario.mental_state_enabled is False
    assert "mental_state" not in (protagonist.status or {})
    assert protagonist.status["anomaly_score"] == starting_score


@pytest.mark.asyncio
async def test_seed_initializes_default_mental_state(db_session):
    run = make_run("run-mental-seed", scenario_type="narrative_world")
    db_session.add(run)
    await db_session.commit()

    scenario = create_scenario("narrative_world", db_session)
    await scenario.seed_demo_run(run)

    agents = await AgentRepository(db_session).list_for_run(run.id)
    assert agents
    for agent in agents:
        assert agent.status["mental_state"]["emotions"] == BASELINE_EMOTIONS
        assert agent.status["mental_state"]["last_change"] is None


@pytest.mark.asyncio
async def test_seed_honors_initial_status_mental_state_override(
    db_session, tmp_path, monkeypatch: pytest.MonkeyPatch
):
    write_hero_bundle(
        tmp_path,
        "alt_world_mental_seed",
        scenario_lines=[
            "id: alt_world_mental_seed",
            "name: Alt World Mental Seed",
            "version: 1",
            "adapter: bundle_world",
            "semantics:",
            "  subject_role: protagonist",
            "  alert_metric: anomaly_score",
        ],
        world_lines=[
            "locations:",
            "  - id_suffix: library",
            "    name: 静水图书馆",
            "    location_type: library",
            "    capacity: 4",
            "    x: 5",
            "    y: 6",
            "    attributes:",
            "      kind: quiet",
            "location_id_map:",
            "  apartment: library",
            "occupation_names:",
            "  resident: 住户",
        ],
        agent_lines=[
            "id: hero",
            "name: Hero",
            "world_role: protagonist",
            "occupation: resident",
            "home: apartment",
        ],
        initial_lines=[
            "status:",
            "  energy: 0.9",
            "  alert_score: 0.25",
            "  mental_state:",
            "    emotions:",
            "      fear: 0.25",
            "      arousal: 0.55",
        ],
        bio="Alt bundle hero",
    )
    configure_project_root(tmp_path, monkeypatch)

    run = make_run(
        "run-alt-world-mental-seed",
        name="alt-world-mental-seed",
        scenario_type="alt_world_mental_seed",
    )
    db_session.add(run)
    await db_session.commit()

    scenario = create_scenario("alt_world_mental_seed", db_session)
    await scenario.seed_demo_run(run)

    protagonist = next(agent for agent in await AgentRepository(db_session).list_for_run(run.id))
    assert protagonist.status["mental_state"]["emotions"] == {
        "joy": 0.0,
        "sadness": 0.0,
        "fear": 0.25,
        "anger": 0.0,
        "arousal": 0.55,
    }


@pytest.mark.asyncio
async def test_mental_state_treats_allow_governance_payload_as_action_type(db_session):
    """live 事件的 payload 常态携带 governance allow / rule allowed，应按动作类型归类。"""
    run = make_run("run-mental-allow-payload")
    truman = make_agent(
        "truman-mental-allow",
        run_id=run.id,
        location_id=None,
        name="Truman",
        profile={"world_role": "truman", "agent_config_id": "truman"},
        status={},
    )
    db_session.add_all([run, truman])
    await db_session.commit()

    event = make_event(
        "evt-mental-allow-payload",
        run_id=run.id,
        event_type="work",
        tick_no=2,
        actor_agent_id=truman.id,
        payload={
            "agent_id": truman.id,
            "governance_execution": {"decision": "allow", "reason": "allowed"},
            "rule_evaluation": {"decision": "allowed"},
        },
    )

    await BundleWorldScenario(db_session).update_state_from_events(run.id, [event])
    await db_session.refresh(truman)

    # work 目标：joy 0.35、arousal 0.55（而非 governance_notice 的 fear 目标）
    assert truman.status["mental_state"]["emotions"] == {
        "joy": 0.175,
        "sadness": 0.0,
        "fear": 0.0,
        "anger": 0.0,
        "arousal": 0.425,
    }
    assert truman.status["mental_state"]["last_change"]["reason"] == "work"


@pytest.mark.asyncio
async def test_mental_state_rule_violation_counts_as_governance_notice(db_session):
    run = make_run("run-mental-rule-risk")
    truman = make_agent(
        "truman-mental-rule-risk",
        run_id=run.id,
        location_id=None,
        name="Truman",
        profile={"world_role": "truman", "agent_config_id": "truman"},
        status={},
    )
    db_session.add_all([run, truman])
    await db_session.commit()

    event = make_event(
        "evt-mental-rule-risk",
        run_id=run.id,
        event_type="move",
        tick_no=3,
        actor_agent_id=truman.id,
        payload={
            "agent_id": truman.id,
            "rule_evaluation": {"decision": "soft_risk", "reason": "restricted zone"},
        },
    )

    await BundleWorldScenario(db_session).update_state_from_events(run.id, [event])
    await db_session.refresh(truman)

    # soft_risk → governance_notice：fear 目标 0.45、arousal 目标 0.5
    assert truman.status["mental_state"]["emotions"] == {
        "joy": 0.0,
        "sadness": 0.0,
        "fear": 0.225,
        "anger": 0.0,
        "arousal": 0.4,
    }


def test_mental_state_helpers_accept_plain_mappings():
    """run_quality 的 API 快照是 dict 形态，分类与参与人判定需同时接受 Mapping。"""
    event = {
        "event_type": "work",
        "tick_no": 3,
        "actor_agent_id": "alice",
        "target_agent_id": None,
        "payload": {
            "agent_id": "alice",
            "governance_execution": {"decision": "allow"},
            "rule_evaluation": {"decision": "allowed"},
        },
    }

    from app.sim.mental_state import classify_mental_state_trigger, involved_agent_ids

    assert classify_mental_state_trigger(event) == "work"
    assert involved_agent_ids(event) == {"alice"}


def test_mental_state_helpers_still_accept_orm_events():
    from app.sim.mental_state import classify_mental_state_trigger, involved_agent_ids

    event = make_event(
        "evt-mapping-compat",
        run_id="run-mapping-compat",
        event_type="talk",
        actor_agent_id="alice",
        target_agent_id="bob",
    )

    assert classify_mental_state_trigger(event) == "social"
    assert involved_agent_ids(event) == {"alice", "bob"}
