"""账号接口：注册、登录、退出与当前用户查询。"""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthContext,
    current_session_id,
    current_user,
    get_db,
    require_origin,
)
from app.core.config import API_V1_PREFIX
from app.core.responses import success_response
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services.auth import login, logout, register, user_to_dict
from app.services.session import SessionContext

router = APIRouter(prefix=f"{API_V1_PREFIX}/auth", tags=["auth"])


def _write_session_cookie(request: Request, session_id: str, token: str) -> None:
    """把轮换后的 token 交给中间件写回 HttpOnly Cookie。"""
    request.state.session_ctx = SessionContext(
        session_id=session_id, token=token, set_cookie=True
    )


@router.post("/register", dependencies=[Depends(require_origin)], status_code=201)
def register_endpoint(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
    session_id: str = Depends(current_session_id),
):
    result = register(db, session_id, payload)
    _write_session_cookie(request, session_id, result.token)
    return success_response(
        {"user": user_to_dict(result.user), "claimed": result.claimed},
        request,
        status_code=201,
    )


@router.post("/login", dependencies=[Depends(require_origin)])
def login_endpoint(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
    session_id: str = Depends(current_session_id),
):
    result = login(db, session_id, payload)
    _write_session_cookie(request, session_id, result.token)
    return success_response(
        {"user": user_to_dict(result.user), "claimed": result.claimed},
        request,
    )


@router.post("/logout", dependencies=[Depends(require_origin)])
def logout_endpoint(
    request: Request,
    db: Session = Depends(get_db),
    session_id: str = Depends(current_session_id),
):
    token = logout(db, session_id)
    _write_session_cookie(request, session_id, token)
    return success_response({"logged_out": True}, request)


@router.get("/me")
def me_endpoint(request: Request, auth: AuthContext = Depends(current_user)):
    return success_response({"user": user_to_dict(auth.user)}, request)
