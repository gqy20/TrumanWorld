from __future__ import annotations

import pytest

from app.store.models import RuleProposal, SimulationRun


@pytest.mark.asyncio
async def test_director_can_list_and_review_rule_proposal(client, db_session):
    run = SimulationRun(
        id="11111111-1111-4111-8111-111111111111",
        name="Dynamic rule API",
        status="running",
        current_tick=2,
    )
    proposal = RuleProposal(
        id="proposal-api-1",
        run_id=run.id,
        template_id="location_shutdown",
        parameters={"location_id": "loc-cafe"},
        scope={},
        status="pending_review",
        requested_start_tick=2,
        requested_end_tick=10,
        created_tick=1,
    )
    db_session.add_all([run, proposal])
    await db_session.commit()

    listed = await client.get(f"/api/runs/{run.id}/director/rule-proposals")
    assert listed.status_code == 200
    assert listed.json()["proposals"][0]["id"] == proposal.id

    reviewed = await client.post(
        f"/api/runs/{run.id}/director/rule-proposals/{proposal.id}/review",
        json={"decision": "approved", "reason": "temporary safety measure"},
    )
    assert reviewed.status_code == 200
    payload = reviewed.json()
    assert payload["proposals"][0]["status"] == "active"
    assert payload["overlays"][0]["status"] == "active"

    overlay_id = payload["overlays"][0]["id"]
    revoked = await client.post(
        f"/api/runs/{run.id}/director/rule-overlays/{overlay_id}/revoke",
        json={"reason": "incident resolved"},
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"
