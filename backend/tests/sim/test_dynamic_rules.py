from __future__ import annotations

import pytest
import pytest_asyncio

from app.sim.dynamic_rules import (
    MAX_OVERLAY_TTL_TICKS,
    DynamicRuleError,
    DynamicRuleService,
    validate_rule_spec,
)
from app.store.models import Agent, SimulationRun


@pytest_asyncio.fixture
async def rule_run(db_session):
    run = SimulationRun(id="run-dynamic-rules", name="Dynamic rules", status="running")
    agent = Agent(id="agent-rule-proposer", run_id=run.id, name="Alice")
    db_session.add_all([run, agent])
    await db_session.commit()
    return run, agent


def test_validate_rule_spec_accepts_whitelisted_location_template():
    parameters, scope = validate_rule_spec(
        template_id="location_shutdown",
        parameters={"location_id": "loc-cafe"},
        scope={"location_id": "loc-cafe"},
        start_tick=4,
        end_tick=20,
        priority=200,
        risk_level="medium",
    )

    assert parameters["location_id"] == "loc-cafe"
    assert scope == {"location_id": "loc-cafe"}


@pytest.mark.parametrize(
    ("template_id", "parameters", "scope", "error"),
    [
        ("arbitrary_rule", {}, {}, "unsupported dynamic rule template"),
        ("location_shutdown", {}, {}, "requires a location_id"),
        ("action_restriction", {}, {}, "requires an action_type"),
    ],
)
def test_validate_rule_spec_rejects_unbounded_or_unknown_specs(
    template_id, parameters, scope, error
):
    with pytest.raises(DynamicRuleError, match=error):
        validate_rule_spec(
            template_id=template_id,
            parameters=parameters,
            scope=scope,
            start_tick=0,
            end_tick=10,
            priority=0,
            risk_level="low",
        )

    with pytest.raises(DynamicRuleError, match="TTL"):
        validate_rule_spec(
            template_id="location_shutdown",
            parameters={"location_id": "loc-cafe"},
            scope={},
            start_tick=0,
            end_tick=MAX_OVERLAY_TTL_TICKS + 1,
            priority=0,
            risk_level="low",
        )


@pytest.mark.asyncio
async def test_proposal_review_activation_and_active_tick_query(db_session, rule_run):
    run, agent = rule_run
    service = DynamicRuleService(db_session)
    proposal = await service.create_proposal(
        run_id=run.id,
        created_tick=1,
        template_id="location_shutdown",
        parameters={"location_id": "loc-cafe"},
        reason="repeated incidents",
        risk_level="medium",
        priority=300,
        requested_end_tick=20,
        proposer_agent_id=agent.id,
    )
    await service.submit_for_review(proposal.id, tick_no=2)
    reviewed, overlay = await service.review_proposal(
        proposal.id,
        decision="approved",
        reviewer_type="director",
        reviewer_id="director-1",
        tick_no=2,
        reason="temporary safety measure",
    )
    assert reviewed.status == "approved"
    assert overlay is not None
    assert overlay.status == "approved"
    assert overlay.start_tick == 2
    assert overlay.end_tick == 20

    await service.activate_overlay(overlay.id, tick_no=2)
    await db_session.commit()

    active = await service.overlays.list_active(run.id, tick_no=2)
    assert [item.id for item in active] == [overlay.id]
    assert await service.overlays.list_active(run.id, tick_no=20) == []

    logs = await service.logs.list_for_run(run.id, proposal_id=proposal.id)
    assert [log.decision for log in reversed(logs)] == ["submitted", "approved", "activated"]


@pytest.mark.asyncio
async def test_rejected_proposal_does_not_create_overlay(db_session, rule_run):
    run, _ = rule_run
    service = DynamicRuleService(db_session)
    proposal = await service.create_proposal(
        run_id=run.id,
        created_tick=1,
        template_id="power_outage",
        parameters={"location_id": "loc-hospital"},
        requested_end_tick=8,
    )
    await service.submit_for_review(proposal.id, tick_no=1)
    reviewed, overlay = await service.review_proposal(
        proposal.id,
        decision="rejected",
        reviewer_type="human",
        reviewer_id="admin",
        tick_no=2,
        reason="insufficient evidence",
    )
    await db_session.commit()

    assert reviewed.status == "rejected"
    assert overlay is None
    assert await service.overlays.list_for_run(run.id) == []


