"""Todo 接口：创建（幂等）、列表、部分更新（乐观锁）、删除。"""

import re
import uuid

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, current_user, get_db, require_origin
from app.core.config import API_V1_PREFIX
from app.core.errors import (
    VALIDATION_ERROR,
    VERSION_PRECONDITION_REQUIRED,
    ApiError,
)
from app.core.responses import success_response
from app.schemas.todo import TodoCreate, TodoPatch
from app.services.todo import create_todo, delete_todo, list_todos, patch_todo

router = APIRouter(prefix=f"{API_V1_PREFIX}/todos", tags=["todos"])

_IF_MATCH_PATTERN = re.compile(r'"(\d+)"')


@router.post("", dependencies=[Depends(require_origin)], status_code=201)
def create_todo_endpoint(
    request: Request,
    payload: TodoCreate,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(current_user),
):
    try:
        uuid.UUID(idempotency_key)
    except ValueError:
        raise ApiError(422, VALIDATION_ERROR, "Idempotency-Key 必须是 UUID")

    data, etag = create_todo(
        db, auth.session_id, auth.user.id, idempotency_key, payload
    )
    return success_response(data, request, status_code=201, etag=etag)


@router.get("")
def list_todos_endpoint(
    request: Request,
    status: str | None = Query(default=None),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(current_user),
):
    items = list_todos(db, auth.user.id, status)
    return success_response({"items": items}, request)


@router.patch("/{todo_id}", dependencies=[Depends(require_origin)])
def patch_todo_endpoint(
    todo_id: str,
    payload: TodoPatch,
    request: Request,
    if_match: str | None = Header(default=None, alias="If-Match"),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(current_user),
):
    if if_match is None:
        raise ApiError(
            428,
            VERSION_PRECONDITION_REQUIRED,
            "缺少 If-Match 版本前置条件",
        )
    matched = _IF_MATCH_PATTERN.fullmatch(if_match)
    if matched is None:
        raise ApiError(422, VALIDATION_ERROR, "If-Match 必须是强 ETag")

    data, etag = patch_todo(
        db, auth.session_id, auth.user.id, todo_id, int(matched.group(1)), payload
    )
    return success_response(data, request, etag=etag)


@router.delete("/{todo_id}", dependencies=[Depends(require_origin)])
def delete_todo_endpoint(
    todo_id: str,
    request: Request,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(current_user),
):
    delete_todo(db, auth.session_id, auth.user.id, todo_id)
    return success_response({"id": todo_id}, request)
