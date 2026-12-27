"""Confirmed player proposals and their consequences in the existing town transaction."""

import re
from math import ceil

from app.sim import town_org
from app.sim.context import get_run_world_time
from app.sim.play import close_enough, map_points
from app.sim.play_social import contact, journal, line, note, save
from app.sim.town_civic import cafe_closed

CONFIRM = {"确认", "确认借款", "确认合作", "确认赴约", "好", "好的", "同意", "没问题", "就这么定了"}
LABEL = {"loan": "借款", "cooperation": "合作", "visit": "赴约"}


def request(text):
    if text.startswith(("大家，", "大家,")):
        return None
    if any(s in text for s in ("疏远", "保持距离", "不想理", "别来找", "别烦")):
        return "distance"
    if any(s in text for s in ("价格", "太贵", "降价", "便宜点")):
        return "price"
    if "借" in text:
        return "loan"
    if "合作" in text or "合伙" in text:
        return "cooperation"
    if "咖啡" in text and any(
        s in text for s in ("明天", "明日", "约", "一起", "三点", "15点", "15:00")
    ):
        return "visit"
    return None


def amount(text):
    match = re.search(r"(\d+(?:\.\d{1,2})?|一|两|二|五|十|二十|五十)\s*(?:元|块)", text)
    if not match:
        return None
    if (
        match.start() and text[match.start() - 1] in "一二三四五六七八九十百千万亿零两.-负"
    ) or re.search(r"\d", text[match.end() :]):
        return 0
    value = match[1]
    if value[0].isdigit():
        whole, _, fraction = value.partition(".")
        return int(whole) * 100 + int(fraction.ljust(2, "0")) if len(value) < 8 else 0
    return {"一": 1, "两": 2, "二": 2, "五": 5, "十": 10, "二十": 20, "五十": 50}[value] * 100


async def negotiate(session, run, state, actor, peer, text, relation, controls, tick):
    text = text.rstrip("。！! ")
    key = None if text in CONFIRM else request(text)
    offers = state.setdefault("offers", {})
    offer = offers.get(actor)
    if offer and (offer["peer"] != peer or tick > offer["expires"]):
        offer = None
    if key == "distance":
        offers.pop(actor, None)
        for row in state.get("visits", []):
            if {row["actor"], row["peer"]} == {actor, peer}:
                row["status"] = "cancelled"
        await contact(session, run, actor, peer, -0.15)
        note(state, actor, peer, "保持距离")
        return "好，我会给你留些空间。"
    if text in {"取消", "算了", "不借了", "不去了", "拒绝"}:
        if not offer:
            return "没有需要取消的提议。"
        del offers[actor]
        note(state, actor, peer, "提议已取消")
        return "那就先取消。"
    if not key and text not in CONFIRM:
        return None
    town = (run.metadata_json or {}).get("town_society")
    if not town:
        return "这里暂时不能安排这件事。"
    if key:
        offers.pop(actor, None)
    if key == "price":
        state["price_feedback"] = tick
        note(state, actor, peer, "已反馈咖啡价格")
        return "我会把意见带给店里，调价还得看库存和经营情况。"
    if (
        peer in controls
        or (relation and relation.trust < 0)
        or state.get("notes", {}).get(actor, {}).get(peer) == "保持距离"
    ):
        return "我暂时不能答应。"
    if not key:
        if not offer:
            return "现在没有待确认的提议。"
        kind = offer["kind"]
        if text not in {"确认", "确认" + LABEL[kind]} and (
            kind != "visit" or text.startswith("确认")
        ):
            return "请明确回复“确认" + LABEL[kind] + "”。"
        del offers[actor]
        if kind == "visit":
            visits = state.setdefault("visits", [])
            if any(
                {actor, peer} & {v["actor"], v["peer"]} and v["status"] == "active" for v in visits
            ):
                return "这个时间已有约定，无法再安排。"
            visits[:] = [v for v in visits if v["status"] == "active"]
            visits.append(
                dict(
                    actor=actor,
                    peer=peer,
                    due=offer["due"],
                    location=town["businesses"][0]["location_id"],
                    status="active",
                    moves=0,
                )
            )
            note(state, actor, peer, "已约明天15点喝咖啡")
            return "约好了，明天下午三点咖啡馆见。"
        state.setdefault("confirmed", {})[actor] = offer
        return "收到确认，等账本核实。"
    if key == "visit":
        now = get_run_world_time(run)
        due = run.current_tick + ceil(
            (1440 + 15 * 60 - now.hour * 60 - now.minute) / run.tick_minutes
        )
        reply = "明天下午三点在咖啡馆见，好吗？请回复确认赴约。"
        terms = dict(due=due)
    else:
        cents = amount(text)
        if (cents is None and any(c.isdigit() or c in "百千万亿零" for c in text)) or cents == 0:
            return "请写清金额，例如十元。"
        cents = cents if cents is not None else (1000 if key == "loan" else 100)
        if cents > 5000:
            return "金额太大，我不能答应。"
        if key == "loan" and any(w in text for w in ("借给你", "借你", "借我钱给")):
            return "目前只能向我申请借款。"
        terms = dict(amount=cents)
        fee = ceil(cents / 10) / 100
        reply = (
            f"我借给你{cents / 100:.2f}元，一天后归还"
            if key == "loan"
            else f"加入互助组，我先出{cents / 100:.2f}元，你一天后等额出资"
        )
        reply += f"，违约补偿{fee:.2f}元。请回复确认{LABEL[key]}。"
    offers[actor] = dict(
        peer=peer, kind=key, expires=tick + max(2, ceil(60 / run.tick_minutes)), **terms
    )
    note(state, actor, peer, LABEL[key] + "待确认")
    return reply


