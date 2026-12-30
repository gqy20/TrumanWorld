"""Offline social benchmarks. Never serialize frames, memory contents or checkpoint rows."""

import argparse
import asyncio
import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from scripts.outing_replay import BRANCHES, prepare, replay
from scripts.social_matrix import database
from scripts.social_week import offline_settings, start_town
from scripts.town_cases import late_hours, reunion


async def caches(db, key, pair):
    from app.agent.memory_cache import MemoryCache
    from app.sim.agent_snapshot_builder import build_agent_memory_cache
    from app.store.models import Agent

    people = [await db.get(Agent, owner) for owner in pair]
    data = await build_agent_memory_cache(session=db, run_id=key, agents=people)
    return {owner: MemoryCache(data[owner]) for owner in pair}


async def morning(db, key, pair, plaza):
    """Probe the actual decision cache before any branch can affect recall."""
    from datetime import timedelta

    from app.sim.shared_topics import exchanges
    from app.sim.social import CONFIRM, TOMORROW, outing
    from app.store.models import Event, Memory

    events = list(
        await db.scalars(
            select(Event)
            .where(
                Event.run_id == key,
                Event.event_type == "speech",
                Event.visibility == "public",
                Event.actor_agent_id.in_(pair),
                Event.target_agent_id.in_(pair),
            )
            .order_by(Event.tick_no, Event.id)
        )
    )
    invite, confirmation = [e for e in events if e.payload.get("outing_id")]
    if not (
        invite.payload["message"] == TOMORROW
        and confirmation.payload["message"] == CONFIRM
        and invite.id == invite.payload["outing_id"] == confirmation.payload["outing_id"]
        and invite.actor_agent_id == confirmation.target_agent_id
        and invite.target_agent_id == confirmation.actor_agent_id
        and invite.tick_no < confirmation.tick_no
    ):
        raise ValueError("Expected a public invitation and reply")
    _, topic = exchanges(events)[tuple(sorted(pair))]
    due = (confirmation.world_time.date() + timedelta(days=1)).isoformat()
    cache = await caches(db, key, pair)
    remembered = plans = topics = 0
    for owner, peer in zip(pair, reversed(pair), strict=True):
        plan = outing(cache[owner].growth)
        plans += int(
            plan is not None
            and plan["due"] == due
            and plan["source_event_id"] == confirmation.id
            and plan["related_agent_id"] == peer
            and plan["location_id"] == plaza
            and plan["outing_id"] == invite.id
            and plan["state"] == "open"
        )
        topics += int(cache[owner].shared_topics(due).get(peer, {}).get("topic") == topic)
        heard = invite if invite.target_agent_id == owner else confirmation
        evidence = set(
            await db.scalars(
                select(Memory.id).where(
                    Memory.run_id == key,
                    Memory.agent_id == owner,
                    Memory.source_event_id == heard.id,
                )
            )
        )
        remembered += int(
            any(
                row.get("id") in evidence and row.get("perspective") == "heard"
                for row in cache[owner].recall(person_id=peer)
            )
        )
    return dict(
        residents=len(pair),
        heard_recalled=remembered,
        plans=plans,
        shared_topics=topics,
        invitation_tick=invite.tick_no,
        confirmation_tick=confirmation.tick_no,
    )


async def branch_result(engine, fixture, label, duration):
    from app.experiments.contacts import Contacts
    from app.store.models import LlmCall

    frames, pair, moves, tick, blocked = await replay(engine, fixture, label, duration, None)
    key = frames[0]["run"]["id"]
    contacts = Contacts()
    for frame in frames:
        contacts.observe(frame)
    (meeting,) = [
        e
        for e in frames[-1]["recent_events"]
        if e["tick_no"] == tick
        and e["event_type"] == "speech"
        and e["payload"].get("outing_id")
        and {e["actor_agent_id"], e["target_agent_id"]} == set(pair)
    ]
    venue = meeting["location_id"]
    site = venue.removeprefix(key + "-")
    if site not in ("plaza", "cafe"):
        raise ValueError("Unexpected meeting site")
    async with AsyncSession(engine) as db:
        if await db.scalar(select(LlmCall.id).limit(1)):
            raise ValueError("Unexpected model receipt in offline world")
        cache = await caches(db, key, pair)
        recalled = 0
        for owner, peer in zip(pair, reversed(pair), strict=True):
            last = cache[owner].last_outing
            if (
                last
                and last["related_agent_id"] == peer
                and last["location_id"] == venue
                and last["tick_no"] == tick
                and last["due"] == frames[-1]["world_time"][:10]
            ):
                recalled += 1
    return dict(
        outage_ticks=duration,
        blocked_frames=len(blocked),
        departure_tick=max(d for d, _ in moves),
        arrival_tick=max(a for _, a in moves),
        meeting_tick=tick,
        site=site,
        fulfilled_recalled=recalled,
        **contacts.summary(),
    )


