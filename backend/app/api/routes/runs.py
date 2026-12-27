from datetime import datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, status

from app.api.errors import api_error
from app.api.auth import require_demo_admin_access
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.simulation import (
    COMMON_RESPONSES,
    ManualActionRequest,
    ManualActionResultResponse,
    ManualTickResponse,
    RunCreateRequest,
    RunDetailResponse,
    RunResponse,
    SimulationSpeedRequest,
    StatusResponse,
    TickResponse,
)
from app.cognition.registry import get_cognition_registry
from app.infra.db import get_db_session
from app.infra.logging import get_logger
from app.scenario.bundle_registry import get_scenario_bundle_registry, resolve_default_scenario_id
from app.scenario.factory import create_scenario
from app.infra.read_cache import invalidate_world_reads
from app.infra.settings import get_settings
from app.scenario.run_snapshot import freeze_configuration, frozen_run, snapshot_summary
from app.sim.run_lifecycle import ensure_run_started, pause_run_execution
from app.sim.errors import TickInProgressError
from app.sim.scheduler import get_scheduler
from app.sim.service import SimulationService
from app.sim.action_resolver import ActionIntent
from app.store.models import Agent, Event, Location, SimulationRun
from app.store.repositories import RunRepository

router = APIRouter()
logger = get_logger(__name__)


def build_run_payload(run: SimulationRun) -> dict[str, str | int | float | bool | datetime | None]:
    metadata = run.metadata_json or {}
    return {
        "id": run.id,
        "name": run.name,
        "status": run.status,
        "scenario_type": run.scenario_type,
        "current_tick": run.current_tick,
        "tick_minutes": run.tick_minutes,
        "simulation_speed": float(metadata.get("simulation_speed", 1.0)),
        "was_running_before_restart": run.was_running_before_restart,
        "started_at": run.started_at,
        "elapsed_seconds": run.elapsed_seconds or 0,
        "created_at": run.created_at,
    }


def build_run_response(run: SimulationRun, **counts: int) -> RunResponse:
    return RunResponse(**build_run_payload(run), **counts)


def build_run_detail_response(run: SimulationRun) -> RunDetailResponse:
    return RunDetailResponse(**build_run_payload(run))


async def get_required_run(session: AsyncSession, run_id: UUID) -> SimulationRun:
    repo = RunRepository(session)
    run = await repo.get(str(run_id))
    if run is None:
        raise api_error(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found",
            code="RUN_NOT_FOUND",
            context={"run_id": str(run_id)},
        )
    return run


def validate_run_configuration(run: SimulationRun) -> None:
    if snapshot_summary(run)["status"] == "invalid":
        raise api_error(
            status_code=status.HTTP_409_CONFLICT,
            detail="Missing or invalid run snapshot. Create a new run or restore its original snapshot.",
            code="RUN_CONFIGURATION_INVALID",
            context={"run_id": run.id},
        )


async def start_run_and_refresh(session: AsyncSession, run: SimulationRun) -> RunResponse:
    repo = RunRepository(session)
    validate_run_configuration(run)
    updated = await ensure_run_started(session, run)
    await repo.clear_was_running_flag(updated)
    refreshed = await repo.get(updated.id)
    return build_run_response(refreshed or updated)


async def cleanup_run_runtime_resources(run_id: str) -> None:
    scheduler = get_scheduler()
    await scheduler.stop_run(run_id)
    await get_cognition_registry().cleanup_run(run_id)
    invalidate_world_reads(run_id)