@pytest.mark.asyncio
async def test_revoke_and_expire_update_proposal_and_audit(db_session, rule_run):
    run, _ = rule_run
    service = DynamicRuleService(db_session)
    proposal = await service.create_proposal(
        run_id=run.id,
        created_tick=1,
        template_id="action_restriction",
        parameters={"action_type": "work"},
        requested_end_tick=10,
    )
    await service.submit_for_review(proposal.id, tick_no=1)
    _, overlay = await service.review_proposal(
        proposal.id,
        decision="approved",
        reviewer_type="director",
        reviewer_id="director-1",
        tick_no=1,
    )
    assert overlay is not None
    await service.activate_overlay(overlay.id, tick_no=1)
    await service.revoke_overlay(
        overlay.id,
        tick_no=3,
        actor_type="human",
        actor_id="admin",
        reason="world stabilized",
    )
    assert overlay.status == "revoked"
    assert proposal.status == "revoked"

    proposal2 = await service.create_proposal(
        run_id=run.id,
        created_tick=4,
        template_id="power_outage",
        parameters={"location_id": "loc-office"},
        requested_end_tick=6,
    )
    await service.submit_for_review(proposal2.id, tick_no=4)
    _, overlay2 = await service.review_proposal(
        proposal2.id,
        decision="approved",
        reviewer_type="director",
        reviewer_id="director-1",
        tick_no=4,
    )
    assert overlay2 is not None
    await service.activate_overlay(overlay2.id, tick_no=4)
    expired = await service.expire_overlays(run.id, tick_no=6)
    await db_session.commit()

    assert [item.id for item in expired] == [overlay2.id]
    assert overlay2.status == "expired"
    assert proposal2.status == "expired"


@pytest.mark.asyncio
async def test_auto_review_requires_explicit_reviewer_and_only_approves_low_risk(
    db_session, rule_run
):
    from unittest.mock import AsyncMock

    run, _ = rule_run
    service = DynamicRuleService(db_session)
    low = await service.create_proposal(
        run_id=run.id,
        created_tick=1,
        template_id="power_outage",
        parameters={"location_id": "loc-cafe"},
        risk_level="low",
        requested_end_tick=8,
    )
    high = await service.create_proposal(
        run_id=run.id,
        created_tick=1,
        template_id="location_shutdown",
        parameters={"location_id": "loc-hospital"},
        risk_level="high",
        requested_end_tick=8,
    )
    await service.submit_for_review(low.id, tick_no=1)
    await service.submit_for_review(high.id, tick_no=1)

    service.auto_enabled = True
    assert await service.auto_review_pending(run.id, tick_no=1) == []
    assert low.status == high.status == "pending_review"
    service.rule_reviewer = AsyncMock()
    service.rule_reviewer.review.side_effect = [
        RuntimeError(),
        {},
        {"decision": "approve", "reason": "ok"},
    ]
    for _ in range(2):
        assert not await service.auto_review_pending(run.id, tick_no=1)
        assert low.status == "pending_review"
    with pytest.raises(DynamicRuleError, match="explicit"):
        await service.review_proposal(
            high.id, decision="approved", reviewer_type="director_auto", reviewer_id=None, tick_no=1
        )
    overlays = await service.auto_review_pending(run.id, tick_no=1)
    assert service.rule_reviewer.review.await_count == 3
    await db_session.commit()

    assert len(overlays) == 1
    assert all(overlay.status == "active" for overlay in overlays)
    assert (await service.proposals.get(low.id)).status == "active"
    assert (await service.proposals.get(high.id)).status == "pending_review"


@pytest.mark.asyncio
async def test_rule_lifecycle_rolls_back_as_one_transaction(db_session, rule_run):
    run, _ = rule_run
    run_id = run.id
    service = DynamicRuleService(db_session)
    with pytest.raises(RuntimeError, match="rollback"):
        async with db_session.begin():
            proposal = await service.create_proposal(
                run_id=run_id,
                created_tick=1,
                template_id="location_shutdown",
                parameters={"location_id": "loc-cafe"},
                requested_end_tick=5,
            )
            await service.submit_for_review(proposal.id, tick_no=1)
            raise RuntimeError("rollback")

    assert await service.proposals.list_for_run(run_id) == []
    assert await service.logs.list_for_run(run_id) == []
