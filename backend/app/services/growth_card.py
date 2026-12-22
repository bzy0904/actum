"""GrowthCard 业务逻辑：基于已完成行动创建能力卡片，重复提交重放已有卡片。"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.clock import to_iso, utcnow
from app.core.errors import (
    GROWTH_CARD_NOT_FOUND,
    INTERNAL_ERROR,
    INVALID_STATE_TRANSITION,
    SERVICE_UNAVAILABLE,
    TODO_NOT_FOUND,
    VALIDATION_ERROR,
    ApiError,
)
from app.models.growth_card import GrowthCard
from app.models.todo import Todo
from app.schemas.growth_card import GrowthCardCreate, GrowthCardUpdate
from app.services.session import lock_session_for_write

GROWTH_CARD_RETENTION = timedelta(days=90)
MAX_NAME = 80
MAX_SOURCE_PROJECT = 120
MAX_TEXT = 1000
MAX_PROOF_LINK = 500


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


def _now() -> datetime:
    """保留微秒，保证同一秒内创建的卡片排序稳定。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def card_to_dict(card: GrowthCard) -> dict[str, Any]:
    return {
        "id": card.id,
        "source_todo_id": card.source_todo_id,
        "name": card.name,
        "source_project": card.source_project,
        "completed_at": to_iso(card.completed_at),
        "achievement": card.achievement,
        "reflection": card.reflection,
        "proof_link": card.proof_link,
        "created_at": to_iso(card.created_at),
        "updated_at": to_iso(card.updated_at),
        "expires_at": to_iso(card.expires_at),
    }


def _find_by_source(
    db: Session, user_id: str, source_todo_id: str
) -> GrowthCard | None:
    return db.execute(
        select(GrowthCard).where(
            GrowthCard.user_id == user_id,
            GrowthCard.source_todo_id == source_todo_id,
        )
    ).scalar_one_or_none()


def create_growth_card(
    db: Session,
    session_id: str,
    user_id: str,
    payload: GrowthCardCreate,
) -> tuple[dict[str, Any], bool]:
    """返回 (卡片数据, 是否新建)。

    重复提交同一来源行动时返回已有卡片（200 重放），不会重复创建。
    """
    if not isinstance(payload.source_todo_id, str):
        raise ApiError(422, VALIDATION_ERROR, "来源行动标识不正确")
    try:
        uuid.UUID(payload.source_todo_id)
    except ValueError:
        raise ApiError(422, VALIDATION_ERROR, "来源行动标识必须是 UUID")

    name = _trim_required(payload.name, "能力名称", MAX_NAME)
    achievement = _trim_required(payload.achievement, "具体成果", MAX_TEXT)
    reflection = _trim_required(payload.reflection, "复盘与收获", MAX_TEXT)

    for attempt in range(3):
        try:
            lock_session_for_write(db, session_id)
            now = _now()

            todo = db.execute(
                select(Todo).where(
                    Todo.id == payload.source_todo_id,
                    Todo.user_id == user_id,
                    Todo.expires_at > now,
                )
            ).scalar_one_or_none()
            if todo is None:
                raise ApiError(404, TODO_NOT_FOUND, "来源行动不存在")
            if todo.status != "done":
                raise ApiError(
                    409, INVALID_STATE_TRANSITION, "只有已完成的行动才能沉淀成果"
                )

            # 幂等重放：该行动已有卡片时直接返回，不写库
            existing = _find_by_source(db, user_id, payload.source_todo_id)
            if existing is not None:
                data = card_to_dict(existing)
                db.rollback()
                return data, False

            expires_at = min(now + GROWTH_CARD_RETENTION, todo.expires_at)
            card = GrowthCard(
                id=str(uuid.uuid4()),
                # 归属沿用来源行动所属会话，保证复合外键 (source_todo_id, session_id) 成立
                session_id=todo.session_id,
                user_id=user_id,
                source_todo_id=todo.id,
                name=name,
                source_project=todo.title[:MAX_SOURCE_PROJECT],
                completed_at=todo.completed_at or now,
                achievement=achievement,
                reflection=reflection,
                proof_link=None,
                created_at=now,
                updated_at=now,
                expires_at=expires_at,
            )
            db.add(card)
            data = card_to_dict(card)
            db.commit()
            return data, True
        except IntegrityError as exc:
            db.rollback()
            errno = _mysql_errno(exc)
            if errno == 1062:
                if "uq_growth_cards_source_todo" not in str(exc.orig):
                    raise ApiError(500, INTERNAL_ERROR, "服务端数据冲突")
                existing = _find_by_source(db, user_id, payload.source_todo_id)
                if existing is None:
                    if attempt < 2:
                        continue
                    raise ApiError(500, INTERNAL_ERROR, "服务端错误")
                return card_to_dict(existing), False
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


