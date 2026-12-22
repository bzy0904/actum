"""账号业务：注册、登录、退出、当前用户与匿名数据认领。

安全约定：
- 只用 scrypt 保存密码哈希，格式 `scrypt$n$r$p$salt$hash`，绝不保存明文；
- 校验哈希时使用 hmac.compare_digest，避免时序差异；
- 登录与注册成功后轮换会话 token，凭据只通过 HttpOnly Cookie 传递；
- 认领匿名数据与账号写入在同一事务内提交，不会部分成功。
"""

import hashlib
import hmac
import re
import secrets
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.clock import to_iso, utcnow
from app.core.errors import (
    EMAIL_TAKEN,
    INTERNAL_ERROR,
    INVALID_CREDENTIALS,
    SERVICE_UNAVAILABLE,
    USERNAME_TAKEN,
    VALIDATION_ERROR,
    ApiError,
)
from app.models.decision import Decision
from app.models.growth_card import GrowthCard
from app.models.todo import Todo
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services.session import rotate_session_token

# scrypt 参数：14 次方 N、块大小 8、并行 1，单次派生约几十毫秒
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SALT_BYTES = 16
_KEY_BYTES = 32
_HASH_PREFIX = "scrypt"

MIN_USERNAME = 3
MAX_USERNAME = 40
MAX_EMAIL = 120
MIN_PASSWORD = 8
MAX_PASSWORD = 64

# 允许中英文、数字、下划线、点与连字符，避免空白与不可见字符
_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.\-\u4e00-\u9fa5]+$")
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass
class AuthResult:
    user: User
    token: str
    claimed: dict[str, int]


def hash_password(password: str) -> str:
    """生成 scrypt 哈希，salt 随机，参数写入结果以便后续升级。"""
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_KEY_BYTES,
    )
    return (
        f"{_HASH_PREFIX}${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}"
        f"${salt.hex()}${digest.hex()}"
    )


def verify_password(password: str, encoded: str) -> bool:
    """校验密码；哈希格式异常时一律视为不匹配，不抛错。"""
    try:
        scheme, n_raw, r_raw, p_raw, salt_hex, digest_hex = encoded.split("$")
    except (AttributeError, ValueError):
        return False
    if scheme != _HASH_PREFIX:
        return False
    try:
        n, r, p = int(n_raw), int(r_raw), int(p_raw)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except ValueError:
        return False
    if not salt or not expected:
        return False
    actual = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected),
    )
    return hmac.compare_digest(actual, expected)


def user_to_dict(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "created_at": to_iso(user.created_at),
    }


def _normalize_username(value: str) -> str:
    username = value.strip()
    if len(username) < MIN_USERNAME or len(username) > MAX_USERNAME:
        raise ApiError(
            422,
            VALIDATION_ERROR,
            f"用户名长度需要在 {MIN_USERNAME}–{MAX_USERNAME} 个字符之间",
        )
    if not _USERNAME_PATTERN.fullmatch(username):
        raise ApiError(
            422, VALIDATION_ERROR, "用户名只能包含中英文、数字、下划线、点或连字符"
        )
    return username


def _normalize_email(value: str | None) -> str | None:
    if value is None:
        return None
    email = value.strip().lower()
    if not email:
        return None
    if len(email) > MAX_EMAIL:
        raise ApiError(422, VALIDATION_ERROR, f"邮箱长度不能超过 {MAX_EMAIL} 个字符")
    if not _EMAIL_PATTERN.fullmatch(email):
        raise ApiError(422, VALIDATION_ERROR, "邮箱格式不正确")
    return email


def _validate_password(value: str) -> str:
    if len(value) < MIN_PASSWORD or len(value) > MAX_PASSWORD:
        raise ApiError(
            422,
            VALIDATION_ERROR,
            f"密码长度需要在 {MIN_PASSWORD}–{MAX_PASSWORD} 位之间",
        )
    if not value.strip():
        raise ApiError(422, VALIDATION_ERROR, "密码不能为空白")
    return value


def _mysql_errno(exc: Exception) -> int | None:
    args = getattr(getattr(exc, "orig", None), "args", ())
    return args[0] if args and isinstance(args[0], int) else None


