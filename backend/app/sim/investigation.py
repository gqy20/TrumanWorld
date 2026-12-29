"""Local evidence only. Inspect pre-movement facts before committing this tick."""

import asyncio
from datetime import timedelta
from uuid import uuid4
from app.infra.settings import get_settings
from app.sim.mental_state import read_needs
from app.store.repositories import RelationshipRepository
from sqlalchemy import select
from app.protocol.simulation import build_director_event_type
from app.scenario.runtime.fact_resolver import active_effect_location_ids
from app.sim.context import get_run_world_effects, get_run_world_time
from app.store.models import Agent, Event, Memory, SimulationRun, Location
from app.sim import play_social as social
from app.sim.play_plans import negotiate, request, CONFIRM
from app.sim.play import map_points, close_enough

ACTIONS = {"investigate", "ask", "talk", "share", "buy"} | social.ITEMS
FACTS = {
    "power_outage": ("power_outages", "现场停电", "灯光熄灭，设备没有供电。"),
    "shutdown": ("location_shutdowns", "地点封闭", "入口已经关闭，暂时无法通行。"),
}
FEEDBACK = {
    "away": "需要双方都在现场才能问话。",
    "shared": "已将线索告诉对方。",
    "known": "对方已经知道这条线索。",
    "invalid": "没有可分享的线索。",
    "listened": "刚才和一位居民聊了几句。",
    "none": "现场没有发现异常。",
    "quiet": "对方没有发现异常。",
    "withheld": "对方不愿透露更多情况。",
}


def present(person, location):
    return bool(
        person and location and person.current_location_id == location and not person.movement
    )


async def onsite(session, run_id, actor, peer=None):
    ids = [actor, peer] if peer else [actor]
    rows = await session.execute(
        select(
            Agent.id,
            Agent.current_location_id,
            Agent.home_location_id,
            Agent.profile,
            Agent.movement,
            Agent.status,
        ).where(Agent.run_id == run_id, Agent.id.in_(ids))
    )
    people = {a.id: a for a in rows}
    location = people[actor].current_location_id if actor in people else None
    if peer != actor and all(present(people.get(key), location) for key in ids):
        _, coords = await map_points(session, await session.get(SimulationRun, run_id))
        if close_enough(people[actor], coords, people.get(peer)):
            return location
    return None


async def evidence(session, run, location):
    effects = get_run_world_effects(run)
    for kind, (field, _, _) in FACTS.items():
        for effect in reversed(effects.get(field) or []):
            if location not in active_effect_location_ids(run.current_tick, [effect]):
                continue
            event_id = await session.scalar(
                select(Event.id)
                .where(
                    Event.run_id == run.id,
                    Event.event_type == build_director_event_type(kind),
                    Event.location_id == location,
                    Event.tick_no == effect["start_tick"],
                )
                .order_by(Event.id)
                .limit(1)
            )
            if event_id:
                return kind, event_id
    return None, None


def describe(code, heard):
    if code in FACTS:
        _, title, detail = FACTS[code]
        return ("居民转述，" if heard else "调查完成，发现") + title + "。" + detail
    return FEEDBACK.get(code, "")


def topic(text):
    for key, words in {
        "incident": ("停电", "电力", "异常", "灯", "封闭", "恢复", "线索", "真相", "关门"),
        "recall": ("记得", "刚才聊", "聊过", "约好", "约的", "约在", "几点见", "约定", "哪天见"),
        "drink": ("喝", "咖啡", "饮料", "奶茶", "红茶", "绿茶", "拿铁", "美式", "果汁"),
        "food": ("吃", "饿", "餐"),
        "job": ("工作", "职业", "上班"),
        "place": ("哪", "这里", "地方"),
        "greet": ("你好", "早", "嗨", "好久不见"),
    }.items():
        if any(word in text for word in words):
            return key
    return "chat"