@router.post(
    "",
    response_model=RunResponse,
    summary="创建新运行",
    description="创建一个新的 AI 模拟运行，可选择填充演示数据并控制是否立即启动",
    responses={
        **COMMON_RESPONSES,
        201: {"description": "运行创建成功", "model": RunResponse},
    },
)
async def create_run(
    payload: RunCreateRequest,
    _: None = Depends(require_demo_admin_access),
    session: AsyncSession = Depends(get_db_session),
) -> RunResponse:
    logger.info(f"Creating new run: {payload.name}")
    scenario_type = payload.scenario_type or resolve_default_scenario_id()
    scenario_bundle = get_scenario_bundle_registry().get_bundle(scenario_type)
    if scenario_bundle is None:
        raise api_error(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown scenario_type: {scenario_type}",
            code="SCENARIO_TYPE_INVALID",
            context={"scenario_type": scenario_type},
        )
    repo = RunRepository(session)
    run = SimulationRun(
        id=str(uuid4()),
        name=payload.name,
        # The lifecycle service owns the transition to running so started_at is
        # always recorded together with the externally visible status.
        status="created",
        scenario_type=scenario_type,
        tick_minutes=payload.tick_minutes,
        world_seed=get_settings().world_seed,
    )
    if payload.ordinary_residents:
        if scenario_type != "narrative_world" or not payload.seed_demo:
            raise api_error(
                status_code=400,
                detail="Extra residents require the seeded town",
                code="INVALID_POPULATION",
                context={"scenario_type": scenario_type},
            )
        run.metadata_json = {"ordinary_residents": payload.ordinary_residents}
    freeze_configuration(run, scenario_bundle.root)
    created = await repo.create(run)
    logger.info(
        f"Run created: id={created.id}, name={created.name}, auto_start={payload.auto_start}"
    )

    if payload.seed_demo:
        logger.debug(f"Seeding demo data for run {created.id}")
        with frozen_run(created):
            service = SimulationService(
                session,
                scenario=create_scenario(created.scenario_type, session),
            )
            await service.seed_demo_run(created.id)
        logger.info(f"Demo data seeded for run {created.id}")

    if payload.auto_start:
        created = await ensure_run_started(session, created)
    return build_run_response(created)


@router.get(
    "",
    response_model=list[RunResponse],
    summary="列出所有运行",
    description="获取所有模拟运行的列表",
    responses={
        **COMMON_RESPONSES,
        200: {"description": "运行列表", "model": list[RunResponse]},
    },
)
async def list_runs(
    session: AsyncSession = Depends(get_db_session),
) -> list[RunResponse]:
    logger.debug("Listing all runs")
    agent_counts = (
        select(
            Agent.run_id.label("run_id"),
            func.count(Agent.id).label("agent_count"),
        )
        .group_by(Agent.run_id)
        .subquery()
    )
    location_counts = (
        select(
            Location.run_id.label("run_id"),
            func.count(Location.id).label("location_count"),
        )
        .group_by(Location.run_id)
        .subquery()
    )
    event_counts = (
        select(
            Event.run_id.label("run_id"),
            func.count(Event.id).label("event_count"),
        )
        .group_by(Event.run_id)
        .subquery()
    )
    result = await session.execute(
        select(
            SimulationRun,
            func.coalesce(agent_counts.c.agent_count, 0),
            func.coalesce(location_counts.c.location_count, 0),
            func.coalesce(event_counts.c.event_count, 0),
        )
        .outerjoin(agent_counts, agent_counts.c.run_id == SimulationRun.id)
        .outerjoin(location_counts, location_counts.c.run_id == SimulationRun.id)
        .outerjoin(event_counts, event_counts.c.run_id == SimulationRun.id)
        .order_by(SimulationRun.updated_at.desc(), SimulationRun.created_at.desc())
        .limit(20)
    )
    rows = result.all()
    logger.debug(f"Found {len(rows)} runs")
    return [
        build_run_response(
            run,
            agent_count=agent_count,
            location_count=location_count,
            event_count=event_count,
        )
        for run, agent_count, location_count, event_count in rows
    ]


@router.post(
    "/restore-all",
    response_model=list[RunResponse],
    summary="恢复所有重启前的运行",
    description="恢复服务重启前正在运行的所有模拟运行，自动启动 tick 调度",
)
async def restore_all_runs(
    _: None = Depends(require_demo_admin_access),
    session: AsyncSession = Depends(get_db_session),
) -> list[RunResponse]:
    logger.info("Restore all runs requested")
    repo = RunRepository(session)
    runs_to_restore = await repo.list_runs_to_restore()

    if not runs_to_restore:
        logger.info("No runs to restore")
        return []

    restored: list[RunResponse] = []
    for run in runs_to_restore:
        try:
            updated = await ensure_run_started(session, run)
            await repo.clear_was_running_flag(updated)
            refreshed = await repo.get(updated.id)
            if refreshed is not None:
                restored.append(build_run_response(refreshed))
        except Exception as exc:
            logger.error(f"Failed to restore run {run.id}: {exc}")

    logger.info(f"Restored {len(restored)} runs")
    return restored


