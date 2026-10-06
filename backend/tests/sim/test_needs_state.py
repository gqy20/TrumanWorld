"""Tests for the needs layer (Mental State Phase 1.2, N1).

Covers: advance_needs pure dynamics (slow decay, bounded satisfaction,
deprivation events, per-tick cap), economic-fact decay modulation,
dominant_need derivation, seed initialization/override, capabilities.needs
gating, and tick-transaction rollback.
"""

from __future__ import annotations

import pytest

from app.scenario.bundle_world.scenario import BundleWorldScenario
from app.scenario.factory import create_scenario
from app.sim.mental_state import (
    BASELINE_NEEDS,
    NEED_BASELINE,
    NEED_KEYS,
    advance_needs,
    build_seed_mental_state,
    dominant_need,
    need_decay_multiplier,
    read_needs,
)
from app.store.models import AgentEconomicState
from app.store.repositories import AgentRepository
from tests.factories import make_agent, make_event, make_run

from .helpers import configure_project_root, write_hero_bundle

BASELINE_EMOTIONS = {"joy": 0.0, "sadness": 0.0, "fear": 0.0, "anger": 0.0, "arousal": 0.3}


# ---------------------------------------------------------------------------
# Pure functions: read / seed
# ---------------------------------------------------------------------------


def test_read_needs_fills_baseline_and_clamps():
    assert read_needs(None) == BASELINE_NEEDS
    partial = read_needs({"needs": {"safety": 0.3, "esteem": 5.0, "belonging": -1.0}})
    assert partial["safety"] == 0.3
    assert partial["esteem"] == 1.0
    assert partial["belonging"] == 0.0
    assert partial["physiological"] == NEED_BASELINE
    assert read_needs("garbage") == BASELINE_NEEDS


def test_build_seed_mental_state_includes_needs_by_default():
    seed = build_seed_mental_state(None)
    assert seed["emotions"] == BASELINE_EMOTIONS
    assert seed["needs"] == BASELINE_NEEDS
    assert seed["last_change"] is None

    seed_off = build_seed_mental_state(None, include_needs=False)
    assert "needs" not in seed_off

    seed_override = build_seed_mental_state({"needs": {"physiological": 0.4}})
    assert seed_override["needs"]["physiological"] == 0.4
    assert seed_override["needs"]["safety"] == NEED_BASELINE


# ---------------------------------------------------------------------------
# Pure functions: dynamics
# ---------------------------------------------------------------------------


def test_needs_decay_slowly_without_events():
    advanced = advance_needs(BASELINE_NEEDS)
    assert advanced["physiological"] == 0.68  # 0.7 - 0.02
    assert advanced["safety"] == 0.69  # 0.7 - 0.01
    assert advanced["belonging"] == 0.69
    assert advanced["esteem"] == 0.694  # 0.7 - 0.006
    assert advanced["self_actualization"] == 0.696  # 0.7 - 0.004


def test_needs_decay_clamps_at_zero():
    needs = dict(BASELINE_NEEDS)
    for _ in range(200):
        needs = advance_needs(needs)
    assert all(needs[key] >= 0.0 for key in NEED_KEYS)
    assert needs["physiological"] == 0.0


def test_rest_satisfies_physiological_with_bounded_approach():
    advanced = advance_needs(BASELINE_NEEDS, ("rest",))
    # decay to 0.68, then +0.3 x (1 - 0.68) = 0.776
    assert advanced["physiological"] == 0.776
    assert advanced["safety"] == 0.69


def test_repeated_satisfaction_never_exceeds_one_and_respects_tick_cap():
    advanced = advance_needs(BASELINE_NEEDS, ("social",) * 10)
    belonging = advanced["belonging"]
    assert belonging <= 1.0
    # per-tick positive alpha cap 0.5: two socials applied (0.25 + 0.25),
    # 0.69 -> 0.7675 -> 0.825625 -> rounded 0.8256
    assert belonging == 0.8256


def test_rejected_deepens_belonging_deprivation():
    advanced = advance_needs(BASELINE_NEEDS, ("rejected",))
    assert advanced["belonging"] == 0.54  # 0.69 - 0.15


def test_governance_warn_hits_safety_and_esteem():
    advanced = advance_needs(BASELINE_NEEDS, ("governance_warn",))
    assert advanced["safety"] == 0.49  # 0.69 - 0.2
    assert advanced["esteem"] == 0.594  # 0.694 - 0.1


def test_advance_needs_is_deterministic():
    triggers = ("rest", "social", "rejected")
    economic = {"food_security": 0.2, "housing_security": 1.0, "cash_cents": 9000}
    first = advance_needs(BASELINE_NEEDS, triggers, economic)
    second = advance_needs(BASELINE_NEEDS, triggers, economic)
    assert first == second


