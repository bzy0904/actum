"""请求上下文中间件：生成/透传请求 ID，并在会话签发或续期时写回 Cookie。"""

import re
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import (
    SESSION_COOKIE_NAME,
    SESSION_COOKIE_SECURE,
    SESSION_TTL_DAYS,
)

# 合法 X-Request-ID：8–64 位字母、数字、点、下划线或连字符
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_COOKIE_MAX_AGE = SESSION_TTL_DAYS * 24 * 60 * 60


def _resolve_request_id(request: Request) -> str:
    incoming = request.headers.get("X-Request-ID", "")
    if _REQUEST_ID_PATTERN.fullmatch(incoming):
        return incoming
    return uuid.uuid4().hex


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request.state.request_id = _resolve_request_id(request)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id

        ctx = getattr(request.state, "session_ctx", None)
        if ctx is not None and ctx.set_cookie:
            response.set_cookie(
                key=SESSION_COOKIE_NAME,
                value=ctx.token,
                max_age=_COOKIE_MAX_AGE,
                path="/",
                httponly=True,
                samesite="lax",
                secure=SESSION_COOKIE_SECURE,
            )
            # 身份响应不得被共享缓存保存
            response.headers["Cache-Control"] = "no-store"
        return response
