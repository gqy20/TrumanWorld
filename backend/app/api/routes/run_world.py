import asyncio
import json
from math import radians
from time import monotonic
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.presenters.world import (
    build_timeline_event_response,
    public_event,
    build_world_clock,
    build_world_event_response,
)
from app.api.errors import api_error
from app.api.services.world_snapshot_loader import load_world_snapshot_data
from app.scenario.runtime.fact_resolver import active_effect_location_ids
from app.api.routes.runs import build_run_payload, get_required_run, validate_run_configuration
from app.api.schemas.simulation import (
    COMMON_RESPONSES,
    AgentSummaryResponse,
    MarketAssetResponse,
    MarketListingResponse,
    RunMarketResponse,
    TimelineResponse,
    TimelineRunInfo,
    WorldDailyStatsResponse,
    WorldDirectorStatsResponse,
    WorldEventsResponse,
    PublicEventWindow,
    TownSociety,
    WorldHealthMetricsConfig,
    WorldLocationResponse,
    WorldMapTopologyResponse,
    WorldObjectStateResponse,
    WorldPulseResponse,
    WorldStageAgentStatusVisualResponse,
    WorldStageAgentUiResponse,
    WorldStagePaletteResponse,
    WorldSnapshotResponse,
    WorldSnapshotRunResponse,
    WorldStageLocationVisualResponse,
    WorldStageUiResponse,
    WorldUiConfigResponse,
)
from app.infra.db import get_db_session
from app.infra.logging import get_logger
from app.infra.read_cache import (
    WORLD_READ_CACHE,
    world_pulse_key,
    world_snapshot_key,
)
from app.scenario.run_snapshot import frozen_run
from app.scenario.bundle_registry import (
    load_ui_config_for_scenario,
    load_world_config_for_scenario,
    resolve_visual_asset_id_for_scenario,
)
from app.scenario.spatial_manifest import load_world_map_manifest_for_scenario
from app.scenario.runtime_config import build_scenario_runtime_config
from app.scenario.types import get_agent_config_id
from app.sim.context import get_run_world_time
from app.sim.location_utils import current_room
from app.sim.movement import AgentMovementState
from app.sim.activity import ActivityInstance
from app.sim.world_map import build_authoritative_world_map, resolve_movement_position
from app.sim.world_time import resolve_tick_bound, resolve_world_start
from app.store.repositories import (
    AgentRepository,
    AssetRepository,
    EventRepository,
    LocationRepository,
    MarketListingRepository,
    RunRepository,
    WorldStatsRepository,
)

router = APIRouter()
logger = get_logger(__name__)

DEFAULT_TIMELINE_LIMIT = 500
WORLD_RECENT_EVENT_LIMIT = 60
EVENT_STREAM_BATCH_LIMIT = 100
EVENT_STREAM_POLL_SECONDS = 1.0
EVENT_STREAM_HEARTBEAT_SECONDS = 15.0
EVENT_STREAM_MAX_TRACKED_IDS = 2048


def build_name_maps(agents, locations) -> tuple[dict[str, str], dict[str, str]]:
    return (
        {agent.id: agent.name for agent in agents},
        {location.id: location.name for location in locations},
    )


def build_occupants_by_location(agents) -> dict[str, list]:
    occupants_by_location: dict[str, list] = {}
    for agent in agents:
        if not agent.current_location_id or AgentMovementState.from_dict(agent.movement):
            continue
        occupants_by_location.setdefault(agent.current_location_id, []).append(agent)
    return occupants_by_location