# ---------------------------------------------------------------------------
# Pure functions: economic modulation
# ---------------------------------------------------------------------------


def test_decay_multiplier_defaults_to_one_without_facts():
    for key in NEED_KEYS:
        assert need_decay_multiplier(key, None) == 1.0
    assert need_decay_multiplier("physiological", {}) == 1.0


def test_low_food_security_accelerates_physiological_decay():
    facts = {"food_security": 0.2}
    assert need_decay_multiplier("physiological", facts) == pytest.approx(1.8)
    assert need_decay_multiplier("physiological", {"food_security": 1.0}) == 1.0
    assert need_decay_multiplier("physiological", {"food_security": 0.5}) == 1.0
    advanced = advance_needs(BASELINE_NEEDS, (), {"food_security": 0.2})
    assert advanced["physiological"] == 0.664  # 0.7 - 0.02 x 1.8


def test_safety_modulation_multiplicative_and_capped():
    facts = {"housing_security": 0.3, "cash_cents": 3000}
    # 1.5 x 1.3 = 1.95 (cap 2.0 not reached)
    assert need_decay_multiplier("safety", facts) == pytest.approx(1.95)
    only_housing = need_decay_multiplier("safety", {"housing_security": 0.3})
    assert only_housing == pytest.approx(1.5)
    rich = need_decay_multiplier("safety", {"housing_security": 1.0, "cash_cents": 99999})
    assert rich == 1.0


def test_suspended_employment_accelerates_esteem_decay():
    assert need_decay_multiplier("esteem", {"employment_status": "suspended"}) == 1.5
    assert need_decay_multiplier("esteem", {"employment_status": "stable"}) == 1.0


def test_modulation_does_not_apply_to_unrelated_dimensions():
    facts = {"food_security": 0.1, "housing_security": 0.1, "employment_status": "suspended"}
    assert need_decay_multiplier("belonging", facts) == 1.0
    assert need_decay_multiplier("self_actualization", facts) == 1.0


# ---------------------------------------------------------------------------
# Pure functions: dominant need
# ---------------------------------------------------------------------------


def test_dominant_need_is_lowest_satisfaction_with_maslow_tiebreak():
    needs = {
        "physiological": 0.5,
        "safety": 0.6,
        "belonging": 0.5,
        "esteem": 0.7,
        "self_actualization": 0.8,
    }
    assert dominant_need(needs) == "physiological"
    assert dominant_need(BASELINE_NEEDS) == "physiological"  # all equal -> lowest layer


# ---------------------------------------------------------------------------
# Integration: scenario state updater chain
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_apply_writes_needs_alongside_emotions(db_session):
    run = make_run("run-needs-basic")
    alice = make_agent(
        "alice-needs-basic",
        run_id=run.id,
        location_id=None,
        name="Alice",
        profile={"world_role": "cast", "agent_config_id": "alice"},
        status={},
    )
    db_session.add_all([run, alice])
    await db_session.commit()

    event = make_event(
        "evt-needs-rest",
        run_id=run.id,
        event_type="rest",
        tick_no=7,
        actor_agent_id=alice.id,
        payload={"agent_id": alice.id},
    )

    await BundleWorldScenario(db_session).update_state_from_events(run.id, [event])
    await db_session.refresh(alice)

    mental = alice.status["mental_state"]
    assert mental["needs"] == {
        "physiological": 0.776,
        "safety": 0.69,
        "belonging": 0.69,
        "esteem": 0.694,
        "self_actualization": 0.696,
    }
    assert mental["emotions"]["joy"] > 0.0  # emotions chain unaffected


@pytest.mark.asyncio
async def test_apply_modulates_decay_from_economic_states(db_session):
    run = make_run("run-needs-econ")
    poor = make_agent(
        "poor-needs-econ",
        run_id=run.id,
        location_id=None,
        name="Poor",
        profile={"world_role": "cast", "agent_config_id": "poor"},
        status={},
    )
    fine = make_agent(
        "fine-needs-econ",
        run_id=run.id,
        location_id=None,
        name="Fine",
        profile={"world_role": "cast", "agent_config_id": "fine"},
        status={},
    )
    db_session.add_all(
        [
            run,
            poor,
            fine,
            AgentEconomicState(
                id="econ-needs-poor",
                run_id=run.id,
                agent_id=poor.id,
                cash_cents=10000,
                employment_status="stable",
                food_security=0.2,
                housing_security=1.0,
            ),
        ]
    )
    await db_session.commit()

    await BundleWorldScenario(db_session).update_state_from_events(run.id, [])
    await db_session.refresh(poor)
    await db_session.refresh(fine)

    poor_needs = poor.status["mental_state"]["needs"]
    fine_needs = fine.status["mental_state"]["needs"]
    assert poor_needs["physiological"] == 0.664  # modulated x1.8
    assert fine_needs["physiological"] == 0.68  # no economic row -> x1.0


