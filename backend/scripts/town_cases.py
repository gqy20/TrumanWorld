"""Controlled social and civic comparisons on private, in-memory town branches."""

from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta
from itertools import pairwise

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from scripts.social_week import START, start_town


async def reunion(engine):
    """Hold both encounters fixed, disable one social rule at a time."""
    from app.agent.social_policy import policy
    from app.experiments.checkpoint import capture
    from app.experiments.replay import run_trial
    from app.sim.action_resolver import ActionIntent
    from app.sim.shared_topics import ANSWERS, FOLLOW_UP, QUESTIONS
    from app.sim.town_population import rota
    from app.store.models import Agent, Event, Relationship, SimulationRun

    async def trust(db, run_id, members):
        values = await db.scalars(
            select(Relationship.trust).where(
                Relationship.run_id == run_id,
                Relationship.agent_id.in_(members),
                Relationship.other_agent_id.in_(members),
            )
        )
        return sum(values)

    async with AsyncSession(engine, expire_on_commit=False) as db:
        run, service, places = await start_town(db, 83, tick_minutes=5, ordinary=24)
        key = run.id
        # These two residents have the same leisure destination and offset.
        pair = [key + suffix for suffix in ("-resident-04", "-resident-10")]
        tomorrow = datetime.fromisoformat(START).date() + timedelta(days=1)
        _, _, site, minute = rota({"number": 3}, tomorrow)
        run.current_tick = 55
        for owner in pair:
            person = await db.get(Agent, owner)
            person.current_location_id = places["plaza"]
        await db.commit()
        for actor, peer, line in [
            (*pair, "你听过海边的浪声吗？"),
            (*reversed(pair), "听过，很放松。"),
        ]:
            await service.run_tick(
                key, [ActionIntent(actor, "talk", target_agent_id=peer, payload={"message": line})]
            )
        for _ in range(2):
            await service.run_tick(key, [])
        result = await service.run_tick(key, [])
        assert result.tick_no == 144
        # Arrange a meeting without steering the participants' speech.
        run = await db.get(SimulationRun, key, populate_existing=True)
        run.current_tick = 300 + minute // 5
        for owner in pair:
            person = await db.get(Agent, owner, populate_existing=True)
            person.current_location_id = places[site]
        await db.commit()
        start = run.current_tick
        baseline = await trust(db, key, pair)
    checkpoint = await capture(engine, key)
    results = {}
    question = QUESTIONS["海边"]
    for label, changes in (
        ("blind", {"ordinary_topics": False}),
        ("no_follow_up", {"follow_up": False}),
        ("recall", {}),
    ):
        token = policy.set(replace(policy.get(), **changes))
        try:
            trial = await run_trial(engine, checkpoint, version=label, steps=3)
        finally:
            policy.reset(token)
        members = {owner.replace(key, trial.run_id) for owner in pair}
        async with AsyncSession(engine) as db:
            change = await trust(db, trial.run_id, members) - baseline
            turns = list(
                await db.scalars(
                    select(Event)
                    .where(
                        Event.run_id == trial.run_id,
                        Event.tick_no > start,
                        Event.visibility == "public",
                        Event.event_type == "speech",
                        Event.actor_agent_id.in_(members),
                        Event.target_agent_id.in_(members),
                    )
                    .order_by(Event.tick_no)
                )
            )
        messages = [e.payload["message"] for e in turns]
        alternating = (
            len(turns) >= 2
            and len({e.payload["conversation_id"] for e in turns}) == 1
            and all(
                a.tick_no < b.tick_no and a.target_agent_id == b.actor_agent_id
                for a, b in pairwise(turns)
            )
        )
        results[label] = dict(
            trust_delta=round(change, 6),
            turns=len(turns),
            alternating=alternating,
            revisited=question in messages,
            completed=alternating
            and messages == [question, ANSWERS[question], FOLLOW_UP[ANSWERS[question]]],
        )
    return results


