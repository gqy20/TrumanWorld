"""单机打包模式：由 FastAPI 同端口托管静态前端（Next 静态导出产物）。

路由匹配顺序：API 路由在前，catch-all 在后。动态路由（/runs/[id]/...）
在导出时生成为 /runs/local/... 模板文件，运行时把动态段替换回 "local" 找到模板。
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from fastapi.responses import FileResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

if TYPE_CHECKING:
    from fastapi import FastAPI

_TEMPLATE_SEGMENT = "local"


def mount_static_site(app: FastAPI, static_dir: Path) -> None:
    static_dir = static_dir.resolve()

    def _safe_resolve(*parts: object) -> Path | None:
        candidate = static_dir.joinpath(*[str(p) for p in parts])
        try:
            resolved = candidate.resolve()
        except OSError:
            return None
        if not resolved.is_relative_to(static_dir) or not resolved.is_file():
            return None
        return resolved

    @app.get("/{path:path}", include_in_schema=False)
    async def serve_static_site(path: str) -> FileResponse:
        segments = path.split("/")
        if any(seg in ("..", "") for seg in segments[:-1]) or ".." in segments:
            raise StarletteHTTPException(status_code=404)

        # 1) 精确文件  2) <path>.html  3) <path>/index.html
        for candidate in (
            _safe_resolve(path),
            _safe_resolve(f"{path}.html"),
            _safe_resolve(path, "index.html") if path else _safe_resolve("index.html"),
        ):
            if candidate is not None:
                return FileResponse(candidate)

        # 4) 动态路由模板：枚举把哪些段替换成 "local"（页面段数 <= 4，组合数很小）
        dynamic = [seg for seg in segments if seg]
        for mask in range(1, 1 << len(dynamic)):
            mapped = [
                _TEMPLATE_SEGMENT if (mask >> i) & 1 else seg for i, seg in enumerate(dynamic)
            ]
            candidate = _safe_resolve("/".join(mapped) + ".html")
            if candidate is not None:
                return FileResponse(candidate)

        # 5) 兜底 404 页
        fallback = _safe_resolve("404.html")
        if fallback is not None:
            return FileResponse(fallback, status_code=404)
        raise StarletteHTTPException(status_code=404)
