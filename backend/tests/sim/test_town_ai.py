import asyncio
import json
import sqlite3
from types import SimpleNamespace

import httpx
import pytest

from app.cognition import town_ai
from app.cognition.registry import CognitionRegistry
from app.cognition.types import AgentDecisionResult, AgentActionInvocation
from app.infra.settings import Settings
from scripts.town_ai import TownAI, report
from scripts.town_api import Decisions, LIMIT, MODEL, BASE, StudyBudget
from scripts.town_trial import summarize, trial_dir

CONFIG = dict(
    TRUMANWORLD_LLM_API_KEY="test-key", TRUMANWORLD_LLM_MODEL=MODEL, TRUMANWORLD_LLM_BASE_URL=BASE
)


@pytest.mark.asyncio
async def test_parallel_ceiling_failure_and_no_prompt_in_ledger(tmp_path):
    ledger = tmp_path / "budget.jsonl"
    sent = []

    async def respond(request):
        sent.append(request)
        await asyncio.sleep(0)
        return httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        calls = Decisions(ledger, client, config=CONFIG)
        calls.reserved = LIMIT - 2_500_000
        await asyncio.gather(
            *(calls.complete(i, "reactor", "a", "hidden-secret", str) for i in range(5))
        )
        assert len(sent) == 1
        assert calls.reserved <= LIMIT
        assert report(ledger)["skipped"] == {"budget": 4}
        assert "hidden-secret" not in ledger.read_text()
        assert "test-key" not in ledger.read_text()
        bounded = Decisions(ledger, client, config=CONFIG, limit=2_500_000)
        assert await bounded.complete(6, "reactor", "a", "", str) is None
        assert len(sent) == 1
        for invalid in (0, -1, LIMIT + 1):
            with pytest.raises(ValueError):
                Decisions(ledger, client, config=CONFIG, limit=invalid)


@pytest.mark.asyncio
async def test_mixed_routing_and_dialogue(tmp_path, monkeypatch):
    import app.sim.investigation as investigation

    replies = iter(['{"action":"rest"}', "今天天气真好。", "不要透露密码。", '{"action":"move"}'])
    sent = []

    def respond(request):
        sent.append(json.loads(request.content))
        return httpx.Response(
            200,
            json=dict(
                usage=dict(input_tokens=10, output_tokens=2),
                content=[dict(type="text", text=next(replies))],
            ),
        )

    settings = Settings(agent_backend="heuristic", _env_file=None)
    monkeypatch.setattr(investigation, "get_settings", lambda: settings)
    registry = CognitionRegistry(settings)
    assert town_ai.get() is None
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        ledger = tmp_path / "budget.jsonl"
        brain = TownAI("hybrid", Decisions(ledger, client, config=CONFIG))
        token = town_ai.set(brain)
        try:
            engine = registry.build_agent_backend()

            async def base(*args, **kwargs):
                return AgentDecisionResult(action_type="work")

            monkeypatch.setattr(engine._provider, "decide", base)
            action = AgentActionInvocation(
                "alice",
                "secret",
                {"world": {"recent_memories": ["secret"]}},
                1,
                1,
                ["work", "rest"],
            )
            ctx = SimpleNamespace(tick_no=1)
            assert (await engine.decide_action(action, ctx)).action_type == "work"
            assert not sent
            ctx.tick_no = 6

            async def pause(*args, **kwargs):
                return AgentDecisionResult(
                    action_type="rest", payload={"intent_source": "social_pause"}
                )

            monkeypatch.setattr(engine._provider, "decide", pause)
            action.context["world"]["nearby_agent_id"] = "emma"
            assert (await engine.decide_action(action, ctx)).payload[
                "intent_source"
            ] == "social_pause"
            assert not sent
            monkeypatch.setattr(engine._provider, "decide", base)
            action.context["world"].update(
                current_location_id="home",
                cafe_offer={"location_id": "cafe", "stock": 7, "price": 350},
            )
            assert (await engine.decide_action(action, ctx)).action_type == "rest"
            assert "secret" not in str(sent)
            assert "库存" not in str(sent[0]) and "咖啡价格分" not in str(sent[0])
            action.context["world"]["encounter_opportunity"] = True
            ctx.tick_no = 7
            assert (await engine.decide_action(action, ctx)).action_type == "work"
            assert len(sent) == 1
            assert (await investigation.dialogue_action("想喝咖啡吗"))["answer"] == "今天天气真好。"
            assert "answer" not in await investigation.dialogue_action("喝什么呢")
            assert "answer" not in await investigation.dialogue_action("为什么停电")
            brain.mode = "full"
            action.context["world"]["current_location_id"] = "cafe"
            ctx.tick_no = 7
            assert (await engine.decide_action(action, ctx)).action_type == "work"
            assert len(sent) == 4 and report(ledger)["accepted"] == 2
            assert '"库存": 7' in sent[-1]["messages"][0]["content"]
            assert report(ledger)["overrides"] == {"work->rest": 1}
            assert brain.action_changes == {6: [("alice", "rest")]}
            assert "咖啡" not in ledger.read_text(encoding="utf8")
        finally:
            town_ai.reset(token)
        assert "answer" not in await investigation.dialogue_action("想喝咖啡吗")


