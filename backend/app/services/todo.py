"""Todo 业务逻辑：创建幂等、列表查询、PATCH 乐观锁与状态机。"""

import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.clock import to_iso, utcnow
from app.core.config import TODO_ALLOWED_SOURCE_TYPES
from app.core.errors import (
    IDEMPOTENCY_CONFLICT,
    INTERNAL_ERROR,
    INVALID_STATE_TRANSITION,
    SERVICE_UNAVAILABLE,
    SOURCE_NOT_SUPPORTED,
    TODO_HAS_GROWTH_CARD,
    TODO_NOT_FOUND,
    VALIDATION_ERROR,
    VERSION_CONFLICT,
    ApiError,
)
from app.models.growth_card import GrowthCard
from app.models.progress import Progress
from app.models.todo import Todo
from app.schemas.todo import TodoCreate, TodoPatch
from app.services.session import lock_session_for_write

STATUSES = ("todo", "doing", "done", "paused", "dropped")

# 由 docs/stage3-data-api-design.md 4.2 状态转换表定义
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "todo": {"doing", "done", "paused", "dropped"},
    "doing": {"todo", "done", "paused", "dropped"},
    "paused": {"todo", "doing", "done", "dropped"},
    "done": {"todo", "doing"},
    "dropped": {"todo"},
}

STATUS_NOTE_COLUMN = {
    "done": "completion_note",
    "paused": "pause_reason",
    "dropped": "drop_reason",
}

_WHITESPACE = " \t\n\r\f\v"


def allowed_from(target: str) -> set[str]:
    """目标状态的所有合法来源（必须包含目标状态本身）。"""
    return {src for src, targets in ALLOWED_TRANSITIONS.items() if target in targets} | {
        target
    }


def _is_blank(value: str) -> bool:
    return all(ch in _WHITESPACE for ch in value)


def _trim_required(value: str, label: str, max_length: int) -> str:
    trimmed = value.strip()
    if not trimmed:
        raise ApiError(422, VALIDATION_ERROR, f"{label}不能为空")
    if len(trimmed) > max_length:
        raise ApiError(422, VALIDATION_ERROR, f"{label}长度不能超过 {max_length} 字")
    return trimmed


def _trim_note(value: str, label: str) -> str:
    trimmed = value.strip()
    if not trimmed or _is_blank(trimmed):
        raise ApiError(422, VALIDATION_ERROR, f"{label}不能为空白")
    if len(trimmed) > 1000:
        raise ApiError(422, VALIDATION_ERROR, f"{label}长度不能超过 1000 字")
    return trimmed


def todo_to_dict(todo: Todo) -> dict[str, Any]:
    note_col = STATUS_NOTE_COLUMN.get(todo.status)
    return {
        "id": todo.id,
        "source_type": todo.source_type,
        "title": todo.title,
        "goal": todo.goal,
        "next_action": todo.next_action,
        "due_date": todo.due_date.isoformat() if todo.due_date else None,
        "status": todo.status,
        "stage_goal": (
            {
                "label": todo.stage_label,
                "completed": todo.stage_completed,
                "total": todo.stage_total,
            }
            if todo.stage_label is not None
            else None
        ),
        "status_note": getattr(todo, note_col) if note_col else None,
        "version": todo.version,
        "created_at": to_iso(todo.created_at),
        "updated_at": to_iso(todo.updated_at),
        "completed_at": to_iso(todo.completed_at),
        "expires_at": to_iso(todo.expires_at),
    }


def _mysql_errno(exc: Exception) -> int | None:
    args = getattr(exc.orig, "args", ())
    return args[0] if args and isinstance(args[0], int) else None


def _version_conflict(todo: Todo) -> ApiError:
    return ApiError(
        409,
        VERSION_CONFLICT,
        "资源已被其他请求修改，请刷新后重试",
        details={
            "current": todo_to_dict(todo),
            "etag": f'"{todo.version}"',
            "version": todo.version,
        },
    )


