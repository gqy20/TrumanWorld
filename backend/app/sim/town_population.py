"""Regular residents use a reproducible rota and the same resolver as core agents."""

from datetime import datetime

from app.agent.social_policy import policy
from app.sim.action_resolver import ActionIntent
from app.sim.shared_topics import ANSWERS, FOLLOW_UP, QUESTIONS
from app.sim.social import GOODBYE
from app.sim.town_civic import cafe_closed
from app.store.models import Agent

NAMES = [
    "David",
    "Emma",
    "Leo",
    "Nina",
    "Owen",
    "Iris",
    "Sam",
    "Lily",
    "Max",
    "Zoe",
    "Adam",
    "Ruby",
    "Ian",
    "Mia",
    "Noah",
    "Eva",
    "Luis",
    "Jade",
    "Jack",
    "Rosa",
    "Ben",
    "Amy",
    "Eric",
    "Lucy",
]
LOOKS = ("bob", "alice", "friend", "neighbor", "truman", "spouse")


def populate(run, agents, locations):
    today = datetime.fromisoformat(run.metadata_json["world_start_time"]).date()
    for i, name in enumerate(NAMES[: run.metadata_json["ordinary_residents"]]):
        key = f"resident-{i + 1:02d}"
        home = locations["apartment" if i % 2 else "bachelor-apt"]
        # Each apartment building represents multiple households.
        home.capacity += 1
        job = "cafe" if i in (0, 13) else "office" if i % 4 in (1, 2) else None
        profile = dict(
            agent_config_id=key,
            tier="ordinary",
            home_room=str(201 + i // 4),  # Two flatmates per unit, buildings alternate.
            number=i,
            appearance=LOOKS[i % len(LOOKS)],
            world_role="resident",
            workplace_location_id=locations[job].id if job else None,
            cafe=locations["cafe"].id,
            plaza=locations["plaza"].id,
            shop=locations["mall"].id,
        )
        agents[key] = Agent(
            id=f"{run.id}-{key}",
            run_id=run.id,
            name=name,
            occupation={"cafe": "咖啡店员", "office": "港务职员", None: "自由职业者"}[job],
            home_location_id=home.id,
            current_location_id=home.id,
            current_goal="rest",
            personality={},
            profile=profile,
            status={"energy": 90},
            current_plan=daily_plan(profile, today),
        )


def assign_closing_shift(ctx):
    """Move the later regular shift, without adding a second shift or hiring a worker."""
    from app.sim.town import employment

    review = ctx.state.get("hours_review")
    if not review:
        return
    shop = ctx.business
    old = shop.pop("closing_shift", None)
    today = ctx.world.current_time.date()
    for agent in ctx.agents:
        profile = agent.profile or {}
        if (
            profile.get("tier") != "ordinary"
            or profile.get("workplace_location_id") != shop["location_id"]
            or rota(profile, today)[0] != 11
        ):
            continue
        if shop["closing_hour"] > review["base"] and employment(ctx, shop["id"], agent.id):
            shop["closing_shift"] = dict(day=today.isoformat(), number=profile["number"])
        if old or "closing_shift" in shop:
            agent.current_plan = daily_plan(profile, today, shop)
        break


def rota(profile, today, shop=None):
    i = profile["number"]
    start = 7 + (i % 3) * 4
    coffee = (12 if start == 7 else 8 if start == 11 else 13) + (i + today.toordinal()) % 2
    leisure = "plaza" if (i + today.toordinal()) % 3 else "shop"
    shift = (shop or {}).get("closing_shift")
    if shift and shift["day"] == today.isoformat() and shift["number"] == i:
        return shop["closing_hour"] - 4, coffee, leisure, 0
    return start, coffee, leisure, 5 * ((i * 7 + today.toordinal()) % 6)


def daily_plan(profile, today, shop=None):
    start, coffee, leisure, offset = rota(profile, today, shop)
    shift = (
        f"{start:02}:{offset:02}–{start + 4:02}:{offset:02} 上班"
        if profile["workplace_location_id"]
        else "自由安排"
    )
    if profile["workplace_location_id"] != profile["cafe"]:
        shift += f"，{coffee:02}:{offset:02} 考虑喝咖啡"
    if start >= 17:
        return dict(morning="在家休息", daytime="晚班前休息", evening=shift + "，随后回家")
    return dict(
        morning="在家休息，按班表出门",
        daytime=shift,
        evening=("广场散步" if leisure == "plaza" else "逛商场") + "，随后回家",
    )


def routine(world, agent_id, profile, home, *, recent_events=(), memory=None, relationships=None):
    actor = world.agents[agent_id]
    now = world.current_time
    start, coffee, leisure, offset = rota(profile, now.date(), world.town_business)
    # Round down to the simulation step, so coarse replays do not lose the first hour.
    minute = now.hour * 60 + now.minute - offset // world.tick_minutes * world.tick_minutes
    hour = minute // 60
    job = profile["workplace_location_id"]
    i = profile["number"]
    shop = world.town_business
    target = home
    if job and start <= hour < start + 4:
        target = job
    elif (
        coffee <= hour < coffee + 2
        and shop
        and job != profile["cafe"]
        and not cafe_closed(world, profile["cafe"])
        and world.economic_balances.get(agent_id, 0) >= shop["price"] + 60
        and shop["price"] <= 150 + 30 * (i % 3)
    ):
        target = profile["cafe"]
    elif 17 + i % 3 <= hour < 20 + i % 2 or (not job and 9 <= hour < 12):
        target = profile[leisure]
    if target != actor.location_id:
        place = world.locations[target]
        if len(place.occupants) < place.capacity:
            return ActionIntent(agent_id, "move", target_location_id=target)
        return ActionIntent(agent_id, "rest")
    if target == job:
        return ActionIntent(agent_id, "work")
    for chat in world.active_conversations.values():
        if agent_id not in chat.participant_ids or chat.location_id != target:
            continue
        speaker = world.agents.get(chat.active_speaker_id)
        if (
            speaker
            and speaker.id != agent_id
            and speaker.id in chat.participant_ids
            and speaker.location_id == target
            and speaker.room_id == actor.room_id
            and not speaker.movement
            and chat.phase != "closing"
            and chat.last_message_summary != GOODBYE
            and chat.turn_count <= 2
            and chat.repeat_count <= 1
        ):
            topic = chat.last_message_summary or ""
            if chat.turn_count == 2:
                if (
                    not policy.get().follow_up
                    or len(chat.participant_ids) != 2
                    or topic not in FOLLOW_UP
                ):
                    return ActionIntent(agent_id, "rest")
                return ActionIntent(
                    agent_id,
                    "talk",
                    target_agent_id=speaker.id,
                    payload={"message": FOLLOW_UP[topic], "intent_source": "direct_reply"},
                )
            if topic in ANSWERS and len(chat.participant_ids) == 2:
                return ActionIntent(
                    agent_id,
                    "talk",
                    target_agent_id=speaker.id,
                    payload={"message": ANSWERS[topic], "intent_source": "direct_reply"},
                )
            if "咖啡" in topic:
                reply = (
                    "我想先看看价格。"
                    if world.economic_balances.get(agent_id, 0) > 0
                    else "今天先不买了。"
                )
            elif "广场" in topic:
                reply = "我想找个空位歇一会儿。"
            elif "买" in topic:
                reply = "我还在挑，得看预算。"
            else:
                reply = GOODBYE
            payload = {"message": reply}
            if len(chat.participant_ids) == 2 and reply != GOODBYE:
                payload["intent_source"] = "direct_reply"
            return ActionIntent(agent_id, "talk", target_agent_id=speaker.id, payload=payload)
        return ActionIntent(agent_id, "rest")
    if recent_events:
        from app.sim.runtime_context_utils import extract_pending_reply

        pending = extract_pending_reply(
            recent_events=recent_events, self_agent_id=agent_id, current_tick=world.current_tick
        )
        if pending and pending["message"] in ANSWERS:
            peer = world.agents.get(pending["from_agent_id"])
            if (
                peer
                and peer.id != agent_id
                and peer.location_id == target
                and peer.room_id == actor.room_id
                and not peer.movement
                and not (peer.activity and peer.activity.is_active)
                and not any(
                    peer.id in c.participant_ids for c in world.active_conversations.values()
                )
            ):
                return ActionIntent(
                    agent_id,
                    "talk",
                    target_agent_id=peer.id,
                    payload={
                        "message": ANSWERS[pending["message"]],
                        "intent_source": "direct_reply",
                    },
                )
    if target in (profile["plaza"], profile["shop"]) and minute % 60 < world.tick_minutes:
        busy = {p for chat in world.active_conversations.values() for p in chat.participant_ids}
        peers = sorted(
            a.id
            for a in world.agents.values()
            if a.location_id == target
            and a.room_id == actor.room_id
            and not a.movement
            and not (a.activity and a.activity.is_active)
            and a.id not in busy
        )
        if agent_id in peers:
            if memory and policy.get().ordinary_topics:
                topics = memory.shared_topics(now.date().isoformat())
                candidates = [p for p in peers if p != agent_id and p in topics]
                if candidates:
                    partner = max(
                        candidates, key=lambda p: (relationships or {}).get(p, {}).get("trust", 0)
                    )
                    question = QUESTIONS[topics[partner]["topic"]]
                    return ActionIntent(
                        agent_id,
                        "talk",
                        target_agent_id=partner,
                        payload={"message": question, "intent_source": "shared_topic"},
                    )
            pos = peers.index(agent_id)
            if pos % 2 == 0 and pos + 1 < len(peers):
                lines = (
                    ("散步后一起喝杯咖啡吗？", "要不要在广场坐一会儿？", "今天广场上挺热闹的。")
                    if leisure == "plaza"
                    else ("今天买到需要的东西了吗？", "这边逛完去广场吗？", "今天打算买些什么？")
                )
                line = lines[(i + now.hour + now.day) % len(lines)]
                return ActionIntent(
                    agent_id, "talk", target_agent_id=peers[pos + 1], payload={"message": line}
                )
    return ActionIntent(agent_id, "rest")