@pytest.mark.asyncio
async def test_invalid_json_still_counts_usage_and_fences_are_unwrapped(tmp_path):
    answers = iter(["invalid", '```json\n{"action":"keep"}\n```'])

    def respond(request):
        return httpx.Response(
            200,
            json={
                "usage": {"input_tokens": 11, "output_tokens": 5},
                "content": [{"type": "text", "text": next(answers)}],
            },
        )

    ledger = tmp_path / "ledger"
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        calls = Decisions(ledger, client, config=CONFIG)
        assert await calls.complete(0, "reactor", "a", "", json.loads) is None
        offset = ledger.stat().st_size
        assert await calls.complete(0, "reactor", "a", "", json.loads) == {"action": "keep"}
        assert report(ledger, offset)["input_tokens"] == 11
        assert report(ledger, offset)["requests"] == 1
        assert report(ledger)["input_tokens"] == 22
        assert report(ledger)["missing_usage"] == 0


@pytest.mark.asyncio
async def test_planner_keeps_shift_and_rejects_prose_as_goal():
    plan = dict(morning="commute", daytime="work", evening="rest", intention="下班后想休息一下。")

    async def complete(tick, topic, role, prompt, parse):
        for invalid in ("去办公室", "rest", None):
            assert parse(json.dumps(plan | {"morning": invalid})) is None
        return parse(json.dumps(plan))

    engine = TownAI("hybrid", SimpleNamespace(complete=complete)).backend()
    ctx = {"daily_schedule": {"morning": "commute", "daytime": "work"}}
    invocation = SimpleNamespace(agent_name="A", agent_id="a", context=ctx)
    assert await engine.plan_day(invocation) == plan


@pytest.mark.asyncio
async def test_only_validated_focus_reaches_tomorrows_plan():
    records = []

    async def complete(tick, topic, role, prompt, parse):
        assert "私人" not in prompt
        if topic == "reflector":
            assert not parse(json.dumps(dict(reflection="今天很好。", tomorrow_intention="私人")))
            return parse(json.dumps(dict(reflection="今天很好。", tomorrow_intention="散步")))
        if tick == 288:
            assert "散步" in prompt
        else:
            assert "昨晚" not in prompt
        return parse(
            json.dumps(dict(morning="work", daytime="work", evening="wander", intention="晒太阳。"))
        )

    calls = SimpleNamespace(complete=complete, record=lambda **row: records.append(row))
    engine = TownAI("hybrid", calls).backend()
    invocation = SimpleNamespace(agent_name="A", agent_id="a", event_counts={"work": 2})
    reply = await engine.reflect_day(invocation)
    invocation.context = dict(
        daily_schedule={"morning": "work", "daytime": "work"},
        yesterday_focus=reply["tomorrow_intention"],
        recent_memories=["私人"],
    )
    await engine.plan_day(invocation, SimpleNamespace(tick_no=288))
    invocation.context["yesterday_focus"] = "私人"
    await engine.plan_day(invocation)
    assert records == [dict(topic="prior_focus", tick=288, scheduled=True)]


