from fastapi import APIRouter, Depends
from app.api.auth import require_trusted_run_client

from app.api.routes import (
    agents,
    app_settings,
    health,
    metrics,
    play,
    run_director,
    run_interventions,
    run_world,
    runs,
    scenarios,
    system,
)

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(metrics.router, tags=["observability"])
api_router.include_router(system.router, tags=["system"])
api_router.include_router(scenarios.router, tags=["scenarios"])
api_router.include_router(app_settings.router, tags=["settings"])
api_router.include_router(play.router, prefix="/runs", tags=["play"])
trusted_runs = APIRouter(dependencies=[Depends(require_trusted_run_client)])
trusted_runs.include_router(runs.router, prefix="/runs", tags=["runs"])
trusted_runs.include_router(run_world.router, prefix="/runs", tags=["world"])
trusted_runs.include_router(run_director.router, prefix="/runs", tags=["director"])
trusted_runs.include_router(run_interventions.router, prefix="/runs", tags=["director"])
trusted_runs.include_router(agents.router, prefix="/runs/{run_id}/agents", tags=["agents"])

api_router.include_router(trusted_runs)