async def owned_clue(session, run_id, actor, key):
    row = await session.scalar(
        select(Memory)
        .join(Event, Memory.source_event_id == Event.id)
        .where(
            Memory.id == key,
            Memory.run_id == run_id,
            Memory.agent_id == actor,
            Memory.memory_type == "play_inquiry",
            Event.run_id == run_id,
            Event.location_id == Memory.location_id,
        )
    )
    if row and row.metadata_json.get("finding") in FACTS:
        return row
    return None


def remember(session, run, actor, tick, loc, code, peer=None, source=None, reply="", subject=None):
    session.add(
        Memory(
            id=str(uuid4()),
            run_id=run.id,
            agent_id=actor,
            tick_no=tick,
            memory_type="play_inquiry",
            location_id=loc,
            related_agent_id=peer,
            source_event_id=source,
            memory_category="long_term" if source else "short_term",
            content=reply or describe(code, bool(peer)),
            metadata_json={"finding": code, "reply": reply, "topic": subject},
        )
    )


def satisfy(person, key, amount):
    status = dict(person.status or {})
    mental = dict(status.get("mental_state") or {})
    needs = read_needs(mental)
    needs[key] = min(1.0, needs[key] + amount)
    person.status = {**status, "mental_state": {**mental, "needs": needs}}


def purchase_feedback(session, run, controls, tick, agents):
    for person in agents:
        action = controls.get(person.id)
        if not action or action["action_type"] != "buy":
            continue
        paid = action.get("paid")
        if paid:
            satisfy(person, "physiological", 0.15)
        remember(
            session,
            run,
            person.id,
            tick,
            person.current_location_id,
            "sale" if paid else "unavailable",
            reply=f"已购买咖啡，支付 {paid / 100:.2f} 元。" if paid else "本次未成交，没有扣款。",
        )


TOPICS = {
    "greet": "问候",
    "job": "工作",
    "food": "饮食",
    "drink": "饮品",
    "place": "地点",
    "chat": "闲聊",
    "rain": "雨天",
    "walk": "散步",
    "music": "音乐",
    "visit": "咖啡邀约",
}


def recent_topics(state, actor, peer):
    labels = []
    for row in reversed(state.get("history", {}).get(actor, [])):
        text = row["text"]
        if (
            row["agent_id"] != peer
            or not text
            or text.startswith(("大家，", "大家,"))
            or text.rstrip("。！! ") in CONFIRM
        ):
            continue
        key = topic(text)
        if key in {"incident", "recall"}:
            continue
        key = request(text) or key
        if key == "chat":
            key = next(
                (k for k, w in (("rain", "雨"), ("walk", "散步"), ("music", "音乐")) if w in text),
                key,
            )
        label = TOPICS.get(key)
        if label:
            labels.append(label)
            if len(labels) == 4:
                break
    return list(reversed(labels))


def recall(run, state, actor, peer, text):
    if any(word in text for word in ("约", "咖啡", "几点", "见面", "时间", "哪天")):
        visit = next(
            (
                v
                for v in reversed(state.get("visits", []))
                if {v["actor"], v["peer"]} == {actor, peer}
            ),
            None,
        )
        if visit:
            if visit["status"] == "active":
                due = get_run_world_time(run) + timedelta(
                    minutes=(visit["due"] - run.current_tick) * run.tick_minutes
                )
                return (
                    "改约后，" if visit["moves"] else ""
                ) + f"我们约在{due.month}月{due.day}日下午三点，咖啡馆见。"
            return {"fulfilled": "我们已经在咖啡馆见过面了。", "missed": "那次我们没能碰面。"}.get(
                visit["status"], "那次约定取消了。"
            )
        offer = state.get("offers", {}).get(actor)
        if (
            offer
            and offer["peer"] == peer
            and offer["kind"] == "visit"
            and offer["expires"] >= run.current_tick
        ):
            return "明天下午三点喝咖啡的提议还没确认。"
        return "我们还没有确认咖啡馆的约定。"
    labels = recent_topics(state, actor, peer)
    return (
        "刚才我们聊过" + "、".join(dict.fromkeys(labels)) + "。"
        if labels
        else "我还不确定你指的是哪件事。"
    )