def test_focus_matches_only_the_next_day_same_person_and_slot():
    from datetime import datetime

    from scripts.town_replay import focus_evidence

    eve, today = "2026-03-02", "2026-03-03"
    records = []
    for person, wish, action in (
        ("a", "休息", "rest"),
        ("b", "社交", "socialize"),
        ("c", "散步", "wander"),
        ("d", "散步", "wander"),
        ("e", "社交", "rest"),
    ):
        records.extend(
            [
                (eve, person, "daily_reflection", None, wish, 192),
                (today, person, "daily_plan", {"morning": action}, None, 288),
            ]
        )
    morning = datetime(2026, 3, 3, 7)
    events = [
        (morning, "a", None, "rest", False, 300),
        (morning.replace(hour=6), "a", None, "rest", False, 288),
        (morning.replace(hour=6), "b", None, "speech", False, 288),
        (morning.replace(day=2), "b", None, "speech", False, 12),
        (morning.replace(hour=12), "b", None, "speech", False, 360),
        (morning, "x", "c", "speech", True, 300),
        (morning, "d", "a", "speech", False, 300),
    ]
    assert focus_evidence(records, events) == {
        today: {
            "rest": dict(plans=1, scheduled=1, observed=1),
            "socialize": dict(plans=2, scheduled=1, observed=0),
            "wander": dict(plans=2, scheduled=2, observed=1),
        }
    }


def test_trial_groups_actual_speakers_and_reconciles_each_frame(tmp_path):
    shop = dict(
        id="s",
        name="cafe",
        balance=100,
        wages=0,
        costs=0,
        sales=0,
        served=0,
        stock=0,
        lost=0,
        arrears=0,
    )
    frame = dict(recent_events=[], town_society=dict(residents=[], businesses=[shop]))

    def save(tick):
        (tmp_path / f"{tick:04}.json").write_text(
            json.dumps(dict(frame, tick=tick, world_time=str(tick)))
        )

    save(0)
    for i, actor in enumerate("aab"):
        frame["recent_events"].append(
            dict(
                id=i,
                actor_agent_id=actor,
                target_agent_id="b" if actor == "a" else "a",
                location_id="home",
                event_type="speech",
                payload=dict(conversation_id="c", message="private"),
            )
        )
        save(i + 1)
    shop.update(sales=30, balance=130)
    save(288)
    shop.update(sales=45, balance=145)
    # Continuing an old conversation, opening elsewhere, then greeting at home again.
    for i, (conversation, site) in enumerate([("c", "home"), ("d", "shop"), ("e", "home")], 3):
        frame["recent_events"].append(
            dict(
                frame["recent_events"][0],
                id=i,
                location_id=site,
                payload=dict(conversation_id=conversation, message="private"),
            )
        )
    save(312)
    summary = summarize(tmp_path)
    assert "private" not in str(summary)
    first, next_day = summary["days"]
    assert summary["dialogue"] == dict(
        unique_lines=1,
        conversations=3,
        two_way=1,
        three_plus=1,
        repeat_opportunities=1,
        repeat_starts=1,
    )
    assert first["speech"] == 3 and first["unique_lines"] == 1
    assert first["two_way"] == 1 and next_day["two_way"] == 0
    assert [d["sales"]["cafe"] for d in summary["days"]] == [30, 15]
    shop["balance"] -= 1
    save(288)
    with pytest.raises(ValueError, match="balance mismatch at tick 288"):
        summarize(tmp_path)