@pytest.mark.asyncio
async def test_needs_roll_back_with_external_transaction(db_session):
    run = make_run("run-needs-rollback")
    truman = make_agent(
        "truman-needs-rollback",
        run_id=run.id,
        location_id=None,
        name="Truman",
        profile={"world_role": "truman", "agent_config_id": "truman"},
        status={
            "mental_state": {
                "emotions": {"joy": 0.0, "sadness": 0.0, "fear": 0.2, "anger": 0.0, "arousal": 0.3},
                "needs": dict(BASELINE_NEEDS),
                "last_change": None,
            },
        },
    )
    db_session.add_all([run, truman])
    await db_session.commit()
    run_id = run.id
    truman_id = truman.id

    event = make_event(
        "evt-needs-rollback",
        run_id=run_id,
        event_type="rest",
        tick_no=3,
        actor_agent_id=truman_id,
        payload={"agent_id": truman_id},
    )

    await BundleWorldScenario(db_session).update_state_from_events(run_id, [event])
    await db_session.rollback()

    from app.store.models import Agent

    refreshed = await db_session.get(Agent, truman_id)
    assert refreshed is not None
    assert refreshed.status["mental_state"]["needs"] == BASELINE_NEEDS
    assert refreshed.status["mental_state"]["emotions"]["fear"] == 0.2


@pytest.mark.asyncio
async def test_seed_initializes_default_needs(db_session):
    run = make_run("run-needs-seed", scenario_type="narrative_world")
    db_session.add(run)
    await db_session.commit()

    scenario = create_scenario("narrative_world", db_session)
    await scenario.seed_demo_run(run)

    agents = await AgentRepository(db_session).list_for_run(run.id)
    assert agents
    for agent in agents:
        assert agent.status["mental_state"]["needs"] == BASELINE_NEEDS


@pytest.mark.asyncio
async def test_seed_honors_initial_needs_override(
    db_session, tmp_path, monkeypatch: pytest.MonkeyPatch
):
    write_hero_bundle(
        tmp_path,
        "alt_world_needs_seed",
        scenario_lines=[
            "id: alt_world_needs_seed",
            "name: Alt World Needs Seed",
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
            "    needs:",
            "      physiological: 0.4",
        ],
        bio="Alt bundle hero",
    )
    configure_project_root(tmp_path, monkeypatch)

    run = make_run(
        "run-alt-world-needs-seed",
        name="alt-world-needs-seed",
        scenario_type="alt_world_needs_seed",
    )
    db_session.add(run)
    await db_session.commit()

    scenario = create_scenario("alt_world_needs_seed", db_session)
    await scenario.seed_demo_run(run)

    protagonist = next(agent for agent in await AgentRepository(db_session).list_for_run(run.id))
    needs = protagonist.status["mental_state"]["needs"]
    assert needs["physiological"] == 0.4
    assert needs["safety"] == NEED_BASELINE


@pytest.mark.asyncio
async def test_needs_skipped_when_capability_disabled(
    db_session, tmp_path, monkeypatch: pytest.MonkeyPatch
):
    write_hero_bundle(
        tmp_path,
        "alt_world_no_needs",
        scenario_lines=[
            "id: alt_world_no_needs",
            "name: Alt World No Needs",
            "version: 1",
            "adapter: bundle_world",
            "semantics:",
            "  subject_role: protagonist",
            "  alert_metric: anomaly_score",
            "capabilities:",
            "  subject_alert_tracking: false",
            "  needs: false",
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
        "run-alt-world-no-needs",
        name="alt-world-no-needs",
        scenario_type="alt_world_no_needs",
    )
    db_session.add(run)
    await db_session.commit()

    scenario = create_scenario("alt_world_no_needs", db_session)
    await scenario.seed_demo_run(run)

    protagonist = next(agent for agent in await AgentRepository(db_session).list_for_run(run.id))
    assert "needs" not in protagonist.status["mental_state"]

    event = make_event(
        "evt-alt-world-no-needs",
        run_id=run.id,
        event_type="rest",
        tick_no=2,
        actor_agent_id=protagonist.id,
        payload={"agent_id": protagonist.id},
    )
    await scenario.update_state_from_events(run.id, [event])
    await db_session.refresh(protagonist)

    mental = protagonist.status["mental_state"]
    assert "needs" not in mental
    assert mental["emotions"] != BASELINE_EMOTIONS  # emotions chain still advances
