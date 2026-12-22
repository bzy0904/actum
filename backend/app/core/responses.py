"""统一响应构造：成功响应统一包装，失败响应由异常处理器生成。"""

from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse


def get_request_id(request: Request) -> str:
    """优先使用中间件写入的请求 ID；缺失时返回空串（处理器会兜底）。"""
    return getattr(request.state, "request_id", "") or ""


def success_response(
    data: Any,
    request: Request,
    status_code: int = 200,
    etag: str | None = None,
) -> JSONResponse:
    headers: dict[str, str] = {}
    if etag is not None:
        headers["ETag"] = etag
    return JSONResponse(
        status_code=status_code,
        content={
            "success": True,
            "data": data,
            "error": None,
            "request_id": get_request_id(request),
        },
        headers=headers,
    )