def build_conversation_presentations(events, agent_name_map: dict[str, str]) -> list[dict]:
    conversations: dict[str, dict] = {}
    ordered_events = sorted(events, key=lambda event: (event.tick_no, event.created_at, event.id))
    for event in ordered_events:
        payload = event.payload or {}
        conversation_id = payload.get("conversation_id")
        if not isinstance(conversation_id, str) or not conversation_id:
            continue
        if event.event_type == "conversation_closed":
            conversations.pop(conversation_id, None)
            continue
        participant_ids = payload.get("participant_ids")
        if not isinstance(participant_ids, list):
            continue
        normalized_ids = [agent_id for agent_id in participant_ids if isinstance(agent_id, str)]
        if len(normalized_ids) < 2:
            continue
        speaker_id = payload.get("speaker_agent_id") or event.actor_agent_id
        current = conversations.setdefault(
            conversation_id,
            {
                "id": conversation_id,
                "location_id": event.location_id,
                "participant_ids": normalized_ids,
                "participant_names": [
                    agent_name_map.get(agent_id, agent_id) for agent_id in normalized_ids
                ],
                "active_speaker_id": speaker_id,
                "active_speaker_name": agent_name_map.get(speaker_id, speaker_id),
                "last_message": None,
                "turn_count": 0,
                "phase": "open",
            },
        )
        current["location_id"] = event.location_id or current["location_id"]
        current["participant_ids"] = normalized_ids
        current["participant_names"] = [
            agent_name_map.get(agent_id, agent_id) for agent_id in normalized_ids
        ]
        if isinstance(speaker_id, str) and speaker_id:
            current["active_speaker_id"] = speaker_id
            current["active_speaker_name"] = agent_name_map.get(speaker_id, speaker_id)
        message = payload.get("message")
        if event.event_type == "speech" and isinstance(message, str) and message.strip():
            current["last_message"] = message.strip()
            current["turn_count"] += 1
            current["phase"] = "closing" if current["turn_count"] >= 6 else "open"
    return list(conversations.values())


def _canonical_location_id(location_id: str | None, run_id: str) -> str | None:
    if location_id is None:
        return None
    prefix = f"{run_id}-"
    return location_id[len(prefix) :] if location_id.startswith(prefix) else location_id


def resolve_subject_agent_id(agents, scenario_type: str | None) -> str | None:
    runtime_config = build_scenario_runtime_config(scenario_type)
    subject_role = runtime_config.subject_role
    for agent in agents:
        if (agent.profile or {}).get("world_role") == subject_role:
            return agent.id
    return None


def build_run_snapshot(run) -> WorldSnapshotRunResponse:
    return WorldSnapshotRunResponse(**build_run_payload(run))


def _build_health_metrics_config(scenario_type: str | None) -> WorldHealthMetricsConfig:
    try:
        world_cfg = load_world_config_for_scenario(scenario_type)
        ui_cfg = load_ui_config_for_scenario(scenario_type)
        cfg = world_cfg.get("health_metrics", {})
        cont = cfg.get("continuity", {})
        soc = cfg.get("social", {})
        heat = world_cfg.get("location_heat", {})
        thresholds = heat.get("thresholds", {})
        ui = ui_cfg or world_cfg.get("ui_config", {})
        ui_loc = ui.get("location_detail", {})
        ui_intel = ui.get("intelligence_stream", {})
        ui_dir = ui.get("director_panel", {})
        return WorldHealthMetricsConfig(
            continuity_penalty_factor=cont.get("penalty_factor", 200.0),
            continuity_warning_threshold=cont.get("warning_threshold", 0.2),
            continuity_trend_down_threshold=cont.get("trend_down_threshold", 0.15),
            continuity_trend_stable_threshold=cont.get("trend_stable_threshold", 0.05),
            social_baseline_talks_per_person_per_day=soc.get(
                "baseline_talks_per_person_per_day", 20.0
            ),
            social_trend_up_threshold=soc.get("trend_up_threshold", 10.0),
            social_trend_stable_threshold=soc.get("trend_stable_threshold", 3.0),
            heat_normalization_baseline=heat.get("normalization_baseline", 30.0),
            heat_threshold_very_active=thresholds.get("very_active", 0.7),
            heat_threshold_active=thresholds.get("active", 0.4),
            heat_threshold_mild=thresholds.get("mild", 0.15),
            heat_glow_threshold=heat.get("glow_threshold", 0.1),
            ui_location_detail_max_events=ui_loc.get("max_events_display", 50),
            ui_intelligence_stream_max_events=ui_intel.get("max_events_load", 500),
            ui_intelligence_stream_poll_interval=ui_intel.get("poll_interval_ms", 5000),
            ui_director_panel_max_memories=ui_dir.get("max_memories_load", 100),
        )
    except Exception:
        return WorldHealthMetricsConfig()


