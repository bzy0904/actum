"""匿名会话：签发、校验、滑动续期与会话行共享锁守卫。"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import (
    SESSION_COOKIE_NAME,
    SESSION_RENEW_THRESHOLD_DAYS,
    SESSION_TTL_DAYS,
)
from app.core.errors import SESSION_INVALID, ApiError
from app.models.anonymous_session import AnonymousSession

_SESSION_TTL = timedelta(days=SESSION_TTL_DAYS)
_RENEW_THRESHOLD = timedelta(days=SESSION_RENEW_THRESHOLD_DAYS)
_LAST_SEEN_INTERVAL = timedelta(hours=1)


@dataclass
class SessionContext:
    session_id: str
    token: str
    set_cookie: bool


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _create_session(db: Session) -> SessionContext:
    session_id = str(uuid.uuid4())
    token = secrets.token_urlsafe(32)
    now = utcnow()
    db.add(
        AnonymousSession(
            id=session_id,
            token_hash=_hash_token(token),
            created_at=now,
            last_seen_at=now,
            expires_at=now + _SESSION_TTL,
        )
    )
    db.commit()
    return SessionContext(session_id=session_id, token=token, set_cookie=True)


def _renew_or_replace(db: Session, session_id: str) -> SessionContext:
    """会话行排他锁 + 锁后取时 + 锁内复核（设计 2.2）。"""
    row = db.execute(
        select(
            AnonymousSession.token_hash,
            AnonymousSession.expires_at,
            AnonymousSession.deletion_requested_at,
        )
        .where(AnonymousSession.id == session_id)
        .with_for_update()
    ).first()
    now = utcnow()

    if row is None or row.expires_at <= now:
        db.rollback()
        return _create_session(db)
    if row.deletion_requested_at is not None:
        db.rollback()
        raise ApiError(401, SESSION_INVALID, "会话已失效，请重新开始")

    db.execute(
        update(AnonymousSession)
        .where(AnonymousSession.id == session_id)
        .values(expires_at=now + _SESSION_TTL, last_seen_at=now)
    )
    db.commit()
    return SessionContext(session_id=session_id, token="", set_cookie=False)


def ensure_session(request: Request, db: Session) -> SessionContext:
    """读取 Cookie 并返回有效会话；无有效会话时签发新的匿名会话。"""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        row = db.execute(
            select(AnonymousSession).where(
                AnonymousSession.token_hash == _hash_token(token)
            )
        ).scalar_one_or_none()
        if row is not None:
            if row.deletion_requested_at is not None:
                db.rollback()
                raise ApiError(401, SESSION_INVALID, "会话已失效，请重新开始")
            now = utcnow()
            if row.expires_at > now:
                if row.expires_at - now <= _RENEW_THRESHOLD:
                    renewed = _renew_or_replace(db, row.id)
                    if renewed.session_id == row.id:
                        renewed.token = token
                        renewed.set_cookie = True
                    return renewed
                if now - row.last_seen_at >= _LAST_SEEN_INTERVAL:
                    db.execute(
                        update(AnonymousSession)
                        .where(AnonymousSession.id == row.id)
                        .values(last_seen_at=now)
                    )
                    db.commit()
                else:
                    db.rollback()
                return SessionContext(session_id=row.id, token=token, set_cookie=False)
            db.rollback()
    return _create_session(db)


def get_session_id(request: Request, db: Session) -> str:
    """依赖：解析或签发会话，并把上下文交给中间件写回 Cookie。"""
    ctx = ensure_session(request, db)
    request.state.session_ctx = ctx
    return ctx.session_id


def lock_session_for_write(db: Session, session_id: str) -> None:
    """业务写入守卫：会话行共享锁，锁后才取 now（设计 2.4）。"""
    row = db.execute(
        select(
            AnonymousSession.expires_at,
            AnonymousSession.deletion_requested_at,
        )
        .where(AnonymousSession.id == session_id)
        .with_for_update(read=True)
    ).first()
    now = utcnow()
    if row is None or row.expires_at <= now or row.deletion_requested_at is not None:
        raise ApiError(401, SESSION_INVALID, "会话已失效，请重新开始")


def rotate_session_token(
    db: Session, session_id: str, user_id: str | None
) -> str:
    """登录/退出时轮换会话 token，并绑定或解绑用户。

    只轮换 token，不新建会话，保证会话 id 与历史数据保持不变；
    不在此处 commit，由调用方在同一事务内完成数据认领后一起提交。
    """
    row = db.execute(
        select(AnonymousSession)
        .where(AnonymousSession.id == session_id)
        .with_for_update()
    ).scalar_one_or_none()
    now = utcnow()
    if row is None or row.expires_at <= now or row.deletion_requested_at is not None:
        raise ApiError(401, SESSION_INVALID, "会话已失效，请重新开始")
    token = secrets.token_urlsafe(32)
    row.token_hash = _hash_token(token)
    row.user_id = user_id
    row.expires_at = now + _SESSION_TTL
    row.last_seen_at = now
    return token