async def provenance(db):
    """Controlled evidence inputs in a separate world, never attributed to free decisions."""
    from app.sim.memory_persistence import MemoryPersistence
    from app.sim.social import VERIFY, WORK_ACCOUNT, WORK_RELAY
    from app.store.models import Event, Relationship

    run, _, places = await start_town(db, 73)
    key, site = run.id, places["office"]
    people = [key + "-" + role for role in ("bob", "friend", "spouse", "truman", "alice")]
    a, b, c, d, listener = people
    for hearer, speaker, trust in [(b, a, 0.9), (c, a, 0.1), (c, b, 0.9), (d, b, 0.9)]:
        relation = await db.scalar(
            select(Relationship).where(
                Relationship.run_id == key,
                Relationship.agent_id == hearer,
                Relationship.other_agent_id == speaker,
            )
        )
        if not relation:
            relation = Relationship(
                id=hearer + ":" + speaker, run_id=key, agent_id=hearer, other_agent_id=speaker
            )
            db.add(relation)
        relation.trust = trust

    async def record(tick, actor, target=None, message=None):
        event = Event(
            id=f"evidence-{tick}",
            run_id=key,
            tick_no=tick,
            location_id=site,
            event_type="speech" if target else "work",
            visibility="public",
            actor_agent_id=actor,
            target_agent_id=target,
            payload={"message": message} if message else {},
        )
        db.add(event)
        await db.flush()
        await MemoryPersistence(db).persist_tick_memories(key, [event])
        await db.flush()
        return event

    await record(1, a)
    direct = (await caches(db, key, [a]))[a].work_tip(site, b) == WORK_ACCOUNT
    source = await record(2, a, b, WORK_ACCOUNT)
    await record(3, a, c, WORK_ACCOUNT)
    before = await caches(db, key, [b, c])
    await record(4, b, c, WORK_RELAY)
    await record(5, b, d, WORK_RELAY)
    after = await caches(db, key, [c, d])
    source.visibility = "private"
    await db.flush()
    revoked = await caches(db, key, [b, d])
    return dict(
        firsthand=direct,
        relay=before[b].work_tip(site, listener) == WORK_RELAY,
        no_echo=before[b].work_tip(site, a) is None,
        same_source_not_amplified=before[c].work_tip(site, listener) == VERIFY
        and after[c].work_tip(site, listener) == VERIFY,
        revocation_propagates=after[d].work_tip(site, listener) == WORK_RELAY
        and all(cache.work_tip(site, listener) is None for cache in revoked.values()),
    )


async def benchmark():
    from app.store.models import SimulationRun

    if not __debug__:
        raise RuntimeError("Replay checks require Python assertions")
    engine = await database()
    try:
        fixture = await prepare(engine, autonomous=True)
        checkpoint, pair, places = fixture
        async with AsyncSession(engine) as db:
            source = checkpoint.read()[SimulationRun.__tablename__][0]
            memory = await morning(db, source["id"], pair, places["plaza"])
        branches = {
            name: await branch_result(engine, fixture, name, duration)
            for name, duration in BRANCHES
        }
        control = branches["control"]
        for row in branches.values():
            row["delay_minutes"] = (row["meeting_tick"] - control["meeting_tick"]) * source[
                "tick_minutes"
            ]
        async with AsyncSession(engine, expire_on_commit=False) as db:
            knowledge = await provenance(db)

        hours, staffing = await late_hours(engine)
        return dict(
            reunion=await reunion(engine),
            late_hours=hours,
            staffing=staffing,
            knowledge=knowledge,
            seed=source["world_seed"],
            tick_minutes=source["tick_minutes"],
            fork_tick=source["current_tick"],
            mode="offline",
            invitation="autonomous",
            morning=memory,
            branches=branches,
        )
    finally:
        await engine.dispose()


def show(report):
    print("离线固定场景  |  赴约时间相对正常场景的变化")
    for key, label in (("control", "正常供电"), ("outage", "持续停电"), ("recovery", "短暂停电")):
        row = report["branches"][key]
        print(f"  {label}  {row['site']:<8} {row['delay_minutes']:+3} 分钟")
    checks = report["knowledge"]
    print(f"\n信息来源检查  {sum(checks.values())}/{len(checks)} 通过")
    print("\n次日重逢  |  同一对居民，同一地点")
    for key, label in (
        ("blind", "关闭话题记忆"),
        ("no_follow_up", "关闭第三句  "),
        ("recall", "两项都启用  "),
    ):
        row = report["reunion"][key]
        outcome = "提起旧话题" if row["revisited"] else "开启新话题"
        print(f"  {label}  {row['turns']} 句  {outcome}  双向信任合计变化 {row['trust_delta']:+g}")
    staff = report["staffing"]
    print(f"\n次日自然排班  |  21 点普通店员到岗 {staff['working']} 人，领薪 {staff['paid']} 人")
    print("\n提前一小时打烊  |  每格一票  + 赞成  - 反对  . 弃权")
    for key, label in (("quiet", "两晚无成交"), ("late_customer", "晚间一笔单")):
        row = report["late_hours"][key]
        yes, no, abstain = row["support"], row["oppose"], row["abstain"]
        bar = "+" * yes + "-" * no + "." * abstain
        print(
            f"  {label}  {bar}  {yes:2}/{no:2}/{abstain:2}  {row['closing_hour']}:00 打烊"
            f"  下一次 21:00 成交 {row['served_at_21']} 笔"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--view", action="store_true", help="Display the results as a text chart")
    args = parser.parse_args()
    offline_settings()
    report = asyncio.run(benchmark())
    if args.view:
        show(report)
    else:
        print(json.dumps(report, indent=2, allow_nan=False))
