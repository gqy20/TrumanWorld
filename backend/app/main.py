from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.router import api_router
from app.api.errors import default_error_code
from app.api.schemas.simulation import ErrorResponse, ValidationErrorResponse
from app.infra.db import get_db_session_context
from app.infra.logging import get_logger, info, reset_request_id, set_request_id
from app.infra.metrics import observe_database_operation, observe_http_request
from app.infra.settings import get_settings
from app.infra.sql_observability import track_sql_queries
from app.store.repositories import RunRepository

logger = get_logger(__name__)
REQUEST_ID_HEADER = "x-request-id"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler for startup and shutdown events."""
    # Startup: 单机 SQLite 模式先建表（幂等），再重置 running 状态
    try:
        from app.infra.db import ensure_sqlite_schema

        await ensure_sqlite_schema()
    except Exception:
        logger.exception("Failed to ensure sqlite schema", extra={"event": "startup_error"})

    # Startup: Reset all running runs to paused
    info("Application starting up, checking for running runs...")
    try:
        async for session in get_db_session_context():
            repo = RunRepository(session)
            reset_runs = await repo.reset_running_on_startup()
            if reset_runs:
                info(
                    f"Reset {len(reset_runs)} running runs to paused (marked for restore): "
                    f"{[r.id for r in reset_runs]}"
                )
            break  # Only need one session
    except Exception:
        logger.exception(
            "Failed to reset running runs on startup", extra={"event": "startup_error"}
        )

    yield  # Application runs here

    # Shutdown: cleanup if needed
    info("Application shutting down")
    try:
        from app.sim.scheduler import get_scheduler

        await get_scheduler().stop_all()
    except Exception:
        logger.exception("Failed to stop scheduler on shutdown", extra={"event": "shutdown_error"})

    try:
        from app.cognition.registry import get_cognition_registry

        await get_cognition_registry().cleanup()
    except Exception:
        logger.exception(
            "Failed to close connection pool on shutdown",
            extra={"event": "shutdown_error"},
        )


def create_app() -> FastAPI:
    settings = get_settings()

    info(f"Starting Narrative World API in {settings.app_env} mode")
    info(f"Log level: {settings.log_level}")
    info(f"CORS allowed origins: {settings.cors_allowed_origins}")

    app = FastAPI(
        title="Narrative World API",
        version="0.1.0",
        lifespan=lifespan,
        description="""
## Narrative World - 你是导演

你只能观察、记录、注入事件——**不能操控任何人的想法**。

### 核心功能

- **Run 管理**: 创建、启动、暂停、恢复模拟运行
- **Agent 观测**: 查看任意 agent 的状态、记忆、关系和事件
- **时间线**: 获取完整的事件时间线
- **世界快照**: 查看世界状态的实时快照
- **导演系统**: 注入事件影响世界走向

### 技术栈

- **Backend**: Python + FastAPI
- **AI Cognition**: Claude Agent SDK
- **Database**: PostgreSQL + pgvector
- **Cache**: Redis
        """,
        openapi_tags=[
            {
                "name": "health",
                "description": "健康检查接口",
            },
            {
                "name": "runs",
                "description": """
**模拟运行管理**

创建和控制 AI 模拟运行 (Run)，包括：
- 创建新 run（可选填充演示数据）
- 启动/暂停/恢复运行
- 删除 run
- 查看 run 列表和详情
- 推进 tick
                """,
            },
            {
                "name": "agents",
                "description": """
**Agent 观测**

查看模拟运行中的 agent 详细信息：
- 列出所有 agent
- 获取 agent 详情（状态、记忆、关系、事件）
                """,
            },
            {
                "name": "world",
                "description": """
**世界观测**

查看模拟世界的状态：
- 世界快照（地点、agent 分布、统计）
- 事件时间线（支持多维过滤）
- 世界时钟
                """,
            },
            {
                "name": "director",
                "description": """
**导演系统**

作为导演干预模拟世界：
- 查看世界健康度观察
- 查看干预计划明细
- 注入世界事件（活动、关闭、广播、天气变化等）
                """,
            },
            {
                "name": "system",
                "description": """
**系统监控**

查看系统运行状态：
- backend/frontend/postgres 资源占用
- 进程 CPU/内存统计
                """,
            },
            {
                "name": "observability",
                "description": """
**可观测性**

Prometheus 指标暴露，供监控系统抓取。
                """,
            },
        ],
        openapi_url="/api/openapi.json",
        docs_url="/api/docs",
        redoc_url="/api/redoc",
    )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request, exc: StarletteHTTPException):
        detail = exc.detail
        if isinstance(detail, dict) and "detail" in detail:
            payload = ErrorResponse(
                detail=str(detail["detail"]),
                code=str(detail.get("code") or default_error_code(exc.status_code)),
                context=detail.get("context") or {},
            )
            return JSONResponse(status_code=exc.status_code, content=payload.model_dump())
        return await http_exception_handler(request, exc)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_exception(_, exc: RequestValidationError):
        payload = ValidationErrorResponse.model_validate({"detail": exc.errors()})
        return JSONResponse(status_code=422, content=payload.model_dump())

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.settings = settings
    app.include_router(api_router, prefix=settings.api_prefix)

    # 单机打包模式：同端口托管静态前端（API 路由已注册在前，catch-all 兜底其余路径）
    if settings.static_dir is not None:
        from pathlib import Path

        static_dir = Path(settings.static_dir)
        if static_dir.is_dir():
            from app.infra.static_site import mount_static_site

            mount_static_site(app, static_dir)
            info(f"Serving static frontend from: {static_dir}")
        else:
            logger.warning(
                "Static frontend directory not found, serving API only",
                extra={"static_dir": str(static_dir)},
            )

    @app.middleware("http")
    async def request_logging_middleware(request, call_next):
        request_id = request.headers.get(REQUEST_ID_HEADER) or uuid4().hex
        token = set_request_id(request_id)
        started_at = perf_counter()
        status_code = 500

        with track_sql_queries() as database_stats:
            try:
                response = await call_next(request)
                status_code = response.status_code
                return response
            except Exception:
                logger.exception(
                    "Unhandled request error",
                    extra={
                        "event": "http_request_error",
                        "method": request.method,
                        "path": request.url.path,
                        "status_code": status_code,
                    },
                )
                raise
            finally:
                duration_ms = round((perf_counter() - started_at) * 1000, 2)
                # FastAPI 0.141 keeps router prefixes on the matched context.
                route = request.scope.get("fastapi", {}).get(
                    "effective_route_context"
                ) or request.scope.get("route")
                route_name = getattr(route, "name", "unmatched")
                route_template = getattr(route, "path_format", None) or getattr(
                    route, "path", "unmatched"
                )
                operation = f"http.{route_name}"
                observe_database_operation(
                    operation=operation,
                    query_count=database_stats.query_count,
                    duration_seconds=database_stats.duration_seconds,
                )
                observe_http_request(
                    method=request.method,
                    route=route_template,
                    status_code=status_code,
                    duration_seconds=duration_ms / 1000,
                )
                logger.info(
                    "HTTP request completed",
                    extra={
                        "event": "http_request",
                        "method": request.method,
                        "path": request.url.path,
                        "route": route_template,
                        "operation": operation,
                        "status_code": status_code,
                        "duration_ms": duration_ms,
                        "db_query_count": database_stats.query_count,
                        "db_duration_ms": database_stats.duration_ms,
                    },
                )
                if "response" in locals():
                    response.headers[REQUEST_ID_HEADER] = request_id
                reset_request_id(token)

    info(f"API routes registered with prefix: {settings.api_prefix}")
    return app


app = create_app()
