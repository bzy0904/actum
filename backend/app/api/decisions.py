"""Decision 接口：保存深度抉择快照、历史列表与删除。

三个模式的 AI 调用都要求登录：未登录时返回 401 AUTH_REQUIRED。
Quick 仍然只返回建议，不写入任何记录。
"""

import uuid

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, current_user, get_db, require_login, require_origin
from app.core.config import API_V1_PREFIX
from app.core.errors import VALIDATION_ERROR, ApiError
from app.core.responses import success_response
from app.schemas.ai import ImpulseAIRequest, QuickAIRequest
from app.schemas.decision import DecisionCreate
from app.services.ai import (
    generate_impulse_ai,
    generate_quick_ai,
    iter_impulse_sse,
    open_impulse_stream,
)
from app.services.decision import create_decision, delete_decision, list_decisions

router = APIRouter(prefix=f"{API_V1_PREFIX}/decisions", tags=["decisions"])


@router.post(
    "/quick", dependencies=[Depends(require_origin), Depends(require_login)]
)
async def quick_decision_endpoint(payload: QuickAIRequest, request: Request):
    data = await generate_quick_ai(payload)
    return success_response(data, request)


@router.post(
    "/impulse-review",
    dependencies=[Depends(require_origin), Depends(require_login)],
)
async def impulse_review_endpoint(payload: ImpulseAIRequest, request: Request):
    data = await generate_impulse_ai(payload)
    return success_response(data, request)


@router.post(
    "/impulse-review/stream",
    dependencies=[Depends(require_origin), Depends(require_login)],
)
async def impulse_review_stream_endpoint(payload: ImpulseAIRequest):
    stream, deadline = await open_impulse_stream(payload)
    return StreamingResponse(
        iter_impulse_sse(stream, payload, deadline=deadline),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.post("", dependencies=[Depends(require_origin)], status_code=201)
def create_decision_endpoint(
    payload: DecisionCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(current_user),
):
    try:
        uuid.UUID(idempotency_key)
    except ValueError:
        raise ApiError(422, VALIDATION_ERROR, "Idempotency-Key 必须是 UUID")

    data = create_decision(
        db, auth.session_id, auth.user.id, idempotency_key, payload
    )
    return success_response(data, request, status_code=201)


@router.get("")
def list_decisions_endpoint(
    request: Request,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(current_user),
):
    items = list_decisions(db, auth.user.id)
    return success_response({"items": items}, request)


@router.delete("/{decision_id}", dependencies=[Depends(require_origin)])
def delete_decision_endpoint(
    decision_id: str,
    request: Request,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(current_user),
):
    delete_decision(db, auth.session_id, auth.user.id, decision_id)
    return success_response({"id": decision_id}, request)
