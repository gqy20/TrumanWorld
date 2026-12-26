from fastapi import APIRouter

from app.api.routes import (
    agents,
    app_settings,
    health,
    metrics,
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
api_router.include_router(runs.router, prefix="/runs", tags=["runs"])
api_router.include_router(run_world.router, prefix="/runs", tags=["world"])
api_router.include_router(run_director.router, prefix="/runs", tags=["director"])
api_router.include_router(run_interventions.router, prefix="/runs", tags=["director"])
api_router.include_router(agents.router, prefix="/runs/{run_id}/agents", tags=["agents"])