def list_growth_cards(db: Session, user_id: str) -> list[dict[str, Any]]:
    now = utcnow()
    stmt = (
        select(GrowthCard)
        .where(
            GrowthCard.user_id == user_id,
            GrowthCard.expires_at > now,
        )
        .order_by(
            GrowthCard.completed_at.desc(),
            GrowthCard.created_at.desc(),
            GrowthCard.id.desc(),
        )
    )
    return [card_to_dict(row) for row in db.execute(stmt).scalars().all()]


def _find_by_id(
    db: Session,
    user_id: str,
    card_id: str,
    *,
    require_unexpired: bool,
) -> GrowthCard | None:
    """按 (id, user_id) 查询；不属于当前用户与不存在一律视为找不到。"""
    stmt = select(GrowthCard).where(
        GrowthCard.id == card_id,
        GrowthCard.user_id == user_id,
    )
    if require_unexpired:
        stmt = stmt.where(GrowthCard.expires_at > _now())
    return db.execute(stmt).scalar_one_or_none()


def _validate_proof_link(value: str | None) -> str | None:
    """证明链接：空串与纯空白归一为 null，仅接受 http/https 地址。"""
    if value is None:
        return None
    trimmed = value.strip()
    if not trimmed:
        return None
    if len(trimmed) > MAX_PROOF_LINK:
        raise ApiError(
            422, VALIDATION_ERROR, f"证明链接长度不能超过 {MAX_PROOF_LINK} 字"
        )
    parsed = urlparse(trimmed)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ApiError(422, VALIDATION_ERROR, "证明链接必须是 http 或 https 地址")
    return trimmed


def _build_updates(payload: GrowthCardUpdate) -> dict[str, Any]:
    """把请求体转换为待更新字段；只处理显式提交的字段。"""
    fields = payload.model_fields_set
    updates: dict[str, Any] = {}

    if "name" in fields:
        if payload.name is None:
            raise ApiError(422, VALIDATION_ERROR, "能力名称不能为空")
        updates["name"] = _trim_required(payload.name, "能力名称", MAX_NAME)
    if "achievement" in fields:
        if payload.achievement is None:
            raise ApiError(422, VALIDATION_ERROR, "具体成果不能为空")
        updates["achievement"] = _trim_required(payload.achievement, "具体成果", MAX_TEXT)
    if "reflection" in fields:
        if payload.reflection is None:
            raise ApiError(422, VALIDATION_ERROR, "复盘与收获不能为空")
        updates["reflection"] = _trim_required(
            payload.reflection, "复盘与收获", MAX_TEXT
        )
    if "proof_link" in fields:
        updates["proof_link"] = _validate_proof_link(payload.proof_link)

    return updates


def update_growth_card(
    db: Session,
    session_id: str,
    user_id: str,
    card_id: str,
    payload: GrowthCardUpdate,
) -> dict[str, Any]:
    """编辑当前用户拥有的能力卡片；过期卡片视为不存在（404）。"""
    updates = _build_updates(payload)

    for attempt in range(3):
        try:
            lock_session_for_write(db, session_id)
            card = _find_by_id(db, user_id, card_id, require_unexpired=True)
            if card is None:
                raise ApiError(404, GROWTH_CARD_NOT_FOUND, "能力卡片不存在")

            for key, value in updates.items():
                setattr(card, key, value)
            card.updated_at = _now()
            data = card_to_dict(card)
            db.commit()
            return data
        except OperationalError as exc:
            db.rollback()
            errno = _mysql_errno(exc)
            if errno in (1213, 1205):
                if attempt < 2:
                    continue
                raise ApiError(503, SERVICE_UNAVAILABLE, "数据库繁忙，请稍后重试")
            raise ApiError(500, INTERNAL_ERROR, "服务端错误")

    raise ApiError(503, SERVICE_UNAVAILABLE, "数据库繁忙，请稍后重试")


def delete_growth_card(
    db: Session, session_id: str, user_id: str, card_id: str
) -> None:
    """物理删除当前用户拥有的能力卡片；过期卡片同样允许删除。

    只删除成长卡片本身，不修改来源行动；来源行动保持 done 状态。
    """
    for attempt in range(3):
        try:
            lock_session_for_write(db, session_id)
            card = _find_by_id(db, user_id, card_id, require_unexpired=False)
            if card is None:
                raise ApiError(404, GROWTH_CARD_NOT_FOUND, "能力卡片不存在")
            db.delete(card)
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
