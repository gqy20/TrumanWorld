"""Compare one bounded social policy change without applying it."""

import argparse

import asyncio
import json
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from scripts.social_week import DATABASE, offline_settings, start_town


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--parameter",
        choices=("repeat_hours", "report_weight", "repeat_weight"),
        default="repeat_hours",
    )
    parser.add_argument("--value", type=int, default=36)
    parser.add_argument("--steps", type=int, default=36)
    args = parser.parse_args()
    offline_settings()
    from app.director.service import DirectorEventService
    from app.experiments.checkpoint import capture
    from app.experiments.review import evaluate
    from app.infra.db import Base

    engine = create_async_engine(DATABASE)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        cases = []
        for seed in (42, 73):
            async with AsyncSession(engine, expire_on_commit=False) as db:
                run, _, places = await start_town(db, seed)
                if seed == 73:
                    await DirectorEventService(db).inject_event(
                        run_id=run.id,
                        event_type="shutdown",
                        location_id=places["plaza"],
                        payload={"duration_ticks": 4},
                    )
                cases.append((await capture(engine, run.id), run.id + "-truman"))
        review = await evaluate(
            engine,
            optimization=cases[:1],
            holdout=cases[1:],
            steps=args.steps,
            value=args.value,
            parameter=args.parameter,
        )
        print(json.dumps(review.report(), ensure_ascii=False))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