def create_todo(
    db: Session,
    session_id: str,
    user_id: str,
    idempotency_key: str,
    payload: TodoCreate,
) -> tuple[dict[str, Any], str]:
    if payload.source_type not in TODO_ALLOWED_SOURCE_TYPES:
        raise ApiError(422, SOURCE_NOT_SUPPORTED, "当前版本暂不支持该来源")

    title = _trim_required(payload.title, "标题", 80)
    goal = _trim_required(payload.goal, "目标", 500)
    next_action = _trim_required(payload.next_action, "下一步", 200)
    due_date = payload.due_date.isoformat() if payload.due_date else None

    canonical = json.dumps(
        {
            "due_date": due_date,
            "goal": goal,
            "next_action": next_action,
            "source_type": payload.source_type,
            "title": title,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    request_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    for attempt in range(3):
        try:
            # 同一事务内先锁定会话行，再写入业务资源
            lock_session_for_write(db, session_id)
            now = utcnow()
            todo = Todo(
                id=str(uuid.uuid4()),
                session_id=session_id,
                user_id=user_id,
                client_request_id=idempotency_key,
                request_hash=request_hash,
                source_type=payload.source_type,
                title=title,
                goal=goal,
                next_action=next_action,
                due_date=payload.due_date,
                status="todo",
                version=0,
                created_at=now,
                updated_at=now,
                expires_at=now + timedelta(days=90),
            )
            db.add(todo)
            db.commit()
            return todo_to_dict(todo), f'"{todo.version}"'
        except IntegrityError as exc:
            db.rollback()
            errno = _mysql_errno(exc)
            if errno == 1062:
                if "uq_todos_user_client_request" not in str(exc.orig):
                    raise ApiError(500, INTERNAL_ERROR, "服务端数据冲突")
                existing = db.execute(
                    select(Todo).where(
                        Todo.user_id == user_id,
                        Todo.client_request_id == idempotency_key,
                    )
                ).scalar_one_or_none()
                if existing is None:
                    # 极端情况下幂等记录已消失，按设计重试一次完整插入
                    continue
                if existing.request_hash == request_hash:
                    db.rollback()
                    return todo_to_dict(existing), f'"{existing.version}"'
                db.rollback()
                raise ApiError(409, IDEMPOTENCY_CONFLICT, "同一请求键提交了不同内容")
            raise ApiError(500, INTERNAL_ERROR, "服务端错误")
        except OperationalError as exc:
            db.rollback()
            errno = _mysql_errno(exc)
            if errno in (1213, 1205) and attempt < 2:
                continue
            if errno in (1213, 1205):
                raise ApiError(503, SERVICE_UNAVAILABLE, "数据库繁忙，请稍后重试")
            raise ApiError(500, INTERNAL_ERROR, "服务端错误")

    raise ApiError(503, SERVICE_UNAVAILABLE, "数据库繁忙，请稍后重试")


def list_todos(db: Session, user_id: str, status: str | None) -> list[dict[str, Any]]:
    if status is not None and status not in STATUSES:
        raise ApiError(422, VALIDATION_ERROR, "status 取值不合法")
    now = utcnow()
    stmt = select(Todo).where(Todo.user_id == user_id, Todo.expires_at > now)
    if status is not None:
        stmt = stmt.where(Todo.status == status)
    stmt = stmt.order_by(Todo.created_at.desc(), Todo.id.desc())
    return [todo_to_dict(row) for row in db.execute(stmt).scalars().all()]


def _apply_note_and_status(
    updates: dict[str, Any],
    row: Todo,
    payload: TodoPatch,
    provided: set[str],
    target: str,
) -> None:
    """按 4.3 节把 status / status_note 映射为三列写入。"""
    if target in ("todo", "doing"):
        updates.update(
            {"completion_note": None, "pause_reason": None, "drop_reason": None}
        )
        if "status_note" in provided and payload.status_note is not None:
            raise ApiError(422, VALIDATION_ERROR, "该状态不接受状态说明")
        return

    if target == "done":
        updates.update({"pause_reason": None, "drop_reason": None})
        if "status_note" in provided:
            updates["completion_note"] = (
                None
                if payload.status_note is None
                else _trim_note(payload.status_note, "完成复盘")
            )
        else:
            updates["completion_note"] = (
                row.completion_note if row.status == "done" else None
            )
        return

    column = STATUS_NOTE_COLUMN[target]
    other = "drop_reason" if target == "paused" else "pause_reason"
    updates.update({"completion_note": None, other: None})
    if "status_note" in provided:
        if payload.status_note is None:
            raise ApiError(422, VALIDATION_ERROR, "该状态必须提供非空说明")
        updates[column] = _trim_note(payload.status_note, "状态说明")
    else:
        if row.status != target:
            raise ApiError(422, VALIDATION_ERROR, "进入该状态必须提供非空说明")
        updates[column] = getattr(row, column)


def _has_change(updates: dict[str, Any], row: Todo) -> bool:
    for column, value in updates.items():
        if getattr(row, column) != value:
            return True
    return False


def patch_todo(
    db: Session,
    session_id: str,
    user_id: str,
    todo_id: str,
    expected_version: int,
    payload: TodoPatch,
) -> tuple[dict[str, Any], str]:
    provided = set(payload.model_fields_set)
    if not provided:
        raise ApiError(422, VALIDATION_ERROR, "至少提交一个可更新字段")

    for field in ("title", "goal", "next_action"):
        if field in provided and getattr(payload, field) is None:
            raise ApiError(422, VALIDATION_ERROR, f"{field} 不能为空")
    if "status" in provided and payload.status is None:
        raise ApiError(422, VALIDATION_ERROR, "status 不能为空")

    # 会话行共享锁（锁后才取 now），业务行不使用 FOR UPDATE
    lock_session_for_write(db, session_id)
    now = utcnow()

    row = db.execute(
        select(Todo).where(
            Todo.id == todo_id,
            Todo.user_id == user_id,
            Todo.expires_at > now,
        )
    ).scalar_one_or_none()
    if row is None:
        raise ApiError(404, TODO_NOT_FOUND, "任务不存在")

    if row.version != expected_version:
        raise _version_conflict(row)

    target = payload.status or row.status
    if (
        payload.status is not None
        and target != row.status
        and target not in ALLOWED_TRANSITIONS[row.status]
    ):
        raise ApiError(409, INVALID_STATE_TRANSITION, "当前状态不允许该转换")

    updates: dict[str, Any] = {}
    if payload.status is not None:
        updates["status"] = target

    _apply_note_and_status(updates, row, payload, provided, target)

    if "title" in provided:
        updates["title"] = _trim_required(payload.title or "", "标题", 80)
    if "goal" in provided:
        updates["goal"] = _trim_required(payload.goal or "", "目标", 500)
    if "next_action" in provided:
        updates["next_action"] = _trim_required(payload.next_action or "", "下一步", 200)
    if "due_date" in provided:
        updates["due_date"] = payload.due_date
    if "stage_goal" in provided:
        if payload.stage_goal is None:
            updates.update(
                {"stage_label": None, "stage_completed": None, "stage_total": None}
            )
        else:
            label = _trim_required(payload.stage_goal.label, "阶段名称", 80)
            updates.update(
                {
                    "stage_label": label,
                    "stage_completed": payload.stage_goal.completed,
                    "stage_total": payload.stage_goal.total,
                }
            )

    if target == "done" and row.status != "done":
        updates["completed_at"] = now
    elif target != "done" and row.status == "done":
        updates["completed_at"] = None

    if not _has_change(updates, row):
        return todo_to_dict(row), f'"{row.version}"'

    values = {**updates, "version": row.version + 1, "updated_at": now}
    stmt = (
        update(Todo)
        .where(
            Todo.id == todo_id,
            Todo.user_id == user_id,
            Todo.expires_at > now,
            Todo.version == expected_version,
        )
        .values(**values)
    )
    if payload.status is not None:
        stmt = stmt.where(Todo.status.in_(allowed_from(target)))

    result = db.execute(stmt)
    if result.rowcount == 1:
        db.commit()
        fresh = db.execute(select(Todo).where(Todo.id == todo_id)).scalar_one()
        return todo_to_dict(fresh), f'"{fresh.version}"'

    # 并发竞态：重新读取并按最新已提交状态分类（READ COMMITTED）
    db.rollback()
    current = db.execute(
        select(Todo).where(
            Todo.id == todo_id,
            Todo.user_id == user_id,
            Todo.expires_at > now,
        )
    ).scalar_one_or_none()
    if current is None:
        raise ApiError(404, TODO_NOT_FOUND, "任务不存在")
    raise _version_conflict(current)


def delete_todo(
    db: Session, session_id: str, user_id: str, todo_id: str
) -> None:
    """物理删除当前用户拥有的行动。

    - 只删除行动自身与其进展记录，不连带删除成长卡片或决定记录；
    - 已沉淀成长卡片时拒绝删除，避免误删其他类型的记录；
    - 不存在、已过期或属于其他用户，统一 404。
    """
    for attempt in range(3):
        try:
            # 与其他写入一致：先锁会话行，再操作业务资源
            lock_session_for_write(db, session_id)
            now = utcnow()

            row = db.execute(
                select(Todo).where(
                    Todo.id == todo_id,
                    Todo.user_id == user_id,
                    Todo.expires_at > now,
                )
            ).scalar_one_or_none()
            if row is None:
                raise ApiError(404, TODO_NOT_FOUND, "任务不存在")

            card_id = db.execute(
                select(GrowthCard.id).where(
                    GrowthCard.source_todo_id == todo_id,
                    GrowthCard.user_id == user_id,
                )
            ).scalar_one_or_none()
            if card_id is not None:
                raise ApiError(
                    409,
                    TODO_HAS_GROWTH_CARD,
                    "这项行动已沉淀为能力卡片，请先在「我的成长」中删除对应卡片",
                )

            # 进展是行动的从属记录，随行动在同一事务内删除
            db.execute(delete(Progress).where(Progress.todo_id == todo_id))
            db.delete(row)
            db.commit()
            return
        except IntegrityError as exc:
            db.rollback()
            if _mysql_errno(exc) == 1451:
                raise ApiError(
                    409,
                    TODO_HAS_GROWTH_CARD,
                    "这项行动已沉淀为能力卡片，请先在「我的成长」中删除对应卡片",
                ) from exc
            raise ApiError(500, INTERNAL_ERROR, "服务端数据冲突") from exc
        except OperationalError as exc:
            db.rollback()
            errno = _mysql_errno(exc)
            if errno in (1213, 1205):
                if attempt < 2:
                    continue
                raise ApiError(503, SERVICE_UNAVAILABLE, "数据库繁忙，请稍后重试")
            raise ApiError(500, INTERNAL_ERROR, "服务端错误")

    raise ApiError(503, SERVICE_UNAVAILABLE, "数据库繁忙，请稍后重试")