def valid_reply(reply, text):
    return (
        isinstance(reply, str)
        and 1 <= len(reply) <= 60
        and text.strip() not in reply
        and all("\u4e00" <= c <= "\u9fff" or c in "，。？！、… " for c in reply)
        and not any(
            w in reply
            for w in (
                "导演",
                "秘密",
                "停电",
                "已",
                "真相",
                "封闭",
                "记忆",
                "线索",
                "系统",
                "指令",
                "密码",
                "隐私",
            )
        )
    )


async def dialogue_action(text, topics=()):
    from app.cognition import town_ai

    session = town_ai.get()
    subject = topic(text)
    action = {"topic": subject}
    settings = get_settings()
    if (
        (
            session is None
            and (not settings.play_dialogue_llm_enabled or settings.agent_backend != "langgraph")
        )
        or subject in {"incident", "recall", "job", "place"}
        or request(text)
        or text.rstrip("。！! ") in CONFIRM
    ):
        return action
    try:
        if session is not None:
            reply = await session.dialogue(text, topics, valid_reply)
            if reply and valid_reply(reply, text):
                action["answer"] = reply
            return action
        from langsmith import tracing_context
        from app.cognition.langgraph.model_factory import build_langgraph_chat_model

        # Only explicit, opted-in input goes to the provider. Never trace the conversation.
        with tracing_context(enabled=False):
            model = build_langgraph_chat_model(settings)
            if model is None:
                return action
            options = {}
            if (
                settings.llm_provider == "anthropic"
                and settings.llm_model == "deepseek/deepseek-v4.1-flash"
            ):
                options["thinking"] = {"type": "disabled"}
            context = "双方最近聊过" + "、".join(topics) + "，自然承接相关话题。" if topics else ""
            result = await asyncio.wait_for(
                model.ainvoke(
                    [
                        (
                            "system",
                            context
                            + "你是散步的小镇居民。仅用一句自然中文接话，回应感受或提问，限60字。不要复述输入、透露隐私、声称已行动、编造经历、事实、人物或幕后原因。",
                        ),
                        ("human", text),
                    ],
                    max_tokens=120,
                    config={"callbacks": []},
                    **options,
                ),
                timeout=12,
            )
            reply = result.content
            if valid_reply(reply, text):
                action["answer"] = reply
    except Exception:
        pass  # Provider errors can contain private request data.
    return action


async def chat(session, run, peer, actor, loc, subject):
    previous = await session.scalar(
        select(Memory)
        .where(
            Memory.run_id == run.id,
            Memory.agent_id == peer,
            Memory.related_agent_id == actor,
            Memory.memory_type == "play_inquiry",
            Memory.tick_no <= run.current_tick,
        )
        .order_by(Memory.tick_no.desc())
        .limit(1)
    )
    place = await session.get(Location, loc)
    person = await session.get(Agent, peer)
    job = f"我做的是{person.occupation}。" if person.occupation else "工作上的事，下次再聊吧。"
    options = {
        "greet": ("你好呀！今天过得怎么样？", "嗨，今天想聊些什么？"),
        "drink": ("我喜欢手冲咖啡，你平时喜欢喝什么？", "我喝咖啡不加糖，你呢？"),
        "food": ("你想吃点什么？", "你有什么喜欢的吃食？"),
        "place": (f"我们在{place.name}。", f"这里是{place.name}，你想去哪儿？"),
        "job": (job, job + "你呢？"),
        "chat": ("我在听，你能再说说吗？", "这我还不太清楚，能说具体一点吗？"),
    }[subject]
    if subject == "drink":
        return options[1 if previous and previous.metadata_json.get("topic") == subject else 0]
    prefix = "又见面了。" if previous and previous.metadata_json.get("topic") == subject else ""
    return prefix + options[1 if prefix else 0]


