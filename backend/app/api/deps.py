"""API 公共依赖：数据库会话、匿名会话解析、当前用户鉴权与 Origin 校验。"""

from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import CORS_ALLOWED_ORIGINS
from app.core.database import SessionLocal
from app.core.errors import AUTH_REQUIRED, ORIGIN_NOT_ALLOWED, ApiError
from app.models.anonymous_session import AnonymousSession
from app.models.user import User
from app.services.session import get_session_id


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def current_session_id(request: Request, db: Session = Depends(get_db)) -> str:
    return get_session_id(request, db)


@dataclass
class AuthContext:
    """已登录用户与其当前会话；数据访问一律以 user_id 为准。"""

    user: User
    session_id: str


def current_user(
    request: Request,
    db: Session = Depends(get_db),
    session_id: str = Depends(current_session_id),
) -> AuthContext:
    """解析当前登录用户；未登录或会话未绑定账号时拒绝访问。"""
    user_id = db.execute(
        select(AnonymousSession.user_id).where(AnonymousSession.id == session_id)
    ).scalar_one_or_none()
    if user_id is None:
        raise ApiError(401, AUTH_REQUIRED, "请先登录后再继续")
    user = db.get(User, user_id)
    if user is None:
        raise ApiError(401, AUTH_REQUIRED, "请先登录后再继续")
    return AuthContext(user=user, session_id=session_id)


def require_login(auth: AuthContext = Depends(current_user)) -> None:
    """给不读取用户信息的接口（如 AI 接口）加登录门槛。"""
    return None


def require_origin(request: Request) -> None:
    """修改类请求必须来自精确白名单 Origin，缺失同样拒绝。"""
    origin = request.headers.get("origin")
    if not origin or origin not in CORS_ALLOWED_ORIGINS:
        raise ApiError(403, ORIGIN_NOT_ALLOWED, "请求来源不被允许")
