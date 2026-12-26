from __future__ import annotations

from typing import TYPE_CHECKING

from app.director.manual_planner import ManualDirectorPlanner, ManualDirectorPlannerSemantics
from app.director.candidates import build_actor_candidates
from app.protocol.simulation import build_director_event_type
from app.scenario.runtime_config import build_scenario_runtime_config
from app.scenario.types import get_world_role
from app.sim.context import get_run_world_time
from app.sim.event_utils import build_event
from app.sim.tick_lock import acquire_run_tick_lock
from app.store.repositories import (
    AgentRepository,
    DirectorMemoryRepository,
    EventRepository,
    LocationRepository,
    RunRepository,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def build_runtime_role_semantics(scenario_id: str | None):
    return build_scenario_runtime_config(scenario_id)


class DirectorEventService:
    def __init__(self, session: AsyncSession) -> None:
        self.run_repo = RunRepository(session)
        self.agent_repo = AgentRepository(session)
        self.director_memory_repo = DirectorMemoryRepository(session)
        self.event_repo = EventRepository(session)
        self.location_repo = LocationRepository(session)

    async def inject_event(
        self,
        *,
        run_id: str,
        event_type: str,
        payload: dict,
        location_id: str | None = None,
        importance: float = 0.5,
    ) -> None:
        session = self.run_repo.session
        async with acquire_run_tick_lock(session.bind, run_id):
            try:
                await self._apply_event(run_id, event_type, payload, location_id, importance)
                await session.commit()
            except BaseException:
                await session.rollback()
                raise

    async def _apply_event(self, run_id, event_type, payload, location_id, importance):
        run = await self.run_repo.get(run_id)
        if run is None:
            msg = f"Run not found: {run_id}"
            raise ValueError(msg)

        await self.run_repo.session.refresh(run)
        locations = await self.location_repo.list_for_run(run_id)
        if location_id is not None:
            valid_location_ids = {location.id for location in locations}
            if location_id not in valid_location_ids:
                msg = f"Invalid location_id for this run: {location_id}"
                raise ValueError(msg)

        if location_id is None:
            location_id = _resolve_mentioned_location_id(payload.get("message"), locations)

        if event_type in {"power_outage", "shutdown"}:
            if location_id is None:
                raise ValueError(f"{event_type} requires location_id")
            duration = payload.get("duration_ticks", 3)
            if type(duration) is not int or duration < 1:
                raise ValueError("duration_ticks must be a positive integer")
            if not self._apply_world_effect(
                run, event_type, location_id, duration, payload.get("message", "")
            ):
                return

        agents = await self.agent_repo.list_for_run(run_id)
        semantics = build_runtime_role_semantics(run.scenario_type)
        manual_planner = ManualDirectorPlanner(
            semantics=ManualDirectorPlannerSemantics(support_roles=semantics.support_roles)
        )
        subject_agent = next(
            (agent for agent in agents if get_world_role(agent.profile) == semantics.subject_role),
            None,
        )
        recent_events = await self.event_repo.list_for_run(run_id, limit=50)
        candidates = build_actor_candidates(
            agents=list(agents),
            events=list(recent_events),
            current_tick=run.current_tick,
            subject_agent_id=subject_agent.id if subject_agent else None,
        )
        plan = manual_planner.build_plan_from_manual_event(
            event_type=event_type,
            payload=payload,
            location_id=location_id,
            agents=agents,
            subject_agent_id=subject_agent.id if subject_agent else None,
            eligible_agent_ids={
                agent_id
                for agent_id, candidate in candidates.items()
                if candidate.availability == "available"
            },
        )
        if plan is None:
            msg = f"Unsupported director event type: {event_type}"
            raise ValueError(msg)

        await self.director_memory_repo.create(
            run_id=run_id,
            tick_no=run.current_tick,
            scene_goal=plan.scene_goal,
            target_agent_ids=plan.target_agent_ids,
            priority=plan.priority,
            urgency=plan.urgency,
            message_hint=plan.message_hint,
            target_agent_id=plan.target_agent_id,
            reason=plan.reason,
            trigger_subject_alert_score=0.0,
            trigger_continuity_risk="stable",
            cooldown_ticks=plan.cooldown_ticks,
            location_hint=plan.location_hint,
            commit=False,
        )

        event = build_event(
            run_id=run_id,
            tick_no=run.current_tick,
            world_time=get_run_world_time(run).isoformat(),
            action_type=build_director_event_type(event_type),
            payload=payload,
            accepted=True,
        )
        event.location_id = location_id
        event.importance = importance
        event.visibility = "public" if event_type == "power_outage" else "system"
        await self.event_repo.add(event)

    @staticmethod
    def _apply_world_effect(run, effect_type, location_id, duration_ticks, message) -> bool:
        metadata = dict(run.metadata_json or {})
        world_effects = dict(metadata.get("world_effects") or {})
        effect_key = _resolve_world_effect_key(effect_type)
        effects = list(world_effects.get(effect_key) or [])
        # A reconnect retry must not restart the active interval.
        if any(
            e["location_id"] == location_id
            and e["start_tick"] <= run.current_tick < e["end_tick"]
            and e["end_tick"] - e["start_tick"] == duration_ticks
            and e.get("message") == message
            for e in effects
        ):
            return False
        effects.append(
            {
                "location_id": location_id,
                "start_tick": run.current_tick,
                "end_tick": run.current_tick + duration_ticks,
                "message": message,
            }
        )
        world_effects[effect_key] = effects
        metadata["world_effects"] = world_effects
        run.metadata_json = metadata
        return True


def _resolve_world_effect_key(event_type: str) -> str:
    if event_type == "power_outage":
        return "power_outages"
    if event_type == "shutdown":
        return "location_shutdowns"
    msg = f"Unsupported world effect type: {event_type}"
    raise ValueError(msg)


def _resolve_mentioned_location_id(message, locations) -> str | None:
    if not isinstance(message, str) or not message.strip():
        return None
    normalized = message.casefold()
    aliases = {
        "plaza": ("广场", "plaza", "square"),
        "cafe": ("咖啡", "cafe", "coffee"),
        "hospital": ("医院", "hospital"),
        "office": ("办公室", "公司", "office"),
        "park": ("公园", "park"),
    }
    for location in locations:
        name = str(location.name or "").casefold()
        location_type = str(location.location_type or "").casefold()
        keywords = aliases.get(location_type, ())
        if (name and name in normalized) or any(keyword in normalized for keyword in keywords):
            return location.id
    return None