def _build_world_ui_config(scenario_type: str | None) -> WorldUiConfigResponse:
    try:
        ui_cfg = load_ui_config_for_scenario(scenario_type) or {}
        stage_cfg = ui_cfg.get("stage", {})
        location_type_cfg = stage_cfg.get("location_types", {})
        agent_status_cfg = (stage_cfg.get("agents") or {}).get("statuses", {})
        palette_cfg = stage_cfg.get("palette", {})
        return WorldUiConfigResponse(
            stage=WorldStageUiResponse(
                renderer=stage_cfg.get("renderer"),
                theme=stage_cfg.get("theme"),
                ground_preset=stage_cfg.get("ground_preset"),
                palette=WorldStagePaletteResponse(
                    background_color=palette_cfg.get("background_color"),
                    header_color=palette_cfg.get("header_color"),
                    header_alpha=palette_cfg.get("header_alpha"),
                    vignette_color=palette_cfg.get("vignette_color"),
                    vignette_alpha=palette_cfg.get("vignette_alpha"),
                    label_color=palette_cfg.get("label_color"),
                ),
                agents=WorldStageAgentUiResponse(
                    statuses={
                        status: WorldStageAgentStatusVisualResponse(
                            visual_preset=(config or {}).get("visual_preset"),
                            marker=(config or {}).get("marker"),
                        )
                        for status, config in agent_status_cfg.items()
                        if isinstance(config, dict)
                    }
                ),
                location_types={
                    location_type: WorldStageLocationVisualResponse(
                        visual_preset=(config or {}).get("visual_preset"),
                        glyph=(config or {}).get("glyph"),
                    )
                    for location_type, config in location_type_cfg.items()
                    if isinstance(config, dict)
                },
            )
        )
    except Exception:
        return WorldUiConfigResponse()


@router.get(
    "/{run_id}/timeline",
    response_model=TimelineResponse,
    summary="获取时间线",
    description="获取模拟运行的完整事件时间线，支持按 tick 范围、模拟世界时间范围、事件类型、角色等多维过滤。支持正序/倒序排列。",
    responses={
        **COMMON_RESPONSES,
        200: {"description": "时间线事件列表", "model": TimelineResponse},
    },
)
async def get_timeline(
    run_id: UUID,
    tick_from: int | None = None,
    tick_to: int | None = None,
    world_datetime_from: str | None = None,
    world_datetime_to: str | None = None,
    event_type: str | None = None,
    agent_id: str | None = None,
    limit: int = DEFAULT_TIMELINE_LIMIT,
    offset: int = 0,
    order_desc: bool = False,
    session: AsyncSession = Depends(get_db_session),
) -> TimelineResponse:
    logger.debug(
        f"Getting timeline for run {run_id}, tick_range=[{tick_from}, {tick_to}], limit={limit}"
    )
    run = await get_required_run(session, run_id)

    agent_repo = AgentRepository(session)
    location_repo = LocationRepository(session)
    event_repo = EventRepository(session)

    agents = await agent_repo.list_names_for_run(str(run_id))
    locations = await location_repo.list_names_for_run(str(run_id))
    agent_name_map, location_name_map = build_name_maps(agents, locations)
    world_start = resolve_world_start(run)
    tick_minutes = run.tick_minutes or 5
    resolved_tick_from = resolve_tick_bound(
        world_datetime_from, world_start, tick_minutes, tick_from, prefer_min=True
    )
    resolved_tick_to = resolve_tick_bound(
        world_datetime_to, world_start, tick_minutes, tick_to, prefer_min=False
    )

    resolved_agent_id = agent_id
    if agent_id and agent_id not in agent_name_map:
        for agent in agents:
            if agent.name.lower() == agent_id.lower():
                resolved_agent_id = agent.id
                break

    events, filtered_total = await event_repo.list_timeline_api_rows(
        run_id=str(run_id),
        tick_from=resolved_tick_from,
        tick_to=resolved_tick_to,
        event_type=event_type,
        actor_agent_id=resolved_agent_id,
        limit=limit,
        offset=offset,
        order_desc=order_desc,
    )
    total = await event_repo.count_for_run(str(run_id))

    current_world_time = get_run_world_time(run)

    logger.debug(
        f"Timeline retrieved for run {run_id}: total={total}, "
        f"filtered={filtered_total}, page_size={len(events)}"
    )
    return TimelineResponse(
        run_id=str(run_id),
        total=total,
        filtered=filtered_total,
        run_info=TimelineRunInfo(
            current_tick=run.current_tick or 0,
            tick_minutes=tick_minutes,
            world_start_iso=world_start.isoformat(),
            current_world_time_iso=current_world_time.isoformat(),
        ),
        events=[
            build_timeline_event_response(
                event,
                agent_name_map,
                location_name_map,
                world_start,
                tick_minutes,
            )
            for event in events
        ],
    )


