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
from scripts.town_choices import Change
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
            assert report(ledger)["rejected_actions"] == {"unlisted": 1}
            assert brain.action_changes == {6: [Change("alice", "rest", "rest")]}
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
    assert records == [dict(topic="prior_focus", tick=288, shown=True, scheduled=True)]
    invocation.context["yesterday_focus"] = "散步"
    await TownAI("hybrid", calls, use_focus=False).backend().plan_day(invocation)
    assert records[-1] == dict(topic="prior_focus", tick=None, shown=False, scheduled=True)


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
        (morning, "d", None, "move_arrived", False, 302),
    ]
    assert focus_evidence(records, events) == {
        today: {
            "rest": dict(plans=1, scheduled=1, observed=1),
            "socialize": dict(plans=2, scheduled=1, observed=0),
            "wander": dict(plans=2, scheduled=2, observed=2),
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
    for i, who in enumerate(("a", "b"), 10):
        frame["recent_events"].append(
            dict(id=i, event_type="speech", actor_agent_id=who, payload={"message": "hi"})
        )
    save(313)
    single = summarize(tmp_path)
    assert single["unthreaded"] == 2 and single["dialogue"]["conversations"] == 5
    assert single["dialogue"]["two_way"] == 1
    shop["balance"] -= 1
    save(288)
    with pytest.raises(ValueError, match="balance mismatch at tick 288"):
        summarize(tmp_path)


@pytest.mark.asyncio
async def test_concrete_choices_are_local_and_verified_and_do_not_preempt_commitments(monkeypatch):
    prompts = []
    records = []
    answers = iter(
        [
            {"action": "visit0"},
            {"action": "walk0"},
            {"action": "talk0", "message": "昨天聊到咖啡，喜欢哪种？"},
            {"action": "talk0", "message": "昨天说的晚饭怎么样？"},
            {"action": "prepare_meal"},
            {"action": "prepare_meal", "target_location_id": "mall"},
            {"action": "walk0"},
        ]
    )

    async def complete(tick, topic, role, prompt, parse):
        prompts.append(prompt)
        return parse(json.dumps(next(answers)))

    async def rest(*args, **kwargs):
        return AgentDecisionResult("rest")

    brain = TownAI(
        "full", SimpleNamespace(complete=complete, record=lambda **row: records.append(row))
    )
    engine = brain.backend()
    monkeypatch.setattr(engine._provider, "decide", rest)
    world = dict(
        current_location_id="private-home-id",
        home_location_id="private-home-id",
        current_goal="wander",
        current_time="2026-03-03T07:00",
        hour=7,
        public_destinations={"private-id": "plaza", "closed": "cafe"},
        unavailable_location_ids=["closed"],
        recent_memories=[{"content": "秘密"}],
        shared_topics={"peer-id": {"topic": "咖啡", "venue": "private-id"}},
        available_activities=[
            {"activity_type": "prepare_meal", "target_location_ids": ["private-home-id"]}
        ],
    )
    invocation = AgentActionInvocation(
        "bob", "", {"world": world}, 1, 1, ["rest", "move", "talk", "start_activity"]
    )

    async def choose(tick):
        return await engine.decide_action(invocation, SimpleNamespace(tick_no=tick))

    world["growth"] = [dict(kind="outing", state="open", due="2026-03-03")]
    assert (await choose(10)).action_type == "rest" and not prompts
    world["growth"] = []
    visit = await choose(12)
    assert visit.action_type == "move" and visit.target_location_id == "private-id"
    assert brain.action_changes[12][0].peer == "peer-id"
    assert brain.offers["visit"] == brain.offers["walk"] == 1
    assert "message" not in prompts[-1]
    assert (await choose(13)).action_type == "rest" and "walk0" not in prompts[-1]
    world.update(
        nearby_agent_id="stranger",
        self_id="owner",
        location_occupants=[
            {"id": "stranger", "name": "David"},
            {"id": "peer-id", "name": "Lauren"},
            {"id": "owner", "name": "Bob"},
        ],
    )
    assert (await choose(14)).target_agent_id == "peer-id"
    assert "message" in prompts[-1] and '"talk0"' in prompts[-1]
    assert '{"action":"talk0","message":' in prompts[-1]
    assert '{"action":"keep"}' in prompts[-1] and "禁止输出 message" in prompts[-1]
    assert (await choose(15)).action_type == "rest"
    assert (await choose(16)).payload == {"activity_type": "prepare_meal"}
    assert (await choose(35)).action_type == "rest"
    trip = await choose(48)
    assert trip.payload["intent_source"] == "self_walk"
    assert "visit0" not in prompts[-1]
    assert [r["reason"] for r in records if r["topic"] == "action_rejected"] == [
        "unlisted",
        "unsupported_recall",
        "extra_fields",
    ]
    assert "晚饭" not in str(records)
    assert all(
        word not in str(prompts)
        for word in ("秘密", "private-id", "private-home-id", "peer-id", "closed")
    )


@pytest.mark.asyncio
async def test_social_actions_need_visible_evidence_and_cannot_invent_a_report(monkeypatch):
    from app.sim.shared_topics import QUESTIONS
    from app.sim.social import INVITE_TOPIC, TOMORROW, VERIFY, WORK_ACCOUNT
    from scripts.town_choices import protected

    prompts, records = [], []
    selections = iter(
        [
            dict(action="resume0"),
            dict(action="report0"),
            dict(action="invite0"),
            dict(action="talk0", message=WORK_ACCOUNT),
            dict(action="invite0"),
            dict(action="report0"),
            dict(action="resume0"),
        ]
    )

    async def complete(tick, topic, role, prompt, parse):
        prompts.append(prompt)
        return parse(json.dumps(next(selections)))

    async def rest(*args, **kwargs):
        return AgentDecisionResult("rest")

    brain = TownAI("full", SimpleNamespace(complete=complete, record=lambda **r: records.append(r)))
    engine = brain.backend()
    monkeypatch.setattr(engine._provider, "decide", rest)
    world = dict(
        self_id="me",
        nearby_agent_id="private-id",
        current_goal="talk",
        hour=19,
        current_location_id="cafe",
        social_location_ids=["plaza"],
        location_occupants=[dict(id="private-id", name="小林")],
        growth=[dict(kind="skill", topic=INVITE_TOPIC, state="trial")],
        nearby_relationship=dict(relationship_level="friend", trust=0.5),
        shared_topics={"private-id": dict(topic="咖啡", venue="hidden")},
        work_tips={"private-id": VERIFY},
    )
    invocation = AgentActionInvocation("bob", "", {"world": world}, 1, 1, ["talk", "rest"])

    async def choose(tick):
        return await engine.decide_action(invocation, SimpleNamespace(tick_no=tick))

    for i, (kind, message) in enumerate(
        [("resume", QUESTIONS["咖啡"]), ("report", VERIFY), ("invite", TOMORROW)]
    ):
        result = await choose(i)
        assert result.message == message and result.target_agent_id == "private-id"
        assert brain.action_changes[i][0].kind == kind
        assert brain.offers[kind] == i + 1
    assert (await choose(3)).action_type == "rest"
    assert records[-1]["reason"] == "reserved_message"
    world["nearby_relationship"]["trust"] = 0.3
    world["work_tips"]["private-id"] = "不应转述"
    assert (await choose(4)).action_type == "rest"
    assert "invite0" not in prompts[-1] and "report0" not in prompts[-1]
    assert (await choose(5)).action_type == "rest"
    world["growth"].append(dict(kind="commitment", state="open"))
    assert (await choose(6)).action_type == "rest"
    assert "resume0" not in prompts[-1]
    assert all(x not in str(prompts) for x in ("private-id", "hidden", "不应转述", VERIFY))
    world.update(workplace_location_id="cafe", cafe_offer=dict(location_id="cafe"))
    assert protected(world, AgentDecisionResult("work"))


@pytest.mark.asyncio
async def test_only_direct_public_questions_can_bypass_the_decision_interval(monkeypatch):
    from app.sim.shared_topics import QUESTIONS

    prompts = []
    logs = []
    peer, me = "run-bob", "run-alice"
    base = AgentDecisionResult("talk", target_agent_id=peer, message="你好。")
    last = "你喜欢哪种口味？"
    chat = dict(participant_ids=[peer, me], active_speaker_id=peer, last_message_summary=last)
    world = dict(
        self_id=me,
        nearby_agent_id=peer,
        conversation_state=chat,
        pending_reply=dict(from_agent_id=peer),
        recent_memories=[{"content": "私人记录"}],
    )
    invocation = AgentActionInvocation("alice", "", {"world": world}, 1, 1, ["talk", "rest"])

    async def complete(tick, topic, role, prompt, parse):
        prompts.append(prompt)
        assert not parse('{"action":"talk1","message":"你好。"}')
        assert not parse('{"action":"talk0","message":"一句台词"}')
        assert not parse('{"action":"talk0","message":"你呢？"}')
        return parse('{"action":"talk0","message":"我喜欢果香浓一点的。"}')

    async def greet(*args, **kwargs):
        return base

    brain = TownAI(
        "hybrid", SimpleNamespace(complete=complete, record=lambda **row: logs.append(row))
    )
    engine = brain.backend()
    monkeypatch.setattr(engine._provider, "decide", greet)
    brain.last_decision["run", "alice"] = 9
    ctx = SimpleNamespace(tick_no=10, run_id="run")
    assert (await engine.decide_action(invocation, ctx)).message == base.message
    brain.action_changes[9] = [Change("bob", "talk", "wording", peer=me, message=last)]
    chat["participant_ids"].append("run-carol")
    await engine.decide_action(invocation, ctx)
    chat["participant_ids"].pop()
    chat["last_message_summary"] = "换一个未核实的问题？"
    await engine.decide_action(invocation, ctx)
    assert not prompts
    chat["last_message_summary"] = last
    answer = await engine.decide_action(invocation, ctx)
    assert answer.message == "我喜欢果香浓一点的。" and answer.target_agent_id == peer
    assert answer.payload["intent_source"] == "direct_reply"
    assert last in prompts[0] and "私人记录" not in prompts[0] and "果香" not in str(logs)
    base.payload["intent_source"] = "direct_reply"
    chat["last_message_summary"] = QUESTIONS["咖啡"]
    ctx.tick_no = 11
    await engine.decide_action(invocation, ctx)
    assert QUESTIONS["咖啡"] in prompts[-1]
    world["director_directives"] = [{"id": "d"}]
    await engine.decide_action(invocation, ctx)
    assert len(prompts) == 2


def test_visit_waits_briefly_on_site_and_can_only_greet_the_intended_person():
    from scripts.town_choices import visit_arrival

    world = dict(
        current_location_id="plaza",
        current_goal="talk",
        self_id="a",
        shared_topics={"b": {"topic": "咖啡"}},
        location_occupants=[{"id": "a"}],
    )

    def arrive(now):
        return visit_arrival(world, ["talk", "rest"], (40, "plaza", "b"), now)

    assert arrive(50).action_type == "rest"
    assert arrive(65) is None
    world["location_occupants"].append({"id": "c"})
    assert arrive(50) is None
    world["location_occupants"].append({"id": "b"})
    assert arrive(55).target_agent_id == "b"
    world["current_location_id"] = "mall"
    assert arrive(55) is None


def test_visits_can_choose_a_person_at_a_venue_already_on_the_itinerary():
    from scripts.town_choices import options

    world = dict(
        current_goal="talk",
        current_location_id="home",
        hour=10,
        public_destinations={"station": "plaza"},
        shared_topics={str(i): dict(venue="station", topic="散步") for i in range(5)},
    )
    base = AgentDecisionResult("move", target_location_id="station")
    menu, _, visits = options(world, ["move"], base, can_walk=True, can_act=False)
    assert "walk0" not in menu
    assert visits == {"visit0": "0", "visit1": "1", "visit2": "2"}


def test_public_options_require_connected_capacity_and_own_facilities():
    from app.sim.activity import ActivityInstance
    from app.sim.runtime_context_utils import _public_destinations, build_agent_world_context
    from app.sim.world import WorldState, LocationState, AgentState
    from app.sim.world_map import WorldMapTopology, WorldMapNode, WorldMapEdge
    from datetime import datetime

    sites = {
        k: LocationState(id=k, name=k, location_type=k)
        for k in ("plaza", "shop", "home", "cafe", "office")
    }
    nodes = {k: WorldMapNode(k, i, 0) for i, k in enumerate(sites)}
    topology = WorldMapTopology(
        nodes,
        tuple(WorldMapEdge("home", key) for key in ("cafe", "plaza", "office")),
        {k: k for k in sites},
    )
    world = WorldState(datetime(2026, 3, 3), locations=sites, topology=topology)
    assert _public_destinations(world, "home", []) == {"cafe": "cafe", "plaza": "plaza"}
    actor = AgentState("a", "Alice", "home")
    world.agents[actor.id] = actor
    actor.activity = ActivityInstance(
        "act", "a", "prepare_meal", "performing", 0, world.current_time, None, 300
    )

    def destinations():
        return build_agent_world_context(
            world=world,
            agent_id="a",
            current_goal="wander",
            current_location_id="home",
            home_location_id="home",
            nearby_agent_id=None,
        ).get("public_destinations")

    assert not destinations()
    actor.activity.status = "completed"
    assert destinations() == {"cafe": "cafe", "plaza": "plaza"}
    sites["plaza"].capacity = 1
    sites["plaza"].occupants.add("guest")
    assert not _public_destinations(world, "home", ["cafe"])
    assert not _public_destinations(world, "unknown", [])


def test_final_receipts_require_exact_public_actor_target_and_link(tmp_path):
    agents = [dict(config_id=key, id=f"run-{key}") for key in ("a", "b", "c")]
    recent = []

    def add(tick, actor, event, **payload):
        recent.append(
            dict(
                id=len(recent),
                tick_no=tick,
                actor_agent_id=f"run-{actor}",
                event_type=event,
                location_id="plaza",
                target_agent_id=payload.pop("peer", None),
                payload=payload,
            )
        )

    changes = {
        0: [Change("a", "move", "visit", "plaza", "run-b"), Change("c", "move", "walk", "shop")],
        2: [
            Change("a", "start_activity", "start_activity", "plaza", activity="sit_in_plaza"),
            Change("b", "talk", "wording", peer="run-a", type_changed=False, message="你好"),
        ],
        3: [Change("a", "talk", "talk", peer="run-b", message="好久不见")],
    }
    for tick in range(5):
        if tick == 1:
            add(1, "a", "move", movement_id="m1", to_location_id="plaza")
            add(1, "c", "move", movement_id="m2", to_location_id="plaza")
        if tick == 2:
            add(2, "a", "move_arrived", movement_id="m1", to_location_id="plaza")
            add(2, "c", "move_arrived", movement_id="m2", to_location_id="plaza")
        if tick == 3:
            add(3, "a", "activity_started", activity_id="s", activity_type="sit_in_plaza")
            add(3, "b", "speech", peer="run-a", conversation_id="c", message="你好")
        if tick == 4:
            add(4, "b", "activity_completed", activity_id="s", activity_type="sit_in_plaza")
            add(4, "a", "activity_interrupted", activity_id="s")
            add(4, "a", "speech", peer="run-b", conversation_id="c", message="下午好")
        frame = dict(
            tick=tick,
            world_time=str(tick),
            agents=agents,
            recent_events=recent,
            town_society=dict(businesses=[], residents=[]),
        )
        (tmp_path / f"{tick:04}.json").write_text(json.dumps(frame))
    result = summarize(tmp_path, changes)
    assert result["public_matches"] == {
        0: ["visit", False],
        4: ["start_activity", False],
        5: ["wording", True],
        8: ["talk", False],
    }
    r = result["receipts"]
    assert r["visit"] == {
        "chosen": 1,
        "observed": 1,
        "completed": 1,
        "met_within_hour": 1,
        "two_way_within_hour": 1,
    }
    assert r["wording"] == {"chosen": 1, "observed": 1, "verbatim": 1}
    assert r["talk"] == {"chosen": 1, "observed": 1}
    assert "好久不见" not in repr(changes)
    assert r["walk"] == {"chosen": 1, "other": 1}
    assert r["start_activity"] == {"chosen": 1, "observed": 1, "activity_interrupted": 1}


def test_trial_matches_only_the_next_public_action_by_the_same_resident(tmp_path):
    agents = [dict(config_id=key, id=f"run-{key}") for key in ("alice", "bob")]
    changes = {
        202: [Change("alice", "talk", "talk"), Change("bob", "rest", "rest")],
        203: [Change("alice", "rest", "rest"), Change("bob", "rest", "rest")],
    }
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
        summarize(tmp_path, {288: [Change("bob", "talk", "talk")]})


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


@pytest.mark.asyncio
@pytest.mark.parametrize("recover", [True, False])
async def test_study_pauses_and_probes_once_with_a_new_decision(tmp_path, monkeypatch, recover):
    from contextlib import closing

    sent, pauses = [], []

    async def pause(seconds):
        pauses.append(seconds)
        await asyncio.sleep(0)

    async def respond(request):
        sent.append(json.loads(request.content)["messages"][0]["content"])
        await asyncio.sleep(0)
        if len(sent) <= 3 or not recover:
            raise httpx.ReadTimeout("sensitive timeout details")
        return httpx.Response(
            200,
            json=dict(
                usage=dict(input_tokens=1, output_tokens=1), content=[dict(type="text", text="ok")]
            ),
        )

    monkeypatch.setattr("scripts.town_api.sleep", pause)
    ledger = tmp_path / "budget.jsonl"
    with closing(sqlite3.connect(":memory:")) as db:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            calls = Decisions(ledger, client, config=CONFIG, study=StudyBudget(db, LIMIT))
            for i in range(3):
                assert await calls.complete(i, "reactor", "a", str(i), str) is None
            answers = await asyncio.gather(
                *(calls.complete(i, "reactor", "a", str(i), str) for i in range(3, 6))
            )
            assert pauses == [240]
            assert answers == (["ok"] * 3 if recover else [None] * 3)
            assert sent == list(map(str, range(6 if recover else 4)))
            assert report(ledger)["skipped"] == ({} if recover else {"circuit_open": 2})
            assert "sensitive" not in ledger.read_text()
            assert report(ledger)["cooldowns"] == 1


@pytest.mark.asyncio
async def test_late_success_cannot_reopen_after_auth_or_rate_failure(tmp_path):
    from contextlib import closing

    async def respond(request):
        if b"slow" in request.content:
            await asyncio.sleep(0)
            return httpx.Response(
                200,
                json=dict(
                    usage=dict(input_tokens=1, output_tokens=1),
                    content=[dict(type="text", text="ok")],
                ),
            )
        return httpx.Response(429)

    ledger = tmp_path / "budget.jsonl"
    with closing(sqlite3.connect(":memory:")) as db:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            calls = Decisions(ledger, client, config=CONFIG, study=StudyBudget(db, LIMIT))
            assert await asyncio.gather(
                calls.complete(1, "reactor", "a", "slow", str),
                calls.complete(1, "reactor", "b", "fast", str),
            ) == ["ok", None]
            assert not await calls.complete(2, "reactor", "a", "fast", str)
    assert report(ledger)["requests"] == 2
    assert report(ledger)["skipped"] == {"circuit_open": 1}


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
