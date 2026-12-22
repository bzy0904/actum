"""Progress 接口：新增（幂等）与按行动查询。"""

import uuid

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, current_user, get_db, require_origin
from app.core.config import API_V1_PREFIX
from app.core.errors import VALIDATION_ERROR, ApiError
from app.core.responses import success_response
from app.schemas.progress import ProgressCreate
from app.services.progress import create_progress, list_progress

router = APIRouter(prefix=f"{API_V1_PREFIX}/todos", tags=["progress"])


@router.post(
    "/{todo_id}/progress",
    dependencies=[Depends(require_origin)],
    status_code=201,
)
def create_progress_endpoint(
    todo_id: str,
    payload: ProgressCreate,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(current_user),
):
    try:
        uuid.UUID(idempotency_key)
    except ValueError:
        raise ApiError(422, VALIDATION_ERROR, "Idempotency-Key 必须是 UUID")

    data = create_progress(
        db, auth.session_id, auth.user.id, todo_id, idempotency_key, payload
    )
    return success_response(data, request, status_code=201)


@router.get("/{todo_id}/progress")
def list_progress_endpoint(
    todo_id: str,
    request: Request,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(current_user),
):
    items = list_progress(db, auth.user.id, todo_id)
    return success_response({"items": items}, request)