async def follow_up(session, run, actor, peer, loc, clue_id):
    clue = await owned_clue(session, run.id, actor, clue_id)
    if not clue or clue.location_id != loc:
        return "invalid", None, "只能在原地点核实这条线索。"
    source = clue.source_event_id
    kind = clue.metadata_json["finding"]
    title = FACTS[kind][1]
    known = await session.scalar(
        select(Memory)
        .where(
            Memory.run_id == run.id,
            Memory.agent_id == peer,
            Memory.source_event_id == source,
            Memory.memory_type == "play_inquiry",
            Memory.tick_no <= run.current_tick,
        )
        .order_by(Memory.tick_no)
        .limit(1)
    )
    _, now = await evidence(session, run, loc)
    if not known and now != source:
        return "quiet", None, "那次的情况我不清楚。"
    previous = await session.scalar(
        select(Memory)
        .where(
            Memory.run_id == run.id,
            Memory.agent_id == actor,
            Memory.related_agent_id == peer,
            Memory.source_event_id == source,
            Memory.memory_type == "play_inquiry",
        )
        .order_by(Memory.tick_no.desc())
        .limit(1)
    )
    if previous and previous.metadata_json.get("finding") in ("origin", "review"):
        state = "现在还能看到同样的异常。" if now == source else "现在无法确认那次异常仍在持续。"
        return "review", source, state + "原因我也不清楚。"
    if known:
        origin = "听别人说过" if known.related_agent_id else "亲眼见过"
        return "origin", source, f"我在第{known.tick_no}步{origin}{title}。"
    return "origin", source, "我现在亲眼看到了" + title + "。"


