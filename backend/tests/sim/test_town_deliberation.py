import json
from datetime import datetime
import pytest
import httpx
from scripts.town_api import Decisions, BASE, MODEL, LIMIT
from app.sim.town_deliberation import consult, apply, pending
from types import SimpleNamespace


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("day", "hour", "expected"),
    [(5, 1, 9600), (5, 4, 4800), (5, 6, 9600), (5, 10, 4800), (10, 6, 4800)],
)
async def test_request_reserves_even_failures_and_does_not_record_untrusted_text(
    tmp_path, monkeypatch, day, hour, expected
):
    # 2026-01-05 is Monday and 2026-01-10 is Saturday.
    clock = SimpleNamespace(now=lambda tz: datetime(2026, 1, day, hour, tzinfo=tz))
    monkeypatch.setattr("scripts.town_api.datetime", clock)
    for k, v in dict(MODEL=MODEL, BASE_URL=BASE, API_KEY="dummy").items():
        monkeypatch.setenv("TRUMANWORLD_LLM_" + k, v)
    log = tmp_path / "usage"
    results = [
        httpx.Response(500),
        httpx.Response(
            200,
            json={
                "usage": {"input_tokens": 20, "output_tokens": 3},
                "content": [{"type": "text", "text": "secret"}],
            },
        ),
        httpx.Response(
            200,
            json={
                "usage": {"input_tokens": 20, "output_tokens": 3},
                "content": [{"type": "text", "text": "keep"}],
            },
        ),
    ]
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: results.pop(0))
    ) as client:
        call = Decisions(log, client)
        args = (2, "yard", "role", {}, {"keep": "保留"})
        assert await call(*args) is None
        assert await call(*args) is None
        assert await call(*args) == "keep"
        assert "secret" not in log.read_text()
        receipt = json.loads(log.read_text().splitlines()[-1])
        assert receipt["peak"] == 9600
        assert receipt["estimate"] == expected
        assert Decisions(log, client).reserved == call.reserved > 0
        call.reserved = LIMIT
        assert await call(*args) is None


@pytest.mark.asyncio
async def test_decision_scope_and_negotiation():
    shop = dict(
        id="c",
        closing_hour=22,
        price=150,
        stock=8,
        sales=300,
        wages=40,
        balance=7000,
        arrears=0,
        lost=1,
        visitors=3,
        served=2,
    )
    town = dict(
        businesses=[shop],
        projects=[],
        contracts=[dict(kind="employment", from_id="c", to_id="b", status="active")],
        issues=[dict(id="i", status="open", proposer_id="a")],
    )

    async def ask(tick, key, role, facts, choices):
        return {"hours": "short", "ballot": "support"}.get(key, "alternate")

    advice = await consult(dict(town_society=town, tick=1, run=dict(id="r")), ask, set())
    token = pending.set(advice)
    try:
        ctx = SimpleNamespace(state=town, run=SimpleNamespace(id="r"))
        apply(ctx, 2)
        assert "space_advice" not in town
        apply(ctx, 1)
        assert town["space_advice"]["terrace"]["site"] == 1
        assert town["negotiation"] == dict(hours=1, votes={"a": "support", "b": "support"})
        town.pop("negotiation")
        town["issues"][0]["status"] = "passed"
        town["issues"].append(
            dict(id="review", status="open", proposer_id="b", support=3, oppose=1)
        )
        advice["issue"] = "review"
        apply(ctx, 1)
        assert "negotiation" not in town
        follow_up = await consult(dict(town_society=town, tick=2, run=dict(id="r")), ask, set())
        assert not follow_up.get("issue") and not follow_up["votes"]
        assert "review" not in follow_up
    finally:
        pending.reset(token)


@pytest.mark.asyncio
async def test_offline_decisions_match_role_tick_and_legal_options(tmp_path, monkeypatch):
    from scripts import town_replay

    path = tmp_path / "choices.json"
    path.write_text(
        json.dumps(
            [
                dict(tick=1, topic="hours", role="employee", choice="short"),
                dict(tick=2, topic="yard", role="owner", choice="bad"),
            ]
        )
    )

    async def capture(output, steps, minutes, *, ask, **kwargs):
        assert await ask(2, "hours", "employee", {}, {"short"}) is None
        assert await ask(1, "hours", "other", {}, {"short"}) is None
        assert await ask(1, "hours", "employee", {}, {"short"}) == "short"
        assert await ask(1, "hours", "employee", {}, {"short"}) is None
        assert await ask(2, "yard", "owner", {}, {"near"}) is None

    monkeypatch.setattr(town_replay, "capture", capture)
    await town_replay.replay_choices(
        SimpleNamespace(
            output=tmp_path,
            decisions=path,
            controlled=False,
            paid_five_days=False,
            without_projects=False,
            steps=120,
            tick_minutes=60,
        )
    )


@pytest.mark.asyncio
async def test_review_once_per_new_complaint_not_per_move():
    p = dict(
        id="square", status="active", site=0, complaints=1, moves=0, visits=4, paid=600, until=0
    )
    shop = dict(
        price=150, stock=4, sales=0, wages=0, balance=8500, arrears=0, lost=0, served=0, visitors=0
    )
    frame = dict(
        tick=30, run=dict(id="r"), town_society=dict(businesses=[shop], issues=[], projects=[p])
    )
    seen = set()

    async def decide(tick, key, role, facts, choices):
        return "move" if key == "square" else "near"

    assert "square" in (await consult(frame, decide, seen))["space"]
    p.update(moves=1, site=1)
    frame["tick"] += 1
    assert "square" not in (await consult(frame, decide, seen))["space"]
    p["complaints"] += 1
    assert "square" in (await consult(frame, decide, seen))["space"]