@router.post(
    "/{run_id}/start",
    response_model=RunResponse,
    summary="启动运行",
    description="启动模拟运行，开始自动 tick 调度",
)
async def start_run(
    run_id: UUID,
    _: None = Depends(require_demo_admin_access),
    session: AsyncSession = Depends(get_db_session),
) -> RunResponse:
    run = await get_required_run(session, run_id)
    return await start_run_and_refresh(session, run)


@router.post(
    "/{run_id}/pause",
    response_model=RunResponse,
    summary="暂停运行",
    description="暂停模拟运行，停止 tick 调度",
)
async def pause_run(
    run_id: UUID,
    _: None = Depends(require_demo_admin_access),
    session: AsyncSession = Depends(get_db_session),
) -> RunResponse:
    repo = RunRepository(session)
    run = await get_required_run(session, run_id)
    await pause_run_execution(str(run_id))
    updated = await repo.update_status(run, "paused")
    invalidate_world_reads(str(run_id))
    return build_run_response(updated)


@router.post(
    "/{run_id}/resume",
    response_model=RunResponse,
    summary="恢复运行",
    description="恢复已暂停的模拟运行",
)
async def resume_run(
    run_id: UUID,
    _: None = Depends(require_demo_admin_access),
    session: AsyncSession = Depends(get_db_session),
) -> RunResponse:
    run = await get_required_run(session, run_id)
    return await start_run_and_refresh(session, run)


@router.post(
    "/{run_id}/simulation-speed",
    response_model=RunResponse,
    summary="设置模拟速度",
    description="更新模拟速度倍率；运行中的调度器会原子重启，世界事件顺序保持不变",
)
async def set_simulation_speed(
    run_id: UUID,
    payload: SimulationSpeedRequest,
    _: None = Depends(require_demo_admin_access),
    session: AsyncSession = Depends(get_db_session),
) -> RunResponse:
    run = await get_required_run(session, run_id)
    validate_run_configuration(run)
    metadata = dict(run.metadata_json or {})
    metadata["simulation_speed"] = payload.multiplier
    run.metadata_json = metadata
    await session.commit()
    invalidate_world_reads(str(run_id))
    await session.refresh(run)

    scheduler = get_scheduler()
    if scheduler.is_running(str(run_id)):
        await scheduler.stop_run(str(run_id))
        run = await ensure_run_started(session, run)
    return build_run_response(run)


@router.post(
    "/{run_id}/tick",
    response_model=TickResponse,
    summary="推进 Tick",
    description="手动推进模拟运行的一个 tick，执行 agent 动作和世界更新",
)
async def advance_run_tick(
    run_id: UUID,
    _: None = Depends(require_demo_admin_access),
    session: AsyncSession = Depends(get_db_session),
) -> TickResponse:
    logger.info(f"Advancing tick for run {run_id}")
    run = await get_required_run(session, run_id)
    validate_run_configuration(run)
    if run.status == "created":
        run = await RunRepository(session).update_status(run, "paused")

    with frozen_run(run):
        service = SimulationService(session)
    try:
        result = await service.run_tick(str(run_id))
    except TickInProgressError as exc:
        raise api_error(
            status_code=status.HTTP_409_CONFLICT,
            detail="A tick is already in progress for this run",
            code="RUN_TICK_IN_PROGRESS",
            context={"run_id": exc.run_id},
        ) from exc
    logger.info(
        f"Tick {result.tick_no} completed: "
        f"accepted={len(result.accepted)}, rejected={len(result.rejected)}"
    )
    return TickResponse(
        run_id=str(run_id),
        tick_no=result.tick_no,
        accepted_count=len(result.accepted),
        rejected_count=len(result.rejected),
    )


