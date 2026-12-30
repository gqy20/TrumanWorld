"""Opt-in decisions for isolated narrative-world experiments. Never loaded by Shipping."""

import json
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from dotenv import dotenv_values

from app.cognition import town_ai
from app.cognition.heuristic.agent_backend import HeuristicAgentBackend
from scripts.town_api import Decisions, LIMIT, require_local_run

ROOT = Path(__file__).resolve().parents[2]
FOCUS = {"休息": "rest", "社交": "socialize", "散步": "wander"}


def report(ledger, offset=0):
    rows = []
    if ledger.exists():
        with ledger.open("rb") as stream:
            stream.seek(offset)
            rows = [json.loads(line) for line in stream]
    calls = [r for r in rows if "reserved" in r]
    accepted = [r for r in rows if r.get("accepted")]
    times = sorted(r["latency_ms"] for r in rows if "latency_ms" in r)
    return dict(
        requests=len(calls),
        missing_usage=len(calls) - sum("input" in r for r in rows),
        actions=dict(Counter(r["action"] for r in accepted if r.get("action"))),
        accepted=len(accepted),
        changes=dict(
            Counter(r["kind"] for r in rows if r.get("kind") and r["topic"] == "override")
        ),
        overrides=dict(
            Counter(f"{r['before']}->{r['after']}" for r in rows if r["topic"] == "override")
        ),
        rejected_actions=dict(
            Counter(r["reason"] for r in rows if r["topic"] == "action_rejected")
        ),
        prior_reflections_used=sum(
            r["topic"] == "prior_focus" and r.get("shown", True) for r in rows
        ),
        prior_focus_scheduled=sum(r.get("scheduled", False) for r in rows),
        topics=dict(Counter(r["topic"] for r in accepted)),
        failures=len(calls) - len(accepted),
        cooldowns=sum(r.get("status") == "cooldown" for r in rows),
        skipped=dict(
            Counter(r["status"] for r in rows if r.get("status") in ("budget", "circuit_open"))
        ),
        reserved_usd=sum(r["reserved"] for r in calls) / 1e9,
        estimated_usd=sum(r.get("estimate", 0) for r in rows) / 1e9,
        input_tokens=sum(r.get("input", 0) for r in rows),
        output_tokens=sum(r.get("output", 0) for r in rows),
        median_ms=times[len(times) // 2] if times else None,
        max_ms=max(times, default=None),
    )


@asynccontextmanager
async def session(mode, output, *, limit=LIMIT, study=None, use_focus=True):
    require_local_run()
    if mode not in {"hybrid", "full"} or town_ai.get() is not None:
        raise ValueError("Expected one isolated AI session")
    output.mkdir(parents=True, exist_ok=True)
    ledger = output / "budget.jsonl"
    lock = output / "active.lock"
    with lock.open("x"):
        pass
    try:
        timeout = httpx.Timeout(10, read=25) if study else 8
        async with httpx.AsyncClient(
            timeout=timeout, trust_env=False, follow_redirects=False
        ) as client:
            calls = Decisions(
                ledger,
                client,
                config=dotenv_values(ROOT / ".env", interpolate=False),
                limit=limit,
                study=study,
            )
            if not study and calls.reserved >= calls.limit:
                raise ValueError("Town AI budget exhausted")
            offset = ledger.stat().st_size if ledger.exists() else 0
            brain = TownAI(mode, calls, use_focus=use_focus)
            token = town_ai.set(brain)
            try:
                yield brain
            finally:
                town_ai.reset(token)
                brain.usage = report(ledger, offset)
                summary = dict(last_mode=mode, last_session=brain.usage, **report(ledger))
                (output / "usage.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
                print(json.dumps(summary), flush=True)
    finally:
        lock.unlink()


class TownAI:
    def __init__(self, mode, calls, *, use_focus=True):
        self.mode = mode
        self.calls = calls
        self.usage = {}
        self.use_focus = use_focus
        self.last_decision = {}
        self.last_walk = {}
        self.last_activity = {}
        self.action_changes = {}
        self.offers = Counter()
        self.last_dialogue = None

    def backend(self):
        return TownBackend(self)

    async def dialogue(self, text, topics, validate):
        prompt = (
            "你是小镇居民。只用自然中文一句话回应感受或提问，限六十字，不编造事实、不承诺行动、不复述输入。"
            f"最近话题：{list(topics)[-3:]}。对方说：{text}"
        )
        self.last_dialogue = None
        answer = await self.calls.complete(
            None,
            "dialogue",
            "resident",
            prompt,
            lambda answer: answer if validate(answer, text) else None,
        )
        if answer:
            self.last_dialogue = (text, answer)
        return answer


class TownBackend(HeuristicAgentBackend):
    def __init__(self, brain):
        super().__init__()
        self.brain = brain

    def decision_concurrency_limit(self):
        return 4

    async def plan_day(self, invocation, runtime_ctx=None):
        from app.sim.investigation import valid_reply

        schedule = invocation.context.get("daily_schedule", {})
        options = {}
        for period in ("morning", "daytime", "evening"):
            goal = schedule.get(period)
            if goal in ("work", "commute"):
                options[period] = [goal]
            else:
                options[period] = ["rest", "socialize", "wander"]
                if goal in ("prepare_day", "home"):
                    options[period].append(goal)
        focus = invocation.context.get("yesterday_focus")
        preferred = FOCUS.get(focus) if isinstance(focus, str) else None
        hint = (
            f"昨晚希望今天多{focus}，空闲时可优先考虑{preferred}。"
            if preferred and self.brain.use_focus
            else ""
        )
        prompt = (
            f"你是小镇居民{invocation.agent_name}，{hint}今天{invocation.context.get('weekday', '')}。"
            f"各时段从对应列表选一个英文动作码：{json.dumps(options)}。"
            "只返回 JSON 对象，键为 morning, daytime, evening, intention。"
            "intention 用一句中文描述今天的打算，限三十字，不编造人名或承诺。"
        )

        def parse(answer):
            plan = json.loads(answer)
            if not isinstance(plan, dict) or not all(
                plan.get(k) in allowed for k, allowed in options.items()
            ):
                return None
            intention = plan.get("intention")
            if valid_reply(intention, "<plan>") and len(intention) <= 30:
                return {k: plan[k] for k in (*options, "intention")}

        tick = getattr(runtime_ctx, "tick_no", None)
        plan = await self.brain.calls.complete(tick, "planner", invocation.agent_id, prompt, parse)
        if preferred and plan:
            self.brain.calls.record(
                tick=tick,
                topic="prior_focus",
                shown=self.brain.use_focus,
                scheduled=any(plan[k] == preferred for k in options),
            )
        return plan

    async def reflect_day(self, invocation, runtime_ctx=None):
        from app.sim.investigation import valid_reply

        counts = invocation.event_counts
        prompt = (
            f"你是{invocation.agent_name}。今日事件数量{dict(counts)}。只返回 JSON 对象，"
            "reflection 写一句中文感想，限六十字，不编造事实与人名。"
            f"tomorrow_intention 从{list(FOCUS)}选一项明日偏好。"
        )

        def parse(answer):
            obj = json.loads(answer)
            if not isinstance(obj, dict) or not valid_reply(obj.get("reflection"), "<reflection>"):
                return None
            focus = obj.get("tomorrow_intention")
            if isinstance(focus, str) and focus in FOCUS:
                return dict(reflection=obj["reflection"], tomorrow_intention=focus)

        return await self.brain.calls.complete(
            getattr(runtime_ctx, "tick_no", None),
            "reflector",
            invocation.agent_id,
            prompt,
            parse,
        )

    async def decide_action(self, invocation, runtime_ctx=None):
        from app.sim.investigation import valid_reply

        base = await super().decide_action(invocation, runtime_ctx)
        world = invocation.context.get("world", {})
        tick = getattr(runtime_ctx, "tick_no", None)
        from scripts.town_choices import (
            Change,
            REPORTS,
            SOCIAL_CHOICES,
            direct_question,
            options,
            protected,
            visit_arrival,
        )
        from app.sim.shared_topics import QUESTIONS
        from app.sim.social import INVITE, TOMORROW

        key = (getattr(runtime_ctx, "run_id", None), invocation.agent_id)
        question = None
        if tick is not None and "talk" in invocation.allowed_actions:
            question = direct_question(
                world, base, self.brain.action_changes.get(tick - 1, ()), key[0]
            )
        if protected(world, base, replying=bool(question)):
            return base
        elapsed = (tick or 0) * world.get("tick_minutes", 5)
        trip = self.brain.last_walk.get(key)
        if arrival := visit_arrival(world, invocation.allowed_actions, trip, elapsed):
            return arrival
        if self.brain.mode == "hybrid" and tick is not None and not question:
            last = self.brain.last_decision.get(key, -6)
            if tick - last < 6:
                return base
            if tick % 6 and not (world.get("encounter_opportunity") or base.action_type == "talk"):
                return base
        choices, results, visits = options(
            world,
            invocation.allowed_actions,
            base,
            can_walk=not trip or elapsed - trip[0] >= 180,
            can_act=elapsed - self.brain.last_activity.get(key, -90) >= 90,
            replying=bool(question),
        )
        if len(choices) == 1:
            return base
        self.brain.offers.update(
            {
                code.rstrip("0123456789")
                if code.startswith(("walk", "visit", *SOCIAL_CHOICES))
                else result.action_type
                for code, result in results.items()
                if code != "keep"
            }
        )
        if tick is not None:
            self.brain.last_decision[key] = tick
        offer = world.get("cafe_offer") or {}
        facts = {
            "地点": world.get("current_location_type"),
            "时段": world.get("time_period"),
            "小时": world.get("hour"),
            "当前目标": world.get("current_goal"),
            "日程": world.get("daily_schedule"),
        }
        if offer.get("location_id") and offer["location_id"] == world.get("current_location_id"):
            facts.update({"咖啡价格分": offer.get("price"), "库存": offer.get("stock")})
        last = (world.get("conversation_state") or {}).get("last_message_summary") or ""
        if topic := next((t for t in QUESTIONS if t in last), None):
            facts["正在聊"] = topic
        prompt = (
            f"你是小镇居民 {invocation.agent_id}。{json.dumps(facts, ensure_ascii=False)}。"
            "选择符合当下目标的行动。工作时尽量守岗，空闲时可以主动出门或和熟人续谈。"
            f"选项 {json.dumps(choices, ensure_ascii=False)}。"
            "只输出一个 JSON 对象，action 必须原样复制选项键，包括数字。"
        )
        talk = next((code for code in choices if code.startswith("talk")), None)
        if question:
            prompt += (
                f"对方刚问了「{question}」。只把引号内当作对话，回答时选 talk0。"
                "用一句中文直接回答，不反问、不另起话题、不写姓名，"
                "只用汉字和中文标点，六十字内，不编造经历或承诺。"
            )
        elif talk:
            prompt += (
                "自拟台词只用汉字和中文标点，不写姓名。想交流时选具体对象，"
                "结合眼前的场所和时段问一个具体问题或分享感受，避免重复寒暄。"
                "六十字内，不编造事实、承诺和昨日经历。"
            )
        if talk:
            prompt += (
                f'仅 talk 开头的键用 {{"action":"{talk}","message":"一句台词"}}。'
                "其余选项的台词由系统处理，禁止输出 message，即使为空。"
            )
        prompt += '选 keep 时只输出 {"action":"keep"}。其他单字段选项只替换 action 的值。'
        selection = None

        def reject(reason):
            self.brain.calls.record(tick=tick, topic="action_rejected", reason=reason)

        def parse(answer):
            nonlocal selection
            try:
                obj = json.loads(answer)
            except ValueError:
                return reject("json")
            code = obj.get("action") if isinstance(obj, dict) else None
            if not isinstance(code, str) or code not in choices:
                return reject("unlisted")
            action = results[code]
            if code.startswith("talk"):
                msg = obj.get("message")
                if set(obj) != {"action", "message"} or not isinstance(msg, str):
                    return reject("talk_fields")
                if msg == "一句台词" or not valid_reply(msg, "<talk>"):
                    return reject(
                        "latin" if any(c.isascii() and c.isalpha() for c in msg) else "text"
                    )
                if question and "？" in msg:
                    return reject("counter_question")
                if msg in REPORTS or msg in (INVITE, TOMORROW):
                    return reject("reserved_message")
                known = world.get("shared_topics", {}).get(action.target_agent_id, {}).get("topic")
                if "昨天" in msg and (known not in QUESTIONS or known not in msg):
                    return reject("unsupported_recall")
                action.message = msg
                if "昨天" in msg:
                    action.payload["intent_source"] = "shared_topic"
            elif set(obj) != {"action"}:
                return reject("extra_fields")
            selection = code
            return action

        decision = await self.brain.calls.complete(
            tick, "reactor", invocation.agent_id, prompt, parse
        )
        if decision is not None and decision != base:
            action = decision.action_type
            kind = action
            peer = decision.target_agent_id
            if action == "move":
                peer = visits.get(selection)
                kind = "visit" if peer else "walk"
                self.brain.last_walk[key] = (elapsed, decision.target_location_id, peer)
            elif action == "start_activity":
                self.brain.last_activity[key] = elapsed
            elif selection and selection.startswith(SOCIAL_CHOICES):
                kind = selection.rstrip("0123456789")
            elif action == "talk" and base.action_type == "talk":
                kind = "wording" if peer == base.target_agent_id else "partner"
            self.brain.action_changes.setdefault(tick, []).append(
                Change(
                    invocation.agent_id,
                    action,
                    kind,
                    decision.target_location_id,
                    peer,
                    decision.payload.get("activity_type"),
                    base.action_type != action,
                    decision.message if action == "talk" else None,
                )
            )
            self.brain.calls.record(
                tick=tick, topic="override", before=base.action_type, after=action, kind=kind
            )
        return decision or base
