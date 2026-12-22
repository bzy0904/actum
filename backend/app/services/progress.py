"""Progress 业务逻辑：锁定 Todo 行后追加、幂等重放与列表查询。"""

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.clock import to_iso, utcnow
from app.core.errors import (
    IDEMPOTENCY_CONFLICT,
    INTERNAL_ERROR,
    INVALID_STATE_TRANSITION,
    SERVICE_UNAVAILABLE,
    TODO_NOT_FOUND,
    VALIDATION_ERROR,
    ApiError,
)
from app.models.progress import Progress
from app.models.todo import Todo
from app.schemas.progress import ProgressCreate
from app.services.session import lock_session_for_write

PROGRESS_ALLOWED_STATUSES = ("todo", "doing", "paused")
PROGRESS_RETENTION = timedelta(days=90)
MAX_SUMMARY = 500
MAX_OBSTACLE = 500
MAX_NEXT_STEP = 200


def _mysql_errno(exc: Exception) -> int | None:
    args = getattr(getattr(exc, "orig", None), "args", ())
    return args[0] if args and isinstance(args[0], int) else None


def _trim_required(value: str, label: str, max_length: int) -> str:
    trimmed = value.strip()
    if not trimmed:
        raise ApiError(422, VALIDATION_ERROR, f"{label}不能为空")
    if len(trimmed) > max_length:
        raise ApiError(422, VALIDATION_ERROR, f"{label}长度不能超过 {max_length} 字")
    return trimmed


def _trim_optional(value: str | None, label: str, max_length: int) -> str | None:
    if value is None:
        return None
    trimmed = value.strip()
    if not trimmed:
        return None
    if len(trimmed) > max_length:
        raise ApiError(422, VALIDATION_ERROR, f"{label}长度不能超过 {max_length} 字")
    return trimmed


def progress_to_dict(progress: Progress) -> dict[str, Any]:
    return {
        "id": progress.id,
        "todo_id": progress.todo_id,
        "summary": progress.summary,
        "obstacle": progress.obstacle,
        "next_step": progress.next_step,
        "occurred_at": to_iso(progress.occurred_at),
        "created_at": to_iso(progress.created_at),
        "expires_at": to_iso(progress.expires_at),
    }


def _request_hash(
    todo_id: str, summary: str, obstacle: str | None, next_step: str | None
) -> str:
    canonical = json.dumps(
        {
            "todo_id": todo_id,
            "summary": summary,
            "obstacle": obstacle,
            "next_step": next_step,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _find_by_key(
    db: Session, todo_id: str, user_id: str, idempotency_key: str
) -> Progress | None:
    return db.execute(
        select(Progress)
        .join(Todo, Todo.id == Progress.todo_id)
        .where(
            Progress.todo_id == todo_id,
            Progress.client_request_id == idempotency_key,
            Todo.user_id == user_id,
        )
    ).scalar_one_or_none()


def create_progress(
    db: Session,
    session_id: str,
    user_id: str,
    todo_id: str,
    idempotency_key: str,
    payload: ProgressCreate,
) -> dict[str, Any]:
    summary = _trim_required(payload.summary, "进展内容", MAX_SUMMARY)
    obstacle = _trim_optional(payload.obstacle, "阻碍", MAX_OBSTACLE)
    next_step = _trim_optional(payload.next_step, "下一步", MAX_NEXT_STEP)
    request_hash = _request_hash(todo_id, summary, obstacle, next_step)

    for attempt in range(3):
        try:
            # 1) 会话行共享锁，锁后才取 now
            lock_session_for_write(db, session_id)

            # 2) 幂等重放：命中即返回原记录，不写库，也不受当前状态限制
            existing = _find_by_key(db, todo_id, user_id, idempotency_key)
            if existing is not None:
                if existing.request_hash != request_hash:
                    raise ApiError(
                        409, IDEMPOTENCY_CONFLICT, "同一请求键提交了不同内容"
                    )
                data = progress_to_dict(existing)
                db.rollback()
                return data

            # 3) 锁定 Todo 行，保证与状态变更严格串行；锁后再取 now
            todo = db.execute(
                select(Todo)
                .where(Todo.id == todo_id, Todo.user_id == user_id)
                .with_for_update(read=True)
            ).scalar_one_or_none()
            # 保留微秒：同一秒内连续记录的进展也能按 occurred_at 稳定排序，
            # 避免退化成随机 UUID 的 id 排序；对外 to_iso 仍截断到秒。
            now = datetime.now(timezone.utc).replace(tzinfo=None)

            if todo is None or todo.expires_at <= now:
                raise ApiError(404, TODO_NOT_FOUND, "任务不存在")
            if todo.status not in PROGRESS_ALLOWED_STATUSES:
                raise ApiError(
                    409, INVALID_STATE_TRANSITION, "当前状态不允许记录进展"
                )

            progress = Progress(
                id=str(uuid.uuid4()),
                # 归属沿用行动所属会话，保证复合外键 (todo_id, session_id) 成立
                session_id=todo.session_id,
                todo_id=todo_id,
                client_request_id=idempotency_key,
                request_hash=request_hash,
                summary=summary,
                obstacle=obstacle,
                next_step=next_step,
                occurred_at=now,
                created_at=now,
                expires_at=min(now + PROGRESS_RETENTION, todo.expires_at),
            )
            db.add(progress)
            data = progress_to_dict(progress)
            db.commit()
            return data
        except IntegrityError as exc:
            db.rollback()
            errno = _mysql_errno(exc)
            if errno == 1062:
                if "uq_progress_todo_client_request" not in str(exc.orig):
                    raise ApiError(500, INTERNAL_ERROR, "服务端数据冲突")
                existing = _find_by_key(db, todo_id, user_id, idempotency_key)
                if existing is None:
                    continue
                if existing.request_hash != request_hash:
                    raise ApiError(
                        409, IDEMPOTENCY_CONFLICT, "同一请求键提交了不同内容"
                    )
                data = progress_to_dict(existing)
                db.rollback()
                return data
            raise ApiError(500, INTERNAL_ERROR, "服务端错误")
        except OperationalError as exc:
            db.rollback()
            errno = _mysql_errno(exc)
            if errno in (1213, 1205):
                if attempt < 2:
                    continue
                raise ApiError(503, SERVICE_UNAVAILABLE, "数据库繁忙，请稍后重试")
            raise ApiError(500, INTERNAL_ERROR, "服务端错误")

    raise ApiError(503, SERVICE_UNAVAILABLE, "数据库繁忙，请稍后重试")


def list_progress(db: Session, user_id: str, todo_id: str) -> list[dict[str, Any]]:
    now = utcnow()
    # 先确认行动归属当前用户，再按 todo_id 读取进展（进展不单独保存 user_id）
    todo_id_found = db.execute(
        select(Todo.id).where(
            Todo.id == todo_id,
            Todo.user_id == user_id,
            Todo.expires_at > now,
        )
    ).scalar_one_or_none()
    if todo_id_found is None:
        raise ApiError(404, TODO_NOT_FOUND, "任务不存在")

    stmt = (
        select(Progress)
        .where(
            Progress.todo_id == todo_id,
            Progress.expires_at > now,
        )
        .order_by(Progress.occurred_at.desc(), Progress.id.desc())
    )
    return [progress_to_dict(row) for row in db.execute(stmt).scalars().all()]
