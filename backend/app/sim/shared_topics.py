"""A follow-up needs yesterday's public two-person exchange and the same two people."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from app.sim.growth import latest_growth
from app.store.models import AgentGrowth, Event

# Only this vocabulary may cross from an old utterance into a new model request.
QUESTIONS = {
    "咖啡": "昨天聊起咖啡，你更喜欢什么口味？",
    "喷泉": "昨天提到喷泉，你喜欢什么时候去看？",
    "散步": "昨天说起散步，你平时爱走哪条路？",
    "海边": "昨天聊起海边，你喜欢听浪声吗？",
    "晚饭": "昨天说到晚饭，你拿手的菜是什么？",
    "工作": "昨天聊到工作，哪部分让你最有成就感？",
    "天气": "昨天说到天气，你最喜欢哪种天气？",
    "广场": "昨天提到广场，你觉得那里还缺什么？",
}


ANSWERS = {
    QUESTIONS["咖啡"]: "我喜欢烘得浅一点的，带点果香就好。",
    QUESTIONS["喷泉"]: "我喜欢傍晚去，光落在水面上特别好看。",
    QUESTIONS["散步"]: "我喜欢沿着有树荫的那条路慢慢走。",
    QUESTIONS["海边"]: "喜欢，听着浪声就想多坐一会儿。",
    QUESTIONS["晚饭"]: "我拿手的是煎蛋，喜欢把边煎得脆脆的。",
    QUESTIONS["工作"]: "最开心的是把一件棘手的事理顺。",
    QUESTIONS["天气"]: "我最喜欢有点风的晴天。",
    QUESTIONS["广场"]: "我觉得要是多几张长椅就好了。",
}

# Acknowledgements close a known exchange. Never echo arbitrary player or model text.
FOLLOW_UP = {
    ANSWERS[QUESTIONS["咖啡"]]: "我也偏爱果香，下回留意一下浅烘的豆子。",
    ANSWERS[QUESTIONS["喷泉"]]: "那我傍晚去看看水面上的光。",
    ANSWERS[QUESTIONS["散步"]]: "树荫下确实凉快，午后走那边正好。",
    ANSWERS[QUESTIONS["海边"]]: "我也喜欢，听着浪声很容易忘了时间。",
    ANSWERS[QUESTIONS["晚饭"]]: "我喜欢蛋黄嫩一点，边上也要脆。",
    ANSWERS[QUESTIONS["工作"]]: "我懂，想通的那一刻特别痛快。",
    ANSWERS[QUESTIONS["天气"]]: "小风天正好晒晒衣服。",
    ANSWERS[QUESTIONS["广场"]]: "我也觉得，尤其是树下缺几个座位。",
    "我想先看看价格。": "好，先看看菜单再决定。",
    "我想找个空位歇一会儿。": "好，你先坐，我在附近转转。",
    "我还在挑，得看预算。": "慢慢挑，多比两家也好。",
}


def shared_pair(event):
    actor, peer = event.actor_agent_id, event.target_agent_id
    data = event.payload or {}
    if (
        event.event_type == "speech"
        and event.visibility == "public"
        and actor
        and peer
        and actor != peer
        and isinstance(data.get("conversation_id"), str)
        and data["conversation_id"]
        and data.get("participant_ids") in ([actor, peer], [peer, actor])
        and isinstance(data.get("message"), str)
    ):
        return tuple(sorted((actor, peer)))


def exchanges(events):
    """Keep one topical source per pair, never chain yesterday's recap into tomorrow."""
    chats = {}
    for event in events:
        pair = shared_pair(event)
        if not pair:
            continue
        speakers, mentions = chats.setdefault((pair, event.payload["conversation_id"]), (set(), []))
        speakers.add(event.actor_agent_id)
        message = event.payload["message"]
        if "昨天" not in message and event.payload.get("intent_source") != "direct_reply":
            topic = next((word for word in QUESTIONS if word in message), None)
            if topic:
                mentions.append((event, topic))
    selected = {}
    for (pair, _), (speakers, mentions) in chats.items():
        if len(speakers) != 2 or not mentions:
            continue
        source, topic = mentions[-1]
        if pair not in selected or selected[pair][0].tick_no < source.tick_no:
            selected[pair] = source, topic
    return selected


async def remember_topics(session, run_id, now, tick):
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday = midnight - timedelta(days=1)
    rows = await session.scalars(
        select(Event)
        .where(
            Event.run_id == run_id,
            Event.event_type == "speech",
            Event.visibility == "public",
            Event.world_time >= yesterday,
            Event.world_time < midnight,
        )
        .order_by(Event.tick_no, Event.id)
    )
    for pair, (event, topic) in exchanges(rows).items():
        for owner, peer in zip(pair, reversed(pair), strict=True):
            session.add(
                AgentGrowth(
                    id=str(uuid4()),
                    run_id=run_id,
                    agent_id=owner,
                    tick_no=tick,
                    kind="shared_topic",
                    topic=peer,
                    source_event_id=event.id,
                    details=dict(
                        state="remembered",
                        day=now.date().isoformat(),
                        content=topic,
                        location_id=event.location_id,
                        related_agent_id=peer,
                    ),
                )
            )


async def consume_topic(session, event):
    pair = shared_pair(event)
    if not pair or not event.world_time:
        return
    message = event.payload["message"]
    if "昨天" not in message:
        return
    history = await latest_growth(session, event.run_id, list(pair))
    for owner, peer in zip(pair, reversed(pair), strict=True):
        for row in history.get(owner, []):
            if (
                row["kind"] == "shared_topic"
                and row["topic"] == peer
                and row["day"] == event.world_time.date().isoformat()
                and row["state"] == "remembered"
                and row["content"] in message
                and row["tick_no"] < event.tick_no
            ):
                session.add(
                    AgentGrowth(
                        id=str(uuid4()),
                        run_id=event.run_id,
                        agent_id=owner,
                        tick_no=event.tick_no,
                        kind=row["kind"],
                        topic=peer,
                        previous_id=row["id"],
                        source_event_id=event.id,
                        details=dict(
                            state="resolved",
                            day=row["day"],
                            content=row["content"],
                            related_agent_id=peer,
                        ),
                    )
                )