def claim_anonymous_data(db: Session, session_id: str, user_id: str) -> dict[str, int]:
    """把当前匿名会话下未归属的历史数据认领到账号，返回各表认领条数。

    只更新 user_id 仍为 NULL 的记录，已归属其他账号的数据不会被改动。
    """
    claimed: dict[str, int] = {}
    for name, model in (
        ("todos", Todo),
        ("growth_cards", GrowthCard),
        ("decisions", Decision),
    ):
        result = db.execute(
            update(model)
            .where(model.session_id == session_id, model.user_id.is_(None))
            .values(user_id=user_id)
        )
        claimed[name] = int(getattr(result, "rowcount", 0) or 0)
    return claimed


def register(db: Session, session_id: str, payload: RegisterRequest) -> AuthResult:
    username = _normalize_username(payload.username)
    email = _normalize_email(payload.email)
    _validate_password(payload.password)

    if (
        db.execute(select(User.id).where(User.username == username)).scalar_one_or_none()
        is not None
    ):
        raise ApiError(409, USERNAME_TAKEN, "该用户名已被注册")
    if email is not None and (
        db.execute(select(User.id).where(User.email == email)).scalar_one_or_none()
        is not None
    ):
        raise ApiError(409, EMAIL_TAKEN, "该邮箱已被注册")

    now = utcnow()
    user = User(
        id=str(uuid.uuid4()),
        username=username,
        email=email,
        password_hash=hash_password(payload.password),
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    try:
        # 会话配置为 autoflush=False，必须显式落库，
        # 后续认领 UPDATE 的 user_id 才能通过外键校验
        db.flush()
        # 会话绑定、token 轮换与历史数据认领在同一事务内完成
        token = rotate_session_token(db, session_id, user.id)
        claimed = claim_anonymous_data(db, session_id, user.id)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        detail = str(exc.orig)
        if "uq_users_username" in detail:
            raise ApiError(409, USERNAME_TAKEN, "该用户名已被注册") from exc
        if "uq_users_email" in detail:
            raise ApiError(409, EMAIL_TAKEN, "该邮箱已被注册") from exc
        raise ApiError(500, INTERNAL_ERROR, "服务端数据冲突") from exc
    except OperationalError as exc:
        db.rollback()
        if _mysql_errno(exc) in (1213, 1205):
            raise ApiError(503, SERVICE_UNAVAILABLE, "数据库繁忙，请稍后重试") from exc
        raise ApiError(500, INTERNAL_ERROR, "服务端错误") from exc

    return AuthResult(user=user, token=token, claimed=claimed)


def login(db: Session, session_id: str, payload: LoginRequest) -> AuthResult:
    identifier = payload.identifier.strip()
    if not identifier:
        raise ApiError(422, VALIDATION_ERROR, "请输入用户名或邮箱")

    user = db.execute(
        select(User).where(
            (User.username == identifier) | (User.email == identifier.lower())
        )
    ).scalar_one_or_none()
    # 用户不存在与密码错误返回同一错误，避免暴露账号是否注册
    if user is None or not verify_password(payload.password, user.password_hash):
        raise ApiError(401, INVALID_CREDENTIALS, "用户名或密码不正确")

    try:
        token = rotate_session_token(db, session_id, user.id)
        claimed = claim_anonymous_data(db, session_id, user.id)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(500, INTERNAL_ERROR, "服务端数据冲突") from exc
    except OperationalError as exc:
        db.rollback()
        if _mysql_errno(exc) in (1213, 1205):
            raise ApiError(503, SERVICE_UNAVAILABLE, "数据库繁忙，请稍后重试") from exc
        raise ApiError(500, INTERNAL_ERROR, "服务端错误") from exc

    return AuthResult(user=user, token=token, claimed=claimed)


def logout(db: Session, session_id: str) -> str:
    """退出登录：解绑会话与账号并轮换 token，账号数据全部保留。"""
    try:
        token = rotate_session_token(db, session_id, None)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(500, INTERNAL_ERROR, "服务端数据冲突") from exc
    except OperationalError as exc:
        db.rollback()
        if _mysql_errno(exc) in (1213, 1205):
            raise ApiError(503, SERVICE_UNAVAILABLE, "数据库繁忙，请稍后重试") from exc
        raise ApiError(500, INTERNAL_ERROR, "服务端错误") from exc
    return token