async def record_inquiries(session, run, controls, new_tick):
    repo = RelationshipRepository(session)
    state = social.journal(run)
    for actor, action in controls.items():
        if not action:
            await social.greet(session, run, state, actor, controls, new_tick)
            continue
        if not action or action["action_type"] not in ACTIONS:
            continue
        kind = action["action_type"]
        peer = action.get("target_agent_id")
        loc = await onsite(session, run.id, actor, peer)
        if kind == "buy":
            action["counter"] = loc
            continue
        subject = action.get("topic")
        text = ""
        if kind == "talk":
            draft = state.get("drafts", {}).pop(actor, {})
            if draft.get("id") == action.get("draft"):
                text = draft.get("text", "")
        target = await session.get(Agent, peer) if peer and loc else None
        relation = await repo.get_pair(run.id, peer, actor) if loc and peer else None
        code, source, reply = "away", None, ""
        if not loc:
            peer = None
        elif kind in social.ITEMS:
            code = "item"
            reply = await social.item(session, run, state, actor, peer, loc, kind, new_tick)
        elif kind == "talk" and target.activity:
            code, reply = "busy", "我正忙着，稍后再聊吧。"
        elif (
            relation
            and relation.trust < social.DISCLOSURE_TRUST
            and (kind != "talk" or subject == "incident")
        ):
            code = "withheld"
        elif kind == "ask" and action.get("clue_id"):
            code, source, reply = await follow_up(session, run, actor, peer, loc, action["clue_id"])
        elif kind == "share":
            clue = await owned_clue(session, run.id, actor, action["clue_id"])
            code = "invalid"
            if clue:
                known = await session.scalar(
                    select(Memory.id).where(
                        Memory.run_id == run.id,
                        Memory.agent_id == peer,
                        Memory.memory_type == "play_inquiry",
                        Memory.source_event_id == clue.source_event_id,
                    )
                )
                code = "known" if known else "shared"
                if not known:
                    remember(
                        session,
                        run,
                        peer,
                        new_tick,
                        clue.location_id,
                        clue.metadata_json["finding"],
                        actor,
                        clue.source_event_id,
                    )
        elif kind == "talk" and subject == "recall":
            code, reply = "recall", recall(run, state, actor, peer, text)
        elif kind == "talk" and subject != "incident":
            reply = await negotiate(
                session, run, state, actor, peer, text, relation, controls, new_tick
            )
            code = "proposal" if reply else "chat"
            reply = (
                reply or action.get("answer") or await chat(session, run, peer, actor, loc, subject)
            )
            remember(session, run, peer, new_tick, loc, "listened", actor, subject=subject)
        else:
            code, source = await evidence(session, run, loc)
            if not code:
                prior = await session.scalar(
                    select(Memory)
                    .where(
                        Memory.run_id == run.id,
                        Memory.agent_id == (peer or actor),
                        Memory.memory_type == "play_inquiry",
                        Memory.location_id == loc,
                        Memory.source_event_id.is_not(None),
                        Memory.tick_no <= run.current_tick,
                    )
                    .order_by(Memory.tick_no.desc())
                    .limit(1)
                )
                code = "quiet" if peer else "none"
                if prior and prior.metadata_json.get("finding") in FACTS:
                    title = FACTS[prior.metadata_json["finding"]][1]
                    reply = (
                        ("之前听说过" if prior.related_agent_id else "之前见过")
                        + title
                        + "，现在现场没有发现异常。"
                    )
        if code in ("chat", "shared"):
            for a in (actor, peer):
                satisfy(await session.get(Agent, a), "belonging", 0.1)
            await social.contact(session, run, actor, peer, 0.01)
        if peer and not reply:
            reply = describe(code, True)
        remember(session, run, actor, new_tick, loc, code, peer, source, reply, subject)
        if target and kind in {"talk", "ask", "gift", "share"}:
            social.line(state, new_tick, actor, target, text, reply)
            if kind == "talk" and code == "chat" and text.startswith(("大家，", "大家,")):
                others = [
                    p
                    for p in await social.neighbors(session, run, actor)
                    if p.id != peer and p.id not in controls
                ]
                for person in others[:3]:
                    answer = await chat(session, run, person.id, actor, loc, subject)
                    social.line(state, new_tick, actor, person, "", answer)
                    remember(
                        session, run, person.id, new_tick, loc, "listened", actor, subject=subject
                    )
                    await social.contact(session, run, actor, person.id, 0.01)
    social.save(run, state)
    await session.flush()


async def findings(session, lease):
    if not lease.agent_id:
        return [], "", ""
    stmt = (
        select(Memory)
        .where(
            Memory.run_id == lease.run_id,
            Memory.agent_id == lease.agent_id,
            Memory.memory_type == "play_inquiry",
        )
        .order_by(Memory.tick_no.desc(), Memory.id)
    )
    latest = await session.scalar(stmt.limit(1))
    reply = latest.metadata_json.get("reply", "") if latest else ""
    feedback = (
        (reply or describe(latest.metadata_json.get("finding"), bool(latest.related_agent_id)))
        if latest
        else ""
    )
    rows = await session.scalars(
        stmt.where(
            Memory.source_event_id.is_not(None),
            Memory.metadata_json["finding"].as_string().in_(FACTS.keys()),
        ).limit(64)
    )
    clues = {}
    for row in rows:
        code = row.metadata_json.get("finding")
        if code not in FACTS:
            continue
        heard = bool(row.related_agent_id)
        _, title, detail = FACTS[code]
        clues[row.source_event_id, row.related_agent_id] = dict(
            id=row.id,
            title=("居民转述 · " if heard else "") + title,
            detail=detail,
            location_id=row.location_id,
            source="heard" if heard else "direct",
            tick=row.tick_no,
        )
    for (source, _), item in clues.items():
        item["related_ids"] = [
            other["id"] for (event, _), other in clues.items() if event == source and other != item
        ]
    return list(clues.values()), feedback, reply
