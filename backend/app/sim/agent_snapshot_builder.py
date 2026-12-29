from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, Any

from app.scenario.runtime_config import build_scenario_runtime_config
from app.scenario.types import get_world_role
from app.store.repository_modules.agents import visible_agent_events
from app.sim.context import ContextBuilder
from app.sim.location_utils import resolve_agent_location_id
from app.sim.relationship_policy import derive_relationship_level
from app.sim.types import AgentDecisionSnapshot

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.scenario.base import Scenario
    from app.store.models import Agent, SimulationRun

from app.sim.world import AgentState, LocationState

ALL_MEMORY_LIMIT = 24
MEMORY_CONTENT_PREVIEW_LIMIT = 160


def recent_memory_order():
    from app.store.models import Memory

    # SQLite timestamps can tie across ticks. Extended routines also retain their original creation time.
    return (
        Memory.tick_no.desc(),
        Memory.memory_type.asc(),
        Memory.related_agent_id.asc().nulls_last(),
        Memory.location_id.asc().nulls_last(),
        Memory.created_at.desc(),
        Memory.id.asc(),
    )


async def build_agent_memory_cache(
    *,
    session: AsyncSession,
    run_id: str,
    agents: list[Agent],
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Preload one bounded, newest-first memory list per agent before model calls."""
    from sqlalchemy import func, select

    from app.store.models import Memory

    agent_ids = [agent.id for agent in agents]
    if not agent_ids:
        return {}

    agent_names = {agent.id: agent.name for agent in agents}
    ranked_memories = (
        select(
            Memory.id.label("memory_id"),
            func.row_number()
            .over(partition_by=Memory.agent_id, order_by=recent_memory_order())
            .label("row_num"),
        )
        .where(Memory.run_id == run_id, Memory.agent_id.in_(agent_ids))
        .subquery()
    )
    result = await session.execute(
        select(Memory)
        .join(ranked_memories, Memory.id == ranked_memories.c.memory_id)
        .where(ranked_memories.c.row_num <= ALL_MEMORY_LIMIT)
        .order_by(Memory.agent_id.asc(), *recent_memory_order())
    )
    memories_by_agent: dict[str, list[Memory]] = {agent_id: [] for agent_id in agent_ids}
    for memory in result.scalars():
        memories_by_agent.setdefault(memory.agent_id, []).append(memory)

    def _serialize_memory(mem: Memory) -> dict[str, Any]:
        content = mem.content or ""
        if len(content) > MEMORY_CONTENT_PREVIEW_LIMIT:
            content = f"{content[:MEMORY_CONTENT_PREVIEW_LIMIT]}..."
        metadata = mem.metadata_json or {}
        evidence = {}
        if metadata.get("perspective"):
            evidence["perspective"] = metadata["perspective"]
            if metadata["perspective"] == "heard":
                evidence["belief_confidence"] = mem.belief_confidence
        if metadata.get("work_account") and mem.source_event_id:
            evidence.update(
                work_account=metadata["work_account"], source_event_id=mem.source_event_id
            )
        return {
            "id": mem.id,
            "content": content,
            "summary": mem.summary,
            "tick_no": mem.tick_no,
            "memory_type": mem.memory_type,
            "event_type": metadata.get("event_type"),
            **evidence,
            "memory_category": mem.memory_category,
            "importance": mem.importance,
            "event_importance": mem.event_importance,
            "self_relevance": mem.self_relevance,
            "related_agent_id": mem.related_agent_id,
            "related_agent_name": agent_names.get(mem.related_agent_id),
            "location_id": mem.location_id,
        }

    from app.sim.growth import focus, latest_growth
    from app.sim.knowledge import accounts

    work = await accounts(session, run_id, [m for rows in memories_by_agent.values() for m in rows])
    growth = await latest_growth(session, run_id, agent_ids)
    cache: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for agent in agents:
        agent_id = agent.id
        cache[agent_id] = {"all": [_serialize_memory(m) for m in memories_by_agent[agent_id]]}
        preference = (agent.personality or {}).get("agreeableness")
        if isinstance(preference, (int, float)):
            cache[agent_id]["preferences"] = [{"agreeableness": preference}]
        for row in growth.get(agent_id, []):
            if row["kind"] == "shared_topic" and row["state"] == "remembered":
                cache[agent_id].setdefault("shared_topics", []).append(
                    dict(
                        day=row["day"],
                        related_agent_id=row["related_agent_id"],
                        name=agent_names.get(row["related_agent_id"]),
                        location_id=row["location_id"],
                        content=row["content"],
                    )
                )
            if row["kind"] == "outing" and row["state"] == "fulfilled":
                cache[agent_id]["last_outing"] = [
                    {key: row[key] for key in ("tick_no", "related_agent_id", "location_id", "due")}
                ]
        if agent_id in work:
            cache[agent_id]["work_evidence"] = work[agent_id]
        if active := focus(growth.get(agent_id, [])):
            cache[agent_id]["growth"] = active

    return cache


async def build_agent_relationship_contexts(
    *,
    session: AsyncSession,
    run_id: str,
    agents: list[Agent],
) -> dict[str, dict[str, dict[str, Any]]]:
    from sqlalchemy import select

    from app.store.models import Relationship

    agent_ids = [agent.id for agent in agents]
    if not agent_ids:
        return {}

    stmt = select(Relationship).where(
        Relationship.run_id == run_id,
        Relationship.agent_id.in_(agent_ids),
    )
    result = await session.execute(stmt)
    relationships = result.scalars().all()

    context_by_agent: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for relation in relationships:
        familiarity = float(relation.familiarity or 0.0)
        trust = float(relation.trust or 0.0)
        affinity = float(relation.affinity or 0.0)
        context_by_agent[relation.agent_id][relation.other_agent_id] = {
            "familiarity": familiarity,
            "trust": trust,
            "affinity": affinity,
            "relation_type": relation.relation_type,
            "relationship_level": derive_relationship_level(
                familiarity=familiarity,
                trust=trust,
                affinity=affinity,
                relation_type=relation.relation_type,
            ),
        }
    return context_by_agent


async def build_agent_recent_events(
    *,
    session: AsyncSession,
    run_id: str,
    agents: list[Agent],
    agent_states: dict[str, AgentState],
    location_states: dict[str, LocationState],
    support_roles: set[str],
) -> dict[str, list[dict[str, Any]]]:
    context_builder = ContextBuilder(session)
    from sqlalchemy import and_, case, func, literal, select, union_all

    from app.store.models import Event

    if not agents:
        return {}

    agent_rows = []
    for agent in agents:
        role = get_world_role(agent.profile)
        include_director_system_events = role is not None and role in support_roles
        agent_rows.append(
            select(
                literal(agent.id).label("agent_id"),
                literal(include_director_system_events).label("include_director_system_events"),
            )
        )

    agent_inputs = union_all(*agent_rows).cte("agent_inputs")
    event_priority = case(
        (
            Event.event_type.in_(
                [
                    "talk",
                    "speech",
                    "listen",
                    "conversation_started",
                    "conversation_joined",
                    "encounter_candidate_created",
                    "move",
                ]
            ),
            0,
        ),
        (Event.event_type.in_(["work", "rest"]), 2),
        else_=1,
    )
    ranked_events = (
        select(
            agent_inputs.c.agent_id.label("for_agent_id"),
            Event.id.label("event_id"),
            func.row_number()
            .over(
                partition_by=agent_inputs.c.agent_id,
                order_by=(
                    event_priority,
                    Event.tick_no.desc(),
                    Event.event_type.asc(),
                    Event.actor_agent_id.asc(),
                    Event.target_agent_id.asc(),
                    Event.location_id.asc(),
                    Event.id.asc(),
                ),
            )
            .label("row_num"),
        )
        .select_from(Event)
        .join(
            agent_inputs,
            and_(
                Event.run_id == run_id,
                visible_agent_events(
                    session, agent_inputs.c.agent_id, agent_inputs.c.include_director_system_events
                ),
            ),
        )
        .subquery()
    )

    result = await session.execute(
        select(ranked_events.c.for_agent_id, Event)
        .join(Event, Event.id == ranked_events.c.event_id)
        .where(ranked_events.c.row_num <= 5)
        .order_by(ranked_events.c.for_agent_id.asc(), ranked_events.c.row_num.asc())
    )

    grouped_events: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for for_agent_id, event in result.all():
        grouped_events[for_agent_id].append(
            {
                **context_builder.format_event_for_context(event, agent_states, location_states),
                "event_id": event.id,
            }
        )

    return {agent.id: grouped_events.get(agent.id, []) for agent in agents}


async def build_agent_snapshots(
    *,
    session: AsyncSession,
    run_id: str,
    run: SimulationRun,
    agents: list[Agent],
    scenario: Scenario,
    location_states: dict[str, LocationState],
    agent_states: dict[str, AgentState],
) -> tuple[list[AgentDecisionSnapshot], Any]:
    """Build per-agent decision snapshots.

    Returns a tuple of (agent_data, director_plan).
    director_plan is the plan returned by scenario.build_director_plan(),
    which must NOT be persisted here (read_session context).
    Persistence is the caller's responsibility in the write_session phase.
    """
    # Phase 1: 预加载所有需要的数据（在 read_session 中完成）
    agent_recent_events = await build_agent_recent_events(
        session=session,
        run_id=run_id,
        agents=agents,
        agent_states=agent_states,
        location_states=location_states,
        support_roles=build_scenario_runtime_config(run.scenario_type).support_role_set(),
    )

    # 预加载记忆数据到内存缓存（避免在 anyio task 中创建 DB session）
    agent_memory_cache = await build_agent_memory_cache(
        session=session,
        run_id=run_id,
        agents=agents,
    )
    agent_relationship_context = await build_agent_relationship_contexts(
        session=session,
        run_id=run_id,
        agents=agents,
    )

    scenario_with_session = scenario.with_session(session)
    scenario_with_session.assess(
        run_id=run_id,
        current_tick=run.current_tick,
        agents=agents,
        events=[],
    )
    plan = await scenario_with_session.build_director_plan(run_id, agents)

    agent_data: list[AgentDecisionSnapshot] = []
    for agent in agents:
        location_id = resolve_agent_location_id(
            current_location_id=agent.current_location_id,
            home_location_id=agent.home_location_id,
            location_states=location_states,
        )
        profile = scenario_with_session.merge_agent_profile(agent, plan)
        directives = [
            directive.as_context()
            for directive in (plan.directives if plan is not None else [])
            if directive.target_agent_id == agent.id
        ]
        agent_data.append(
            AgentDecisionSnapshot(
                id=agent.id,
                current_goal=agent.current_goal,
                current_location_id=location_id,
                home_location_id=agent.home_location_id,
                profile=profile,
                recent_events=agent_recent_events.get(agent.id, []),
                memory_cache=agent_memory_cache.get(agent.id),
                current_plan=agent.current_plan or None,
                relationship_context=agent_relationship_context.get(agent.id),
                director_directives=directives,
            )
        )

    return agent_data, plan