def test_trial_matches_only_the_next_public_action_by_the_same_resident(tmp_path):
    agents = [dict(config_id=key, id=f"run-{key}") for key in ("alice", "bob")]
    changes = {202: [("alice", "talk"), ("bob", "rest")], 203: [("alice", "rest"), ("bob", "rest")]}
    recent = []
    for t, events in [
        (202, [("alice", "rest")]),
        (203, [("alice", "speech"), ("bob", "listen")]),
        (288, [("alice", "encounter_resolved"), ("bob", "rest")]),
    ]:
        for role, kind in events:
            recent.append(
                dict(
                    id=len(recent),
                    tick_no=t,
                    actor_agent_id=f"run-{role}",
                    event_type=kind,
                    payload={"message": "private", "conversation_id": "c"},
                )
            )
        frame = dict(
            tick=t,
            world_time=str(t),
            agents=agents,
            recent_events=recent,
            town_society=dict(businesses=[], residents=[]),
        )
        (tmp_path / f"{t:04}.json").write_text(json.dumps(frame))
    summary = summarize(tmp_path, changes)
    assert summary["action_outcomes"] == dict(observed=2, listening=1, encounter=1, other=0)
    assert "private" not in str(summary) and "alice" not in str(summary)
    with pytest.raises(ValueError, match="Missing public frames"):
        summarize(tmp_path, {288: [("bob", "talk")]})


def test_study_workers_share_a_fixed_ceiling_and_only_settle_once(tmp_path):
    from contextlib import closing

    path = tmp_path / "budget.sqlite"
    with closing(sqlite3.connect(path)) as db, closing(sqlite3.connect(path)) as other:
        a, b = StudyBudget(db, 100), StudyBudget(other, 100)
        first = a.hold(90)
        assert not b.hold(11)
        assert b.hold(10)
        a.settle(first, 20)
        with pytest.raises(RuntimeError):
            a.settle(first, 0)
        assert b.hold(70)
        assert not a.hold(1)
        with pytest.raises(ValueError):
            StudyBudget(db, 200)
    with closing(sqlite3.connect(path)) as db:
        assert not StudyBudget(db, 100).hold(1)
        assert db.execute("SELECT used FROM budget").fetchone() == (100,)
        pool = StudyBudget(db, 100)
        with pytest.raises(RuntimeError):
            pool.settle(2, 11)
        pool.settle(3, 1)
        assert not pool.hold(1)


@pytest.mark.asyncio
async def test_study_retains_unreported_hold_and_accounts_for_rejected_answers(tmp_path):
    from contextlib import closing

    def respond(request):
        if b"unavailable" in request.content:
            raise httpx.ReadTimeout("unavailable")
        return httpx.Response(
            200,
            json=dict(
                id="do-not-export",
                usage=dict(input_tokens=10, output_tokens=2),
                content=[dict(type="text", text="invalid")],
            ),
        )

    ledger = tmp_path / "ledger"
    with closing(sqlite3.connect(":memory:")) as db:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            pool = StudyBudget(db, 3_000_000)
            calls = Decisions(ledger, client, config=CONFIG, study=pool)
            assert await calls.complete(1, "planner", "a", "private", json.loads) is None
            assert await calls.complete(2, "reactor", "a", "unavailable", str) is None
            assert await calls.complete(3, "reactor", "a", "blocked", str) is None
        entries = [json.loads(s) for s in ledger.read_text().splitlines()]
        assert entries[0]["request"] == entries[1]["request"] == 1
        assert entries[1]["peak"] == 5400 and len(entries[1]["response_hash"]) == 64
        assert entries[2]["request"] == entries[3]["request"] == 2
        assert entries[4]["status"] == "budget"
        assert db.execute("SELECT used FROM budget").fetchone()[0] == entries[2]["reserved"] + 5400
        assert "do-not-export" not in ledger.read_text() and "private" not in ledger.read_text()


def test_no_trial_traversal_or_other_provider(tmp_path):
    with pytest.raises(ValueError):
        trial_dir(tmp_path, "trial", "../study")
    with pytest.raises(ValueError):
        trial_dir(tmp_path, "../test")
    with pytest.raises(ValueError):
        Decisions(
            tmp_path / "ledger",
            None,
            config={**CONFIG, "TRUMANWORLD_LLM_BASE_URL": "http://example.org"},
        )