@router.get(
    "/{run_id}/events",
    response_model=WorldEventsResponse,
    summary="获取全量事件",
    description="获取 run 的全量历史事件，包含富字段（actor_name, location_name 等），支持按事件类型过滤和增量查询（since_tick）",
    responses={
        **COMMON_RESPONSES,
        200: {"description": "事件列表", "model": WorldEventsResponse},
    },
)
async def get_run_events(
    run_id: UUID,
    event_type: str | None = None,
    limit: int = 500,
    since_tick: int | None = None,
    session: AsyncSession = Depends(get_db_session),
) -> WorldEventsResponse:
    logger.debug(
        f"Getting events for run {run_id}, type={event_type}, limit={limit}, since_tick={since_tick}"
    )
    await get_required_run(session, run_id)

    agent_repo = AgentRepository(session)
    location_repo = LocationRepository(session)
    event_repo = EventRepository(session)
    agents = await agent_repo.list_names_for_run(str(run_id))
    locations = await location_repo.list_names_for_run(str(run_id))
    events = await event_repo.list_api_rows_for_run(str(run_id), limit=limit, since_tick=since_tick)

    agent_name_map, location_name_map = build_name_maps(agents, locations)
    if event_type:
        if event_type == "social":
            filter_types = {
                "talk",
                "speech",
                "listen",
                "conversation_started",
                "conversation_joined",
            }
        elif event_type == "movement":
            filter_types = {"move", "move_arrived"}
        elif event_type == "activity":
            filter_types = {"work", "rest"}
        else:
            filter_types = {event_type}
        events = [event for event in events if event.event_type in filter_types]

    result_events = [
        build_world_event_response(event, agent_name_map, location_name_map) for event in events
    ]
    latest_tick = max((event.tick_no for event in events), default=0)
    logger.debug(
        f"Events retrieved for run {run_id}: total={len(result_events)}, latest_tick={latest_tick}"
    )
    return WorldEventsResponse(
        run_id=str(run_id),
        events=result_events,
        total=len(result_events),
        latest_tick=latest_tick,
    )


@router.get("/{run_id}/events/public", response_model=PublicEventWindow)
async def get_public_events(
    run_id: UUID,
    since_tick: int = Query(ge=0),
    through_tick: int = Query(ge=0),
    limit: int = Query(default=500, ge=1, le=2000),
    session: AsyncSession = Depends(get_db_session),
) -> PublicEventWindow:
    """Read an inclusive interval. A truncated prefix is not a complete checkpoint."""
    run = await get_required_run(session, run_id)
    if not since_tick <= through_tick <= run.current_tick:
        raise api_error(
            status_code=422,
            code="INVALID_TICK_WINDOW",
            detail="Expected since_tick <= through_tick <= current_tick",
        )
    rows = await EventRepository(session).public_window(
        str(run_id), since_tick, through_tick, limit + 1
    )
    agents, locations = build_name_maps(
        await AgentRepository(session).list_names_for_run(str(run_id)),
        await LocationRepository(session).list_names_for_run(str(run_id)),
    )
    return PublicEventWindow(
        events=[public_event(row, agents, locations) for row in rows[:limit]],
        truncated=len(rows) > limit,
    )


