import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.ai import router as ai_router
from app.api.auth import router as auth_router
from app.api.decisions import router as decisions_router
from app.api.growth_cards import router as growth_cards_router
from app.api.health import router as health_router
from app.api.progress import router as progress_router
from app.api.todos import router as todos_router
from app.core.config import APP_NAME, CORS_ALLOWED_ORIGINS, ROOT_DIR
from app.core.errors import (
    BAD_REQUEST,
    INTERNAL_ERROR,
    VALIDATION_ERROR,
    ApiError,
)
from app.core.middleware import RequestContextMiddleware

logger = logging.getLogger("shinian")

app = FastAPI(title=APP_NAME, version="0.1.0")

# 中间件顺序：最后添加的最先执行；CORS 需包住请求上下文，保证错误响应也带 CORS 头
app.add_middleware(RequestContextMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Idempotency-Key", "If-Match", "X-Request-ID"],
    expose_headers=["X-Request-ID", "ETag"],
    max_age=600,
)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(todos_router)
app.include_router(progress_router)
app.include_router(decisions_router)
app.include_router(growth_cards_router)
app.include_router(ai_router)

# 生产环境由同一进程托管前端构建产物：前后端同源，避免跨域与 Cookie 配置问题。
# 构建产物不存在时（本地只跑后端）自动跳过，不影响开发流程。
STATIC_DIR = Path(os.getenv("STATIC_DIR", str(ROOT_DIR / "frontend" / "dist")))
_ASSETS_DIR = STATIC_DIR / "assets"

if _ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=_ASSETS_DIR), name="assets")

if (STATIC_DIR / "index.html").is_file():

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> FileResponse:
        """History 模式路由回退；/api 前缀仍按接口 404 返回，不返回页面。"""
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        if full_path:
            target = (STATIC_DIR / full_path).resolve()
            if target.is_file() and STATIC_DIR.resolve() in target.parents:
                return FileResponse(target)
        return FileResponse(STATIC_DIR / "index.html")


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: dict | None = None,
) -> JSONResponse:
    error: dict = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return JSONResponse(
        status_code=status_code,
        content={
            "success": False,
            "data": None,
            "error": error,
            "request_id": getattr(request.state, "request_id", "") or "",
        },
    )


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    return _error_response(request, exc.status_code, exc.code, exc.message, exc.details)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    if any(error.get("type") == "json_invalid" for error in exc.errors()):
        return _error_response(request, 400, BAD_REQUEST, "请求格式不正确")
    return _error_response(request, 422, VALIDATION_ERROR, "请求参数不正确")


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    code_map = {400: BAD_REQUEST, 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
    code = code_map.get(exc.status_code, "HTTP_ERROR")
    message = exc.detail if isinstance(exc.detail, str) else "请求无法完成"
    return _error_response(request, exc.status_code, code, message)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception(
        "unhandled error request_id=%s path=%s",
        getattr(request.state, "request_id", ""),
        request.url.path,
    )
    return _error_response(request, 500, INTERNAL_ERROR, "服务端暂时无法完成请求")
