"""Opt-in decisions for isolated narrative-world experiments. Never loaded by Shipping."""

import json
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from dotenv import dotenv_values

from app.cognition import town_ai
from app.cognition.heuristic.agent_backend import HeuristicAgentBackend
from app.cognition.types import AgentDecisionResult
from scripts.town_api import Decisions, LIMIT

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
        overrides=dict(
            Counter(f"{r['before']}->{r['after']}" for r in rows if r["topic"] == "override")
        ),
        prior_reflections_used=sum(r["topic"] == "prior_focus" for r in rows),
        prior_focus_scheduled=sum(r.get("scheduled", False) for r in rows),
        topics=dict(Counter(r["topic"] for r in accepted)),
        failures=len(calls) - len(accepted),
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
async def session(mode, output, *, limit=LIMIT, study=None):
    if mode not in {"hybrid", "full"} or town_ai.get() is not None:
        raise ValueError("Expected one isolated AI session")
    output.mkdir(parents=True, exist_ok=True)
    ledger = output / "budget.jsonl"
    lock = output / "active.lock"
    with lock.open("x"):
        pass
    try:
        async with httpx.AsyncClient(timeout=8, trust_env=False, follow_redirects=False) as client:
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
            brain = TownAI(mode, calls)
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
    def __init__(self, mode, calls):
        self.mode = mode
        self.calls = calls
        self.usage = {}
        self.last_decision = {}
        self.action_changes = {}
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
        hint = f"昨晚希望今天多{focus}，空闲时可优先考虑{preferred}。" if preferred else ""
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
                tick=tick, topic="prior_focus", scheduled=any(plan[k] == preferred for k in options)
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
        if (
            base.directive_id
            or base.payload.get("intent_source") == "social_pause"
            or world.get("pending_reply")
            or str(world.get("current_goal")).startswith("move:")
        ):
            return base
        peer = world.get("nearby_agent_id")
        key = (getattr(runtime_ctx, "run_id", None), invocation.agent_id)
        if self.brain.mode == "hybrid" and tick is not None:
            last = self.brain.last_decision.get(key, -6)
            if tick - last < 6:
                return base
            if tick % 6 and not (world.get("encounter_opportunity") or base.action_type == "talk"):
                return base
        choices = {"keep": f"沿用原定动作 {base.action_type}"}
        if "rest" in invocation.allowed_actions and base.action_type != "rest":
            choices["rest"] = "短暂休息"
        if peer and "talk" in invocation.allowed_actions:
            choices["talk"] = "与身边的人攀谈"
        if len(choices) == 1:
            return base
        if tick is not None:
            self.brain.last_decision[key] = tick
        offer = world.get("cafe_offer") or {}
        facts = {
            "地点": world.get("current_location_type"),
            "时段": world.get("time_period"),
            "小时": world.get("hour"),
            "日程": world.get("daily_schedule"),
            "有人在身边": bool(peer),
        }
        if offer.get("location_id") and offer["location_id"] == world.get("current_location_id"):
            facts.update({"咖啡价格分": offer.get("price"), "库存": offer.get("stock")})
        prompt = (
            f"你是小镇居民 {invocation.agent_id}。{json.dumps(facts, ensure_ascii=False)}。"
            f"根据计划和需要选择 {choices}，优先保持日常安排。只返回 JSON 对象，键 action 是选项英文键，"
            "仅 talk 另带 message 中文一句限六十字，不编造事实或承诺。"
        )

        def parse(answer):
            obj = json.loads(answer)
            if not isinstance(obj, dict) or obj.get("action") not in choices:
                return None
            action = obj["action"]
            if action == "keep":
                return base
            if action == "rest":
                return AgentDecisionResult(action_type="rest")
            if valid_reply(obj.get("message"), "<talk>"):
                return AgentDecisionResult(
                    action_type="talk", target_agent_id=peer, message=obj["message"]
                )

        decision = await self.brain.calls.complete(
            tick, "reactor", invocation.agent_id, prompt, parse
        )
        if decision is not None and decision != base:
            if decision.action_type != base.action_type:
                self.brain.action_changes.setdefault(tick, []).append(
                    (invocation.agent_id, decision.action_type)
                )
            self.brain.calls.record(
                tick=tick, topic="override", before=base.action_type, after=decision.action_type
            )
        return decision or base
