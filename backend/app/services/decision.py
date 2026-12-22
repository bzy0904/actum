"""Decision 业务逻辑：深度抉择快照写入、幂等重放、历史列表与删除。"""

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.clock import to_iso, utcnow
from app.core.config import DECISION_ALLOWED_MODES
from app.core.errors import (
    DECISION_NOT_FOUND,
    IDEMPOTENCY_CONFLICT,
    INTERNAL_ERROR,
    MODE_NOT_SUPPORTED,
    SERVICE_UNAVAILABLE,
    VALIDATION_ERROR,
    ApiError,
)
from app.models.decision import Decision
from app.schemas.decision import DecisionCreate, DecisionResult
from app.services.session import lock_session_for_write

DECISION_RETENTION = timedelta(days=90)
RESULT_SOURCE = "mock"
MAX_QUESTION = 300
MAX_TENDENCY = 500
MAX_ITEM = 300
MAX_ITEMS = 10
MAX_STAGED_PLAN = 500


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


def _normalize_items(
    values: list[str], label: str, min_items: int, max_items: int
) -> list[str]:
    if len(values) < min_items:
        raise ApiError(422, VALIDATION_ERROR, f"{label}至少需要 {min_items} 条")
    if len(values) > max_items:
        raise ApiError(422, VALIDATION_ERROR, f"{label}不能超过 {max_items} 条")
    normalized: list[str] = []
    for value in values:
        trimmed = value.strip()
        if not trimmed:
            raise ApiError(422, VALIDATION_ERROR, f"{label}不能包含空白内容")
        if len(trimmed) > MAX_ITEM:
            raise ApiError(422, VALIDATION_ERROR, f"{label}每条不能超过 {MAX_ITEM} 字")
        normalized.append(trimmed)
    return normalized


def _normalize_result(result: DecisionResult) -> dict[str, Any]:
    return {
        "tendency": _trim_required(result.tendency, "决策倾向", MAX_TENDENCY),
        "reasons": _normalize_items(result.reasons, "理由", 1, MAX_ITEMS),
        "uncertainties": _normalize_items(result.uncertainties, "不确定因素", 0, MAX_ITEMS),
        "next_steps": _normalize_items(result.next_steps, "下一步", 1, MAX_ITEMS),
        "staged_plan": _trim_optional(result.staged_plan, "分阶段计划", MAX_STAGED_PLAN),
    }


def decision_to_dict(decision: Decision) -> dict[str, Any]:
    return {
        "id": decision.id,
        "mode": decision.mode,
        "question": decision.question,
        "result": decision.result_json,
        "result_source": decision.result_source,
        "created_at": to_iso(decision.created_at),
        "expires_at": to_iso(decision.expires_at),
    }


def _request_hash(mode: str, question: str, result: dict[str, Any]) -> str:
    canonical = json.dumps(
        {"mode": mode, "question": question, "result": result},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _find_by_key(db: Session, user_id: str, idempotency_key: str) -> Decision | None:
    return db.execute(
        select(Decision).where(
            Decision.user_id == user_id,
            Decision.client_request_id == idempotency_key,
        )
    ).scalar_one_or_none()


def create_decision(
    db: Session,
    session_id: str,
    user_id: str,
    idempotency_key: str,
    payload: DecisionCreate,
) -> dict[str, Any]:
    if payload.mode not in DECISION_ALLOWED_MODES:
        raise ApiError(422, MODE_NOT_SUPPORTED, "当前不支持该决策类型")

    question = _trim_required(payload.question, "问题", MAX_QUESTION)
    result = _normalize_result(payload.result)
    request_hash = _request_hash(payload.mode, question, result)

    for attempt in range(3):
        try:
            # 1) 会话行共享锁，锁后才取 now
            lock_session_for_write(db, session_id)

            # 2) 幂等重放：命中即返回首次资源，不写库
            existing = _find_by_key(db, user_id, idempotency_key)
            if existing is not None:
                if existing.request_hash != request_hash:
                    raise ApiError(
                        409, IDEMPOTENCY_CONFLICT, "同一请求键提交了不同内容"
                    )
                data = decision_to_dict(existing)
                db.rollback()
                return data

            # 3) 保留微秒：同一秒内连续保存也能按 created_at 稳定排序
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            decision = Decision(
                id=str(uuid.uuid4()),
                session_id=session_id,
                user_id=user_id,
                client_request_id=idempotency_key,
                request_hash=request_hash,
                mode=payload.mode,
                question=question,
                result_json=result,
                result_source=RESULT_SOURCE,
                created_at=now,
                expires_at=now + DECISION_RETENTION,
            )
            db.add(decision)
            data = decision_to_dict(decision)
            db.commit()
            return data
        except IntegrityError as exc:
            db.rollback()
            errno = _mysql_errno(exc)
            if errno == 1062:
                if "uq_decisions_user_client_request" not in str(exc.orig):
                    raise ApiError(500, INTERNAL_ERROR, "服务端数据冲突")
                existing = _find_by_key(db, user_id, idempotency_key)
                if existing is None:
                    continue
                if existing.request_hash != request_hash:
                    raise ApiError(
                        409, IDEMPOTENCY_CONFLICT, "同一请求键提交了不同内容"
                    )
                data = decision_to_dict(existing)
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


def list_decisions(db: Session, user_id: str) -> list[dict[str, Any]]:
    now = utcnow()
    stmt = (
        select(Decision)
        .where(
            Decision.user_id == user_id,
            Decision.expires_at > now,
        )
        .order_by(Decision.created_at.desc(), Decision.id.desc())
    )
    return [decision_to_dict(row) for row in db.execute(stmt).scalars().all()]


def delete_decision(
    db: Session, session_id: str, user_id: str, decision_id: str
) -> None:
    """物理删除当前用户拥有的决定记录；不触及其他任何业务数据。"""
    for attempt in range(3):
        try:
            lock_session_for_write(db, session_id)
            now = utcnow()
            row = db.execute(
                select(Decision).where(
                    Decision.id == decision_id,
                    Decision.user_id == user_id,
                    Decision.expires_at > now,
                )
            ).scalar_one_or_none()
            if row is None:
                raise ApiError(404, DECISION_NOT_FOUND, "决定记录不存在")

            db.delete(row)
            db.commit()
            return
        except OperationalError as exc:
            db.rollback()
            errno = _mysql_errno(exc)
            if errno in (1213, 1205):
                if attempt < 2:
                    continue
                raise ApiError(503, SERVICE_UNAVAILABLE, "数据库繁忙，请稍后重试")
            raise ApiError(500, INTERNAL_ERROR, "服务端错误")

    raise ApiError(503, SERVICE_UNAVAILABLE, "数据库繁忙，请稍后重试")
