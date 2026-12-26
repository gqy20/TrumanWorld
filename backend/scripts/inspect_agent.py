"""Read committed reactor telemetry without loading prompts or event payloads."""

import argparse
import asyncio
import json

from sqlalchemy import select

from app.infra.db import SessionLocal
from app.scenario.run_snapshot import snapshot_summary
from app.store.models import AgentGrowth, Event, LlmCall, SimulationRun


async def inspect_agent(session, run_id: str, agent_id: str, tick: int) -> dict:
    run = await session.get(SimulationRun, run_id)
    if run is None:
        raise ValueError("Unknown Run")
    calls = (
        await session.scalars(
            select(LlmCall)
            .where(
                LlmCall.run_id == run_id,
                LlmCall.agent_id == agent_id,
                LlmCall.tick_no == tick,
                LlmCall.task_type == "reactor",
            )
            .order_by(LlmCall.created_at, LlmCall.id)
        )
    ).all()
    events = (
        await session.execute(
            select(Event.id, Event.event_type)
            .where(
                Event.run_id == run_id, Event.actor_agent_id == agent_id, Event.tick_no == tick + 1
            )
            .order_by(Event.id)
        )
    ).all()
    growth = await session.scalars(
        select(AgentGrowth)
        .where(
            AgentGrowth.run_id == run_id,
            AgentGrowth.agent_id == agent_id,
            AgentGrowth.tick_no <= tick,
        )
        .order_by(AgentGrowth.tick_no, AgentGrowth.id)
    )
    timeline = []
    history = {}
    for row in growth:
        previous = history.get(row.previous_id, {})
        timeline.append(
            dict(
                id=row.id,
                tick=row.tick_no,
                kind=row.kind,
                source_event_id=row.source_event_id,
                previous_id=row.previous_id,
                state=row.details["state"],
                prior_state=previous.get("state"),
                confidence=row.details.get("confidence"),
                prior_confidence=previous.get("confidence"),
                due=row.details.get("due"),
                related_agent_id=row.details.get("related_agent_id"),
                content_changed=bool(previous and previous["content"] != row.details["content"]),
            )
        )
        history[row.id] = row.details
    return {
        "growth_timeline": timeline,
        "run_id": run_id,
        "agent_id": agent_id,
        "input_tick": tick,
        "snapshot": snapshot_summary(run),
        "calls": [
            {
                "id": c.id,
                "backend": c.backend,
                "node": c.node_name,
                "attempt": c.attempt_no,
                "status": c.status,
                "input_tokens": c.input_tokens,
                "output_tokens": c.output_tokens,
                "duration_ms": c.duration_ms,
                "cost_usd": c.total_cost_usd,
                "decision": c.decision_report,
            }
            for c in calls
        ],
        "actor_events_next_tick": [{"id": k, "type": v} for k, v in events],
    }


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("agent_id", help="Run-scoped database agent ID")
    parser.add_argument("tick", type=int, help="Input tick before action resolution")
    args = parser.parse_args()
    async with SessionLocal() as session:
        result = await inspect_agent(session, args.run_id, args.agent_id, args.tick)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