async def late_hours(engine):
    """Control arrivals, then probe the revised hours with the same counter order."""
    from app.experiments.checkpoint import capture, fork
    from app.experiments.replay import run_trial
    from app.scenario.factory import create_scenario
    from app.sim import town_business
    from app.sim.town import TownTick, review_jobs
    from app.sim.town_civic import advance
    from app.sim.world_loader import load_tick_data
    from app.store.models import Event

    async def load(db, key):
        data = await load_tick_data(
            session=db, run_id=key, scenario=create_scenario("narrative_world", db)
        )
        state = deepcopy(data.run.metadata_json["town_society"])
        return TownTick(db, data.run, data.run.current_tick, data.agents, [], data.world, state)

    async def step(ctx, tick, *, staffed=False, visit=False):
        ctx.tick = tick
        ctx.world.current_tick = tick
        ctx.world.current_time = datetime.fromisoformat(START) + timedelta(hours=tick)
        review_jobs(ctx)
        if staffed:
            site = ctx.business["location_id"]
            people = sorted(ctx.world.agents.values(), key=lambda p: p.id)
            worker = next(p for p in people if p.workplace_id == site)
            customer = next(p for p in people if p.workplace_id and p.workplace_id != site)
            for person in people:
                if person.location_id == site:
                    person.location_id = customer.workplace_id
            worker.location_id = site
            if visit:
                customer.location_id = site
            ctx.emit("work", actor=worker.id, location=site)
            await town_business.advance(ctx)
            await ctx.refresh_residents()
        await advance(ctx)

    async with AsyncSession(engine, expire_on_commit=False) as db:
        run, _, _ = await start_town(db, 97, ordinary=24)
        key = run.id
        ctx = await load(db, key)
        for tick in (1, 3, 5):
            await step(ctx, tick, staffed=tick == 1, visit=tick == 1)
        assert ctx.business["served"] == 1
        assert ctx.business["closing_hour"] == 22
        ctx.run.current_tick = ctx.tick
        await ctx.save()
        await db.commit()
    checkpoint = await capture(engine, key)
    # Let the scheduler, travel, work resolver and payroll run without staged attendance.
    trial = await run_trial(engine, checkpoint, version="staffing", steps=22, until_tick=27)
    async with AsyncSession(engine, expire_on_commit=False) as db:
        ctx = await load(db, trial.run_id)
        events = list(
            await db.scalars(
                select(Event).where(
                    Event.run_id == trial.run_id,
                    Event.tick_no == 27,
                    Event.location_id == ctx.business["location_id"],
                    Event.visibility == "public",
                )
            )
        )
        workers = {
            e.actor_agent_id
            for e in events
            if e.event_type == "work" and ctx.residents[e.actor_agent_id]["tier"] == "ordinary"
        }
        paid = {
            e.actor_agent_id
            for e in events
            if e.event_type == "town_business"
            and e.payload.get("action") == "wage"
            and e.payload.get("amount", 0) > 0
        }
        staffing = dict(
            working=len(workers),
            paid=len(workers & paid),
            observed=ctx.state["hours_review"].get("nights", 0),
        )
    results = {}
    for label, purchase in (("quiet", False), ("late_customer", True)):
        branch = await fork(engine, checkpoint, label=label)
        async with AsyncSession(engine, expire_on_commit=False) as db:
            ctx = await load(db, branch.run_id)
            for tick in (27, 51, 60, 62, 64):
                await step(ctx, tick, staffed=tick in (27, 51), visit=purchase and tick == 27)
            assert ctx.business["served"] == 1 + int(purchase)
            ctx.run.current_tick = ctx.tick
            await ctx.save()
            await db.commit()
        saved = await capture(engine, branch.run_id)
        probe = await fork(engine, saved, label="counter")
        async with AsyncSession(engine, expire_on_commit=False) as db:
            ctx = await load(db, probe.run_id)
            first, review = ctx.state["issues"]
            assert first["status"] == "passed"
            assert review["id"].startswith(probe.run_id + "-shop-hours-")
            before = ctx.business["served"]
            await step(ctx, 75, staffed=True, visit=True)
            results[label] = dict(
                served_at_21=ctx.business["served"] - before,
                support=review["support"],
                oppose=review["oppose"],
                abstain=review["abstain"],
                status=review["status"],
                closing_hour=ctx.business["closing_hour"],
            )
    return results, staffing
