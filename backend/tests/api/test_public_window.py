from datetime import UTC, datetime
from uuid import UUID
import pytest
from tests.factories import make_event, make_run


@pytest.mark.asyncio
async def test_public_range_is_inclusive_stable_private_and_bounded(client, db_session):
    run, other = str(UUID(int=1)), str(UUID(int=2))
    db_session.add_all([make_run(run, current_tick=8), make_run(other, current_tick=8)])
    await db_session.flush()

    def event(key, tick, owner=run, visibility="public", **payload):
        return make_event(
            key,
            run_id=owner,
            tick_no=tick,
            event_type="speech",
            visibility=visibility,
            payload=payload,
        )

    a = event(
        "a",
        3,
        message="hello",
        source_event_id="SECRET",
        memory="SECRET",
        work_account={"x": "SECRET"},
        conversation_id="c",
    )
    b = event("b", 3, message={"x": "SECRET"})
    b.created_at = a.created_at = datetime(2026, 3, 2, tzinfo=UTC)
    hidden = event("conflict", 5)
    hidden.payload = {"visibility": "private", "message": "SECRET"}
    db_session.add_all(
        [
            event("before", 2),
            hidden,
            event("hidden", 3, visibility="private", message="SECRET"),
            event("foreign", 4, other),
            b,
            a,
            event("end", 7),
            event("after", 8),
        ]
    )
    await db_session.commit()
    url = f"/api/runs/{run}/events/public"

    async def query(first, last, limit=500):
        return await client.get(url, params=dict(since_tick=first, through_tick=last, limit=limit))

    response = await query(3, 7, 3)
    assert response.status_code == 200 and "SECRET" not in response.text
    body = response.json()
    assert not body["truncated"]
    assert [e["id"] for e in body["events"]] == ["a", "b", "end"]
    assert body["events"][0]["payload"] == {"message": "hello", "conversation_id": "c"}
    assert body["events"][1]["payload"] == {}
    assert (await query(3, 7, 1)).json() == {"events": body["events"][:1], "truncated": True}
    assert (await query(3, 3)).json()["events"] + (await query(4, 7)).json()["events"] == body[
        "events"
    ]
    assert (await query(4, 6)).json() == {"events": [], "truncated": False}
    for args in ((-1, 2), (5, 4), (3, 9), (3, 7, 0), (3, 7, 2001)):
        assert (await query(*args)).status_code == 422
    assert (
        await client.get(url.replace(run, str(UUID(int=3))) + "?since_tick=0&through_tick=0")
    ).status_code == 404
