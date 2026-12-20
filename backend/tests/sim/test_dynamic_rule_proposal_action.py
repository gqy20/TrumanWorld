from datetime import datetime

import pytest

from app.sim.action_resolver import ActionIntent, ActionResolver, ActionResult
from app.sim.persistence import PersistenceManager
from app.sim.runner import TickResult
from app.sim.tick_event_writer import TickEventWriter
from app.sim.world import AgentState, LocationState, WorldState
from app.store.models import Agent, SimulationRun, Location
from app.store.repositories import RuleProposalRepository


def _world() -> WorldState:
    return WorldState(
        current_time=datetime(2026, 3, 2, 12, 0),
        current_tick=5,
        locations={"home": LocationState(id="home", name="Home")},
        agents={
            "alice": AgentState(
                id="alice",
                name="Alice",
                location_id="home",
                status={"world_role": "resident"},
            )
        },
    )


def test_propose_rule_is_an_event_intent_and_does_not_change_world_state():
    world = _world()
    result = ActionResolver().resolve(
        world,
        ActionIntent(
            agent_id="alice",
            action_type="propose_rule",
            payload={
                "template_id": "location_shutdown",
                "parameters": {"location_id": "home"},
                "scope": {"location_id": "home"},
                "reason": "repeated incidents",
                "duration_ticks": 10,
            },
        ),
    )

    assert result.accepted is True
    assert result.action_type == "propose_rule"
    assert result.event_payload["duration_ticks"] == 10
    assert result.event_payload["parameters"] == {"location_id": "home"}
    assert world.world_effects == {}


def test_propose_rule_rejects_unknown_template_without_mutating_world():
    world = _world()
    result = ActionResolver().resolve(
        world,
        ActionIntent(
            agent_id="alice",
            action_type="propose_rule",
            payload={
                "template_id": "make_everything_allowed",
                "parameters": {},
                "duration_ticks": 10,
            },
        ),
    )

    assert result.accepted is False
    assert "unsupported dynamic rule template" in result.reason
    assert world.world_effects == {}


@pytest.mark.asyncio
async def test_accepted_proposal_event_becomes_pending_review_record(db_session):
    run = SimulationRun(
        id="run-proposal-persistence", name="Proposal persistence", status="running"
    )
    location = Location(
        id="proposal-home",
        run_id=run.id,
        name="Home",
        location_type="home",
        capacity=2,
    )
    agent = Agent(
        id="proposal-agent",
        run_id=run.id,
        name="Alice",
        current_location_id=location.id,
        home_location_id=location.id,
        profile={},
        status={},
        current_plan={},
    )
    db_session.add_all([run, location, agent])
    await db_session.commit()

    result = TickResult(
        tick_no=1,
        world_time="2026-03-02T12:05:00",
        tick_delta=1,
        accepted=[
            ActionResult(
                accepted=True,
                action_type="propose_rule",
                reason="proposal_submitted",
                event_payload={
                    "agent_id": agent.id,
                    "location_id": location.id,
                    "template_id": "location_shutdown",
                    "parameters": {"location_id": location.id},
                    "scope": {},
                    "reason": "repeated incidents",
                    "risk_level": "low",
                    "priority": 0,
                    "duration_ticks": 10,
                },
            )
        ],
        rejected=[],
    )
    world = WorldState(
        current_time=datetime(2026, 3, 2, 12, 0),
        agents={agent.id: AgentState(id=agent.id, name=agent.name, location_id=location.id)},
        locations={location.id: LocationState(id=location.id, name=location.name)},
    )
    await PersistenceManager(db_session).persist_tick_results(run.id, result, world, 1)

    proposals = await RuleProposalRepository(db_session).list_for_run(run.id)
    assert len(proposals) == 1
    assert proposals[0].status == "pending_review"
    assert proposals[0].proposer_agent_id == agent.id


@pytest.mark.asyncio
async def test_tick_event_writer_persists_rule_proposal_atomically(db_session):
    run = SimulationRun(id="run-proposal-writer", name="Proposal writer", status="running")
    location = Location(
        id="proposal-writer-home",
        run_id=run.id,
        name="Home",
        location_type="home",
        capacity=2,
    )
    agent = Agent(id="proposal-writer-agent", run_id=run.id, name="Alice")
    db_session.add_all([run, location, agent])
    await db_session.commit()
    result = TickResult(
        tick_no=1,
        world_time="2026-03-02T12:05:00",
        tick_delta=1,
        accepted=[
            ActionResult(
                True,
                "propose_rule",
                "proposal_submitted",
                {
                    "agent_id": agent.id,
                    "location_id": location.id,
                    "template_id": "power_outage",
                    "parameters": {"location_id": location.id},
                    "scope": {},
                    "reason": "writer integration",
                    "risk_level": "low",
                    "priority": 0,
                    "duration_ticks": 10,
                },
            )
        ],
        rejected=[],
    )

    class NoopScenario:
        async def update_state_from_events(self, run_id, events):
            return None

    await TickEventWriter(db_session).persist(
        run_id=run.id,
        result=result,
        scenario=NoopScenario(),
    )
    proposals = await RuleProposalRepository(db_session).list_for_run(run.id)
    assert len(proposals) == 1
    assert proposals[0].status == "pending_review"