@router.post(
    "/{run_id}/actions",
    response_model=ManualTickResponse,
    summary="执行调试动作并推进 Tick",
    description="在非运行状态下执行一个明确 Agent 动作；该操作会推进一次世界时钟。",
)
async def execute_manual_action(
    run_id: UUID,
    payload: ManualActionRequest,
    _: None = Depends(require_demo_admin_access),
    session: AsyncSession = Depends(get_db_session),
) -> ManualTickResponse:
    run = await get_required_run(session, run_id)
    validate_run_configuration(run)
    if run.status == "running":
        raise api_error(
            status_code=status.HTTP_409_CONFLICT,
            detail="Pause the run before executing a manual action",
            code="RUN_MUST_BE_INACTIVE",
            context={"run_id": str(run_id), "status": run.status},
        )
    if run.status == "created":
        run = await RunRepository(session).update_status(run, "paused")
    agent = await session.get(Agent, payload.agent_id)
    if agent is None or agent.run_id != str(run_id):
        raise api_error(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found",
            code="AGENT_NOT_FOUND",
            context={"run_id": str(run_id), "agent_id": payload.agent_id},
        )
    if payload.target_agent_id is not None:
        target_agent = await session.get(Agent, payload.target_agent_id)
        if target_agent is None or target_agent.run_id != str(run_id):
            raise api_error(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Target agent not found",
                code="TARGET_AGENT_NOT_FOUND",
                context={"run_id": str(run_id), "agent_id": payload.target_agent_id},
            )
    if payload.target_location_id is not None:
        target_location = await session.get(Location, payload.target_location_id)
        if target_location is None or target_location.run_id != str(run_id):
            raise api_error(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Target location not found",
                code="TARGET_LOCATION_NOT_FOUND",
                context={"run_id": str(run_id), "location_id": payload.target_location_id},
            )
    with frozen_run(run):
        service = SimulationService(session)
    try:
        result = await service.run_tick(
            str(run_id),
            intents=[
                ActionIntent(
                    agent_id=payload.agent_id,
                    action_type=payload.action_type,
                    target_location_id=payload.target_location_id,
                    target_agent_id=payload.target_agent_id,
                    payload=payload.payload,
                )
            ],
        )
    except TickInProgressError as exc:
        raise api_error(
            status_code=status.HTTP_409_CONFLICT,
            detail="A tick is already in progress for this run",
            code="RUN_TICK_IN_PROGRESS",
            context={"run_id": exc.run_id},
        ) from exc

    def present(item) -> ManualActionResultResponse:
        return ManualActionResultResponse(
            accepted=item.accepted,
            action_type=item.action_type,
            reason=item.reason,
            event_payload=item.event_payload,
        )

    return ManualTickResponse(
        run_id=str(run_id),
        tick_no=result.tick_no,
        world_time=result.world_time,
        accepted=[present(item) for item in result.accepted],
        rejected=[present(item) for item in result.rejected],
    )


@router.get(
    "/{run_id}",
    response_model=RunDetailResponse,
    summary="获取运行详情",
    description="获取指定模拟运行的详细状态信息",
)
async def get_run(
    run_id: UUID,
    session: AsyncSession = Depends(get_db_session),
) -> RunDetailResponse:
    return build_run_detail_response(await get_required_run(session, run_id))


@router.delete(
    "/{run_id}",
    response_model=StatusResponse,
    summary="删除运行",
    description="""
**删除模拟运行**

删除指定运行及其所有关联数据（agents、locations、events、memories、relationships）。

这是一个破坏性操作，无法撤销。
    """,
)
async def delete_run(
    run_id: UUID,
    _: None = Depends(require_demo_admin_access),
    session: AsyncSession = Depends(get_db_session),
) -> StatusResponse:
    logger.info(f"Deleting run: {run_id}")
    run_id_str = str(run_id)
    await cleanup_run_runtime_resources(run_id_str)

    repo = RunRepository(session)
    run = await repo.get(run_id_str)
    if run is None:
        raise api_error(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found",
            code="RUN_NOT_FOUND",
            context={"run_id": run_id_str},
        )

    await repo.delete_with_related(run)
    logger.info(f"Run deleted: {run_id}")
    return StatusResponse(run_id=run_id_str, status="deleted")