@router.get(
    "/{run_id}/events/stream",
    summary="订阅实时世界事件",
    description="使用 Server-Sent Events 推送公开世界事件；世界快照仍是位置状态的最终依据。",
    responses={
        **COMMON_RESPONSES,
        200: {"description": "text/event-stream 世界事件流"},
    },
)
async def stream_run_events(
    run_id: UUID,
    request: Request,
    since_tick: int = 0,
    session: AsyncSession = Depends(get_db_session),
) -> StreamingResponse:
    await get_required_run(session, run_id)
    agents = await AgentRepository(session).list_names_for_run(str(run_id))
    locations = await LocationRepository(session).list_names_for_run(str(run_id))
    agent_name_map, location_name_map = build_name_maps(agents, locations)
    await session.rollback()

    async def generate_event_stream():
        cursor_tick = max(0, since_tick)
        known_event_ids: set[str] = set()
        last_heartbeat_at = monotonic()
        event_repo = EventRepository(session)

        yield "retry: 3000\n\n"
        try:
            while not await request.is_disconnected():
                events = list(
                    await event_repo.list_api_rows_for_run(
                        str(run_id),
                        limit=EVENT_STREAM_BATCH_LIMIT,
                        since_tick=max(-1, cursor_tick - 1),
                    )
                )
                await session.rollback()
                if events:
                    cursor_tick = max(cursor_tick, max(event.tick_no for event in events))

                pending_events = sorted(
                    (
                        event
                        for event in events
                        if event.visibility == "public"
                        and event.tick_no >= max(0, since_tick)
                        and event.id not in known_event_ids
                    ),
                    key=lambda event: (event.tick_no, event.id),
                )
                for event in pending_events:
                    known_event_ids.add(event.id)
                    payload = build_world_event_response(
                        event,
                        agent_name_map,
                        location_name_map,
                    ).model_dump(mode="json")
                    yield _encode_sse_world_event(event.id, payload)

                if len(known_event_ids) > EVENT_STREAM_MAX_TRACKED_IDS:
                    known_event_ids.intersection_update(event.id for event in events)

                now = monotonic()
                if not pending_events and now - last_heartbeat_at >= EVENT_STREAM_HEARTBEAT_SECONDS:
                    yield ": keep-alive\n\n"
                    last_heartbeat_at = now
                elif pending_events:
                    last_heartbeat_at = now

                await asyncio.sleep(EVENT_STREAM_POLL_SECONDS)
        finally:
            if session.in_transaction():
                await session.rollback()

    return StreamingResponse(
        generate_event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _encode_sse_world_event(event_id: str, payload: dict) -> str:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"id: {event_id}\nevent: world_event\ndata: {data}\n\n"


@router.get(
    "/{run_id}/world/pulse",
    response_model=WorldPulseResponse,
    summary="获取世界脉冲",
    description="获取世界的高频增量信息，包括运行状态、时钟、最近事件和统计，适合高频轮询。",
    responses={
        **COMMON_RESPONSES,
        200: {"description": "世界脉冲", "model": WorldPulseResponse},
    },
)
async def get_world_pulse(
    run_id: UUID,
    session: AsyncSession = Depends(get_db_session),
) -> WorldPulseResponse:
    run = await RunRepository(session).get(str(run_id))
    if run is None:
        return await _load_world_pulse(session, run_id)
    # tick/status 入键：run 行任何变化都会自然失效，无需依赖写者钩子
    key = f"{world_pulse_key(str(run_id))}:{run.current_tick}:{run.status}"
    return await WORLD_READ_CACHE.get_or_load(key, lambda: _load_world_pulse(session, run_id))


async def _load_world_pulse(session: AsyncSession, run_id: UUID) -> WorldPulseResponse:
    logger.debug(f"Getting world pulse for run {run_id}")
    if session.bind is not None and session.bind.dialect.name != "sqlite":
        # 独立会话并行取 run 与统计，避免两次串行跨网络往返
        session_factory = async_sessionmaker(
            bind=session.bind, class_=AsyncSession, expire_on_commit=False
        )

        async def load_stats():
            async with session_factory() as isolated:
                return await WorldStatsRepository(isolated).get_for_run(str(run_id))

        run, stats = await asyncio.gather(get_required_run(session, run_id), load_stats())
    else:
        run = await get_required_run(session, run_id)
        stats = await WorldStatsRepository(session).get_for_run(str(run_id))
    all_time_event_counts = stats.event_counts
    token_totals = stats.token_totals

    world_time = get_run_world_time(run)

    social_speech_count = all_time_event_counts.get("speech", 0) + all_time_event_counts.get(
        "talk", 0
    )

    return WorldPulseResponse(
        run=build_run_snapshot(run),
        world_clock=build_world_clock(world_time),
        daily_stats=WorldDailyStatsResponse(
            talk_count=social_speech_count,
            move_count=all_time_event_counts.get("move", 0),
            rejection_count=all_time_event_counts.get("move_rejected", 0)
            + all_time_event_counts.get("talk_rejected", 0),
            total_input_tokens=token_totals.get("input_tokens", 0),
            total_output_tokens=token_totals.get("output_tokens", 0),
            total_reasoning_tokens=token_totals.get("reasoning_tokens", 0),
            total_cache_read_tokens=token_totals.get("cache_read_tokens", 0),
            total_cache_creation_tokens=token_totals.get("cache_creation_tokens", 0),
            total_cost_usd=token_totals.get("total_cost_usd", 0.0),
            llm_provider=token_totals.get("provider"),
            llm_model=token_totals.get("model"),
        ),
    )


@router.get(
    "/{run_id}/world",
    response_model=WorldSnapshotResponse,
    summary="获取世界快照",
    description="获取模拟世界的实时快照，包括地点、agent 分布和最近事件",
    responses={
        **COMMON_RESPONSES,
        200: {"description": "世界快照", "model": WorldSnapshotResponse},
    },
)
async def get_world_snapshot(
    run_id: UUID,
    session: AsyncSession = Depends(get_db_session),
) -> WorldSnapshotResponse:
    run = await RunRepository(session).get(str(run_id))
    if run is None:
        return await _load_world_snapshot(session, run_id)
    key = f"{world_snapshot_key(str(run_id))}:{run.current_tick}:{run.status}"
    validate_run_configuration(run)
    with frozen_run(run):
        return await WORLD_READ_CACHE.get_or_load(
            key, lambda: _load_world_snapshot(session, run_id)
        )


async def _load_world_snapshot(session: AsyncSession, run_id: UUID) -> WorldSnapshotResponse:
    logger.debug(f"Getting world snapshot for run {run_id}")
    snapshot_data = await load_world_snapshot_data(
        session,
        str(run_id),
        event_limit=WORLD_RECENT_EVENT_LIMIT,
    )
    run = snapshot_data.run
    if run is None:
        raise api_error(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found",
            code="RUN_NOT_FOUND",
            context={"run_id": str(run_id)},
        )
    agents = snapshot_data.agents
    locations = snapshot_data.locations
    events = snapshot_data.events
    stats = snapshot_data.stats
    director_total = stats.director_total
    director_executed = stats.director_executed
    all_time_event_counts = stats.event_counts
    token_totals = stats.token_totals

    world_time = get_run_world_time(run)
    spatial_manifest = load_world_map_manifest_for_scenario(run.scenario_type)
    topology = build_authoritative_world_map(
        locations,
        town=(run.metadata_json or {}).get("town_society"),
        scenario_id=run.scenario_type,
        run_id=str(run.id),
    )
    locations_by_id = {location.id: location for location in locations}
    semantic_locations = {
        location.id: location
        for location in (spatial_manifest.locations if spatial_manifest else [])
    }
    semantic_zone_by_location = {
        zone.location_id: zone.id for zone in (spatial_manifest.zones if spatial_manifest else [])
    }
    semantic_slots = {
        slot.id: slot for slot in (spatial_manifest.interaction_slots if spatial_manifest else [])
    }
    semantic_objects = {
        item.id: item for item in (spatial_manifest.interactables if spatial_manifest else [])
    }
    agent_summaries = {}
    for agent in agents:
        movement = AgentMovementState.from_dict(agent.movement)
        activity = ActivityInstance.from_dict(agent.activity)
        movement_payload = (
            movement.to_dict(world_time=world_time, tick_no=run.current_tick) if movement else None
        )
        position_meters = None
        facing_radians = 0.0
        if movement is not None:
            position_meters = resolve_movement_position(
                movement,
                topology,
                movement.progress_at(world_time, run.current_tick),
            )
        claimed_slot = next(
            (
                semantic_slots[resource_id]
                for resource_id in (activity.claimed_resource_ids if activity else ())
                if resource_id in semantic_slots
            ),
            None,
        )
        presentation_slot = claimed_slot
        if (
            presentation_slot is None
            and activity is not None
            and activity.status == "waiting_for_resource"
            and activity.current_step is not None
            and activity.queue_position is not None
        ):
            awaited_slot = next(
                (
                    semantic_slots[resource_id]
                    for resource_id in activity.current_step.candidate_resource_ids
                    if resource_id in semantic_slots
                ),
                None,
            )
            if awaited_slot is not None:
                queue_slots = sorted(
                    (
                        slot
                        for slot in semantic_slots.values()
                        if slot.object_id == awaited_slot.object_id and slot.kind == "queue"
                    ),
                    key=lambda slot: slot.id,
                )
                if queue_slots:
                    presentation_slot = queue_slots[
                        min(activity.queue_position - 1, len(queue_slots) - 1)
                    ]
        activity_zone_id = None
        if presentation_slot is not None:
            presentation_object = semantic_objects.get(presentation_slot.object_id)
            activity_zone_id = (
                presentation_object.zone_id if presentation_object is not None else None
            )
        if movement is None and presentation_slot is not None:
            position_meters = presentation_slot.position
            facing_radians = radians(presentation_slot.rotation_y_degrees)
        if (
            movement is None
            and activity is not None
            and activity.status == "paused"
            and activity.paused_position_meters is not None
        ):
            position_meters = activity.paused_position_meters
        canonical_location_id = _canonical_location_id(agent.current_location_id, str(run.id))
        semantic_location = semantic_locations.get(canonical_location_id)
        if position_meters is None and semantic_location is not None:
            position_meters = semantic_location.position
        elif position_meters is None and agent.current_location_id in locations_by_id:
            location = locations_by_id[agent.current_location_id]
            position_meters = (float(location.x), 0.0, float(location.y))
        config_id = get_agent_config_id(agent.profile)
        agent_summaries[agent.id] = AgentSummaryResponse(
            id=agent.id,
            name=agent.name,
            occupation=agent.occupation,
            current_goal=agent.current_goal,
            room_id=current_room(agent),
            current_location_id=None if movement else agent.current_location_id,
            movement=movement_payload,
            activity=activity.to_dict(world_time=world_time) if activity else None,
            position_meters=position_meters,
            facing_radians=facing_radians,
            zone_id=(
                activity.zone_id
                if activity is not None and activity.zone_id is not None
                else activity_zone_id or semantic_zone_by_location.get(canonical_location_id)
            ),
            status=agent.status or {},
            profile={k: v for k, v in (agent.profile or {}).items() if k != "home_room"},
            config_id=config_id,
            visual_asset_id=resolve_visual_asset_id_for_scenario(
                run.scenario_type,
                (agent.profile or {}).get("appearance", config_id)
                if (agent.profile or {}).get("tier") == "ordinary"
                else config_id,
            ),
        )

    activities_by_agent_id = {
        agent.id: activity
        for agent in agents
        if (activity := ActivityInstance.from_dict(agent.activity)) is not None
        and activity.is_active
    }
    object_states = []
    for resource_id, slot in sorted(semantic_slots.items()):
        interactable = semantic_objects.get(slot.object_id)
        if interactable is None:
            continue
        occupants = sorted(
            agent_id
            for agent_id, activity in activities_by_agent_id.items()
            if resource_id in activity.claimed_resource_ids
        )
        queued = sorted(
            (
                (activity.started_at_world_time, agent_id)
                for agent_id, activity in activities_by_agent_id.items()
                if activity.status == "waiting_for_resource"
                and activity.current_step is not None
                and resource_id in activity.current_step.candidate_resource_ids
            )
        )
        waiting = [agent_id for _started_at, agent_id in queued]
        rooms = {agent_summaries[who].room_id for who in occupants + waiting}
        for room in sorted(rooms or {None}, key=lambda unit: unit or ""):
            object_states.append(
                WorldObjectStateResponse(
                    resource_id=resource_id,
                    room_id=room,
                    object_id=slot.object_id,
                    object_type=interactable.type,
                    slot_kind=slot.kind,
                    location_id=interactable.location_id,
                    zone_id=interactable.zone_id,
                    capacity=slot.capacity,
                    occupant_agent_ids=[a for a in occupants if agent_summaries[a].room_id == room],
                    queue_agent_ids=[a for a in waiting if agent_summaries[a].room_id == room],
                )
            )
    occupants_by_location = build_occupants_by_location(agents)
    effects = (run.metadata_json or {}).get("world_effects") or {}
    outages = active_effect_location_ids(run.current_tick, effects.get("power_outages"))
    closures = active_effect_location_ids(run.current_tick, effects.get("location_shutdowns"))
    locations_payload = [
        WorldLocationResponse(
            power_outage=location.id in outages,
            closed_by_director=location.id in closures,
            id=location.id,
            name=location.name,
            location_type=location.location_type,
            x=location.x,
            y=location.y,
            capacity=location.capacity,
            occupants=[
                agent_summaries[agent.id] for agent in occupants_by_location.get(location.id, [])
            ],
        )
        for location in locations
    ]

    agent_name_map, location_name_map = build_name_maps(agents, locations)
    conversations = build_conversation_presentations(events, agent_name_map)

    social_speech_count = all_time_event_counts.get("speech", 0) + all_time_event_counts.get(
        "talk", 0
    )
    logger.debug(
        f"World snapshot retrieved for run {run_id}: "
        f"agents={len(agents)}, locations={len(locations)}, events={len(events)}, "
        f"director_stats={director_executed}/{director_total}"
    )
    clock = build_world_clock(world_time)
    run_payload = build_run_snapshot(run)
    town = (run.metadata_json or {}).get("town_society")
    return WorldSnapshotResponse(
        town_society=TownSociety.model_validate(
            {**town, "residents": list(town["residents"].values())}
        )
        if town
        else None,
        run=run_payload,
        world_clock=clock,
        tick=run.current_tick,
        world_time=clock.iso,
        run_status=run.status,
        simulation_speed=run_payload.simulation_speed,
        scenario_id=run.scenario_type,
        subject_agent_id=resolve_subject_agent_id(agents, run.scenario_type),
        agents=list(agent_summaries.values()),
        locations=locations_payload,
        map_id=spatial_manifest.map_id if spatial_manifest else None,
        map_content_hash=spatial_manifest.content_hash if spatial_manifest else None,
        navigation=WorldMapTopologyResponse(**topology.to_dict()),
        object_states=object_states,
        conversations=conversations,
        recent_events=[
            build_world_event_response(event, agent_name_map, location_name_map)
            for event in events
            if event.visibility == "public"
        ],
        director_stats=WorldDirectorStatsResponse(
            total=director_total,
            executed=director_executed,
            execution_rate=round((director_executed / director_total) * 100)
            if director_total > 0
            else 0,
        ),
        daily_stats=WorldDailyStatsResponse(
            talk_count=social_speech_count,
            move_count=all_time_event_counts.get("move", 0),
            rejection_count=all_time_event_counts.get("move_rejected", 0)
            + all_time_event_counts.get("talk_rejected", 0),
            total_input_tokens=token_totals.get("input_tokens", 0),
            total_output_tokens=token_totals.get("output_tokens", 0),
            total_reasoning_tokens=token_totals.get("reasoning_tokens", 0),
            total_cache_read_tokens=token_totals.get("cache_read_tokens", 0),
            total_cache_creation_tokens=token_totals.get("cache_creation_tokens", 0),
            total_cost_usd=token_totals.get("total_cost_usd", 0.0),
            llm_provider=token_totals.get("provider"),
            llm_model=token_totals.get("model"),
        ),
        health_metrics_config=_build_health_metrics_config(run.scenario_type),
        ui_config=_build_world_ui_config(run.scenario_type),
    )


@router.get(
    "/{run_id}/market",
    response_model=RunMarketResponse,
    summary="获取市场经济状态",
    description="返回 run 内全部资产与挂牌（含成交历史），供导演控制台资产卡与市场视图使用。",
    responses={
        **COMMON_RESPONSES,
        200: {"description": "资产与挂牌", "model": RunMarketResponse},
    },
)
async def get_run_market(
    run_id: str,
    session: AsyncSession = Depends(get_db_session),
) -> RunMarketResponse:
    run = await RunRepository(session).get(run_id)
    if run is None:
        raise api_error(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found",
            code="RUN_NOT_FOUND",
            context={"run_id": run_id},
        )
    assets = await AssetRepository(session).list_for_run(run_id)
    listings = await MarketListingRepository(session).list_for_run(run_id)
    asset_by_id = {asset.id: asset for asset in assets}
    return RunMarketResponse(
        run_id=run_id,
        assets=[
            MarketAssetResponse(
                id=asset.id,
                kind=asset.kind,
                name=asset.name,
                owner_agent_id=asset.owner_agent_id,
                location_id=asset.location_id,
                attributes=asset.attributes_json or {},
                acquired_tick=asset.acquired_tick,
                acquisition_reason=asset.acquisition_reason,
            )
            for asset in assets
        ],
        listings=[
            MarketListingResponse(
                id=listing.id,
                asset_id=listing.asset_id,
                asset_kind=asset_by_id[listing.asset_id].kind
                if listing.asset_id in asset_by_id
                else None,
                asset_name=asset_by_id[listing.asset_id].name
                if listing.asset_id in asset_by_id
                else None,
                seller_agent_id=listing.seller_agent_id,
                asking_price_cents=listing.asking_price_cents,
                asking_price=listing.asking_price_cents / 100,
                status=listing.status,
                created_tick=listing.created_tick,
                sold_tick=listing.sold_tick,
                sold_price_cents=listing.sold_price_cents,
                sold_price=(
                    listing.sold_price_cents / 100 if listing.sold_price_cents is not None else None
                ),
                buyer_agent_id=listing.buyer_agent_id,
            )
            for listing in listings
        ],
    )