def plan_visits(run, world):
    state = (run.metadata_json or {}).get("play", {})
    for v in state.get("visits", []):
        remaining = (v["due"] - run.current_tick) * run.tick_minutes
        if v["status"] != "active" or remaining > max(30, run.tick_minutes) or remaining < -60:
            continue
        for actor in (v["actor"], v["peer"]):
            person = world.agents.get(actor)
            if (
                person
                and actor not in world.player_controls
                and not person.activity
                and not person.movement
            ):
                world.play_visits[actor] = v["location"]


async def settle(ctx, blocked):
    private = (ctx.run.metadata_json or {}).get("play", {})
    if not any(private.get(k) for k in ("confirmed", "visits", "deals", "price_feedback")):
        return
    state = journal(ctx.run)
    agents = {p.id: p for p in ctx.agents}

    def report(actor, peer, message):
        note(state, actor, peer, message)
        line(state, ctx.tick, actor, agents[peer], "", message)

    if state.pop("price_feedback", None):
        ctx.business["feedback_until"] = ctx.tick + ceil(360 / ctx.run.tick_minutes)
    for actor, offer in state.pop("confirmed", {}).items():
        peer = offer["peer"]
        amount = offer["amount"]
        kind = offer["kind"]
        occupied = any(
            d["to_id"] == actor
            and d["kind"] in {"loan", "cooperation"}
            and d["status"] in {"active", "proposed", "breached"}
            for d in ctx.state["contracts"]
        )
        if (
            occupied
            or peer in ctx.world.player_controls
            or ctx.residents[peer]["cash"] < amount + ctx.business["price"]
            or (kind == "cooperation" and ctx.residents[actor]["cash"] < amount)
        ):
            report(actor, peer, "未能签约，已有未结契约或可用余额不足。")
            continue
        org = None
        if kind == "cooperation":
            org = town_org.found(ctx, peer)["id"]
            town_org.join(ctx, org, actor)
        deal = town_org.propose(
            ctx, peer, actor, amount, ctx.tick + ceil(1440 / ctx.run.tick_minutes), org_id=org
        )
        await town_org.respond(ctx, deal["id"], actor, True)
        if deal["status"] == "active":
            state.setdefault("deals", []).append(deal["id"])
            report(
                actor,
                peer,
                LABEL[kind] + f"已生效，到账{amount / 100:.2f}元" + ("（互助组）" if org else "。"),
            )
        else:
            report(actor, peer, "签约失败。")
    for key in state.get("deals", [])[:]:
        deal = next(d for d in ctx.state["contracts"] if d["id"] == key)
        if deal["status"] != "active":
            report(
                deal["to_id"],
                deal["from_id"],
                LABEL[deal["kind"]]
                + (
                    "已履行"
                    if deal["status"] == "fulfilled"
                    else "已补偿"
                    if deal["status"] == "compensated"
                    else "违约"
                ),
            )
            state["deals"].remove(key)
    for v in state.get("visits", []):
        if v["status"] != "active" or ctx.tick < v["due"]:
            continue
        a, b, loc = v["actor"], v["peer"], v["location"]
        if loc in blocked or cafe_closed(ctx.world, loc):
            if v["moves"] == 0:
                v["moves"] = 1
                v["due"] += ceil(1440 / ctx.run.tick_minutes)
                report(a, b, "咖啡馆暂时无法使用，改约次日下午三点。")
                continue
            v["status"] = "failed"
            report(a, b, "改约后仍无法见面，本次约定取消。")
            continue
        _, coords = await map_points(ctx.session, ctx.run)
        if agents[a].current_location_id == loc and close_enough(agents[a], coords, agents[b]):
            v["status"] = "fulfilled"
            await contact(ctx.session, ctx.run, a, b, 0.08)
            report(a, b, "如约在咖啡馆见面了。")
        elif (ctx.tick - v["due"]) * ctx.run.tick_minutes >= 60:
            v["status"] = "missed"
            report(a, b, "等了一小时，没能见面。")
        elif not v.get("reminded"):
            report(a, b, "约定时间到了，记得来咖啡馆。")
            v["reminded"] = True
    save(ctx.run, state)
