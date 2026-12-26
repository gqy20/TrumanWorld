"""Paired social policy experiments. Workers receive the same in-memory checkpoint."""

import argparse
import asyncio
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from scripts.social_week import DATABASE, offline_settings, start_town


def policies():
    from app.agent.social_policy import SocialPolicy

    base = SocialPolicy(
        multi_peer=False, rank_reports=False, motives=False, decay=False, visits=False
    )
    return {
        "A": base,
        "B": replace(base, repeat_weight=0),
        "C": replace(base, rank_reports=True),
        "D": replace(base, multi_peer=True),
        "E": replace(base, motives=True),
        "F": replace(base, decay=True),
        "G": SocialPolicy(rank_reports=True, report_weight=56, decay=True),
        "I": SocialPolicy(rank_reports=False, decay=True),
        "J": SocialPolicy(rank_reports=True, report_weight=72, decay=True),
        "K": SocialPolicy(rank_reports=False, decay=False),
        "H": replace(base, visits=True),
    }


async def database():
    from app.infra.db import Base

    engine = create_async_engine(DATABASE)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine


async def prepare(seed, minutes, arm="none"):
    from app.director.service import DirectorEventService
    from app.experiments.checkpoint import capture

    engine = await database()
    try:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            run, _, places = await start_town(db, seed, tick_minutes=minutes)
            if arm != "none":
                await DirectorEventService(db).inject_event(
                    run_id=run.id,
                    event_type=arm,
                    location_id=places["plaza" if arm == "shutdown" else "cafe"],
                    payload={"duration_ticks": 240 // minutes},
                )
            return await capture(engine, run.id)
    finally:
        await engine.dispose()


async def measure(case):
    from app.agent.social_policy import observe, policy
    from app.experiments.replay import run_trial

    seed, checkpoint, arm, name, hours, minutes = case
    target = hours * 60 // minutes
    engine = await database()
    token = policy.set(policies()[name])
    try:
        with observe() as counts:
            trial = await run_trial(
                engine,
                checkpoint,
                version=name,
                steps=target,
                until_tick=target,
                subject=f"week-{seed}-truman",
            )
        return dict(
            seed=seed,
            arm=arm,
            policy=name,
            checkpoint=checkpoint.digest,
            minutes=minutes,
            steps=len(trial.timeline),
            tick=trial.timeline[-1]["tick"],
            seconds=trial.seconds,
            decisions=counts,
            **trial.scores,
        )
    finally:
        policy.reset(token)
        await engine.dispose()


def worker(case):
    offline_settings()
    return asyncio.run(measure(case))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", nargs="+", type=int, default=[42, 73])
    parser.add_argument(
        "--arms", nargs="+", choices=["none", "shutdown", "power_outage"], default=["none"]
    )
    parser.add_argument("--groups", default="ABCDEFGHIJK")
    parser.add_argument("--minutes", choices=[5, 60], type=int, default=60)
    parser.add_argument("--hours", type=int, default=168)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    offline_settings()
    if not args.groups or set(args.groups) - policies().keys() or args.hours < 1:
        parser.error("Expected a nonempty sequence of policy letters and positive hours")
    jobs = []
    for seed in args.seeds:
        for arm in args.arms:
            cp = asyncio.run(prepare(seed, args.minutes, arm))
            jobs.extend((seed, cp, arm, name, args.hours, args.minutes) for name in args.groups)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for row in pool.map(worker, jobs):
            print(json.dumps(row, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
