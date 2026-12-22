"""账号体系离线测试：注册、登录、退出、密码哈希与登录态恢复。

约束：
- 使用标准库 unittest 与 unittest.mock；
- 用 fake 会话替换数据库会话，不连接 MySQL、不读写任何真实数据；
- 不读取或输出 .env 中的密钥。
"""

from __future__ import annotations

import importlib.util
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.api import deps
from app.api.deps import current_session_id, get_db
from app.core.clock import utcnow
from app.core.errors import (
    AUTH_REQUIRED,
    EMAIL_TAKEN,
    INVALID_CREDENTIALS,
    USERNAME_TAKEN,
    ApiError,
)
from app.main import app
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services import auth as auth_service

ORIGIN = "http://127.0.0.1:5173"


def load_users_auth_migration() -> Any:
    path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "0005_users_auth.py"
    )
    spec = importlib.util.spec_from_file_location("test_0005_users_auth", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("无法加载 0005_users_auth 迁移")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


users_auth_migration = load_users_auth_migration()


class FakeResult:
    def __init__(self, row: Any = None, rowcount: int = 0) -> None:
        self._row = row
        self.rowcount = rowcount

    def scalar_one_or_none(self) -> Any:
        return self._row

    def first(self) -> Any:
        return self._row


class FakeSession:
    """按顺序返回预置结果；记录执行过的语句与写入对象。"""

    def __init__(self, rows: list[FakeResult] | None = None, user: Any = None) -> None:
        self.rows = list(rows or [])
        self.user = user
        self.statements: list[Any] = []
        self.added: list[Any] = []
        self.commits = 0
        self.rollbacks = 0
        self.flushes = 0

    def execute(self, statement: Any) -> FakeResult:
        self.statements.append(statement)
        if self.rows:
            return self.rows.pop(0)
        return FakeResult()

    def add(self, instance: Any) -> None:
        self.added.append(instance)

    def flush(self) -> None:
        # 会话配置 autoflush=False，注册时必须显式 flush 才能通过外键校验
        self.flushes += 1

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1

    def get(self, _model: Any, _ident: Any) -> Any:
        return self.user


def make_session_row(user_id: str | None = None) -> SimpleNamespace:
    now = utcnow()
    return SimpleNamespace(
        id="session-1",
        token_hash="old-token-hash",
        user_id=user_id,
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(days=30),
        deletion_requested_at=None,
    )


def make_user(password: str = "secret123") -> User:
    now = utcnow()
    return User(
        id="user-1",
        username="alice",
        email="alice@example.com",
        password_hash=auth_service.hash_password(password),
        created_at=now,
        updated_at=now,
    )


class PasswordHashTests(unittest.TestCase):
    def test_hash_is_not_plaintext_and_verifies(self) -> None:
        encoded = auth_service.hash_password("secret123")

        self.assertNotIn("secret123", encoded)
        self.assertTrue(encoded.startswith("scrypt$"))
        self.assertTrue(auth_service.verify_password("secret123", encoded))

    def test_wrong_password_is_rejected(self) -> None:
        encoded = auth_service.hash_password("secret123")

        self.assertFalse(auth_service.verify_password("secret124", encoded))

    def test_same_password_uses_different_salt(self) -> None:
        first = auth_service.hash_password("secret123")
        second = auth_service.hash_password("secret123")

        self.assertNotEqual(first, second)

    def test_malformed_hash_is_rejected(self) -> None:
        self.assertFalse(auth_service.verify_password("secret123", "plain-text"))
        self.assertFalse(auth_service.verify_password("secret123", "scrypt$bad"))


class RegisterTests(unittest.TestCase):
    def _rows(self, with_email: bool) -> tuple[list[FakeResult], SimpleNamespace]:
        session_row = make_session_row()
        rows = [FakeResult(None)]
        if with_email:
            rows.append(FakeResult(None))
        rows.append(FakeResult(session_row))
        rows.extend(
            [
                FakeResult(None, rowcount=3),
                FakeResult(None, rowcount=2),
                FakeResult(None, rowcount=1),
            ]
        )
        return rows, session_row

    def test_register_creates_user_and_claims_anonymous_data(self) -> None:
        rows, session_row = self._rows(with_email=True)
        db = FakeSession(rows=rows)

        result = auth_service.register(
            db,  # type: ignore[arg-type]
            "session-1",
            RegisterRequest(
                username="alice", email="Alice@Example.com", password="secret123"
            ),
        )

        created = db.added[0]
        self.assertEqual(created.username, "alice")
        self.assertEqual(created.email, "alice@example.com")
        self.assertNotEqual(created.password_hash, "secret123")
        self.assertTrue(created.password_hash.startswith("scrypt$"))
        self.assertEqual(result.claimed, {"todos": 3, "growth_cards": 2, "decisions": 1})
        # 会话绑定新账号并轮换 token
        self.assertEqual(session_row.user_id, created.id)
        self.assertNotEqual(session_row.token_hash, "old-token-hash")
        # 先落库用户，再执行认领 UPDATE，避免外键校验失败
        self.assertEqual(db.flushes, 1)
        self.assertEqual(db.commits, 1)

    def test_register_without_email(self) -> None:
        rows, _ = self._rows(with_email=False)
        db = FakeSession(rows=rows)

        result = auth_service.register(
            db,  # type: ignore[arg-type]
            "session-1",
            RegisterRequest(username="alice", password="secret123"),
        )

        self.assertIsNone(result.user.email)

    def test_duplicate_username_is_rejected(self) -> None:
        db = FakeSession(rows=[FakeResult("existing-user")])

        with self.assertRaises(ApiError) as ctx:
            auth_service.register(
                db,  # type: ignore[arg-type]
                "session-1",
                RegisterRequest(username="alice", password="secret123"),
            )

        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.code, USERNAME_TAKEN)
        self.assertEqual(db.added, [])

    def test_duplicate_email_is_rejected(self) -> None:
        db = FakeSession(rows=[FakeResult(None), FakeResult("existing-user")])

        with self.assertRaises(ApiError) as ctx:
            auth_service.register(
                db,  # type: ignore[arg-type]
                "session-1",
                RegisterRequest(
                    username="alice",
                    email="alice@example.com",
                    password="secret123",
                ),
            )

        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.code, EMAIL_TAKEN)

    def test_short_password_is_rejected(self) -> None:
        db = FakeSession()

        with self.assertRaises(ApiError) as ctx:
            auth_service.register(
                db,  # type: ignore[arg-type]
                "session-1",
                RegisterRequest(username="alice", password="1234567"),
            )

        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(db.added, [])

    def test_blank_username_is_rejected(self) -> None:
        db = FakeSession()

        with self.assertRaises(ApiError) as ctx:
            auth_service.register(
                db,  # type: ignore[arg-type]
                "session-1",
                RegisterRequest(username="  ", password="secret123"),
            )

        self.assertEqual(ctx.exception.status_code, 422)


class LoginTests(unittest.TestCase):
    def test_login_success_claims_data_and_rotates_token(self) -> None:
        user = make_user()
        session_row = make_session_row()
        db = FakeSession(
            rows=[
                FakeResult(user),
                FakeResult(session_row),
                FakeResult(None, rowcount=0),
                FakeResult(None, rowcount=0),
                FakeResult(None, rowcount=0),
            ]
        )

        result = auth_service.login(
            db,  # type: ignore[arg-type]
            "session-1",
            LoginRequest(identifier="alice", password="secret123"),
        )

        self.assertEqual(result.user.id, user.id)
        self.assertEqual(session_row.user_id, user.id)
        self.assertNotEqual(session_row.token_hash, "old-token-hash")
        self.assertEqual(db.commits, 1)

    def test_wrong_password_is_rejected(self) -> None:
        db = FakeSession(rows=[FakeResult(make_user())])

        with self.assertRaises(ApiError) as ctx:
            auth_service.login(
                db,  # type: ignore[arg-type]
                "session-1",
                LoginRequest(identifier="alice", password="wrong-password"),
            )

        self.assertEqual(ctx.exception.status_code, 401)
        self.assertEqual(ctx.exception.code, INVALID_CREDENTIALS)

    def test_unknown_account_is_rejected(self) -> None:
        db = FakeSession(rows=[FakeResult(None)])

        with self.assertRaises(ApiError) as ctx:
            auth_service.login(
                db,  # type: ignore[arg-type]
                "session-1",
                LoginRequest(identifier="nobody", password="secret123"),
            )

        self.assertEqual(ctx.exception.status_code, 401)
        self.assertEqual(ctx.exception.code, INVALID_CREDENTIALS)


class LogoutTests(unittest.TestCase):
    def test_logout_unbinds_user_and_rotates_token(self) -> None:
        session_row = make_session_row(user_id="user-1")
        db = FakeSession(rows=[FakeResult(session_row)])

        token = auth_service.logout(db, "session-1")  # type: ignore[arg-type]

        self.assertIsNone(session_row.user_id)
        self.assertNotEqual(session_row.token_hash, "old-token-hash")
        self.assertTrue(token)
        self.assertEqual(db.commits, 1)


class ClaimTests(unittest.TestCase):
    def test_claim_only_touches_unowned_rows_of_current_session(self) -> None:
        db = FakeSession(
            rows=[
                FakeResult(None, rowcount=4),
                FakeResult(None, rowcount=0),
                FakeResult(None, rowcount=2),
            ]
        )

        claimed = auth_service.claim_anonymous_data(
            db,  # type: ignore[arg-type]
            "session-1",
            "user-1",
        )

        self.assertEqual(claimed, {"todos": 4, "growth_cards": 0, "decisions": 2})
        self.assertEqual(len(db.statements), 3)
        for statement in db.statements:
            sql = str(statement)
            # 只认领当前会话中尚未归属账号的数据，不删除、不覆盖已归属数据
            self.assertIn("user_id IS NULL", sql)
            self.assertIn("session_id", sql)
            self.assertNotIn("DELETE", sql.upper())


class UsersAuthMigrationTests(unittest.TestCase):
    def test_upgrade_replaces_legacy_idempotency_constraints(self) -> None:
        op = MagicMock()

        with patch.object(users_auth_migration, "op", op):
            users_auth_migration.upgrade()

        dropped = {
            call.args[0]
            for call in op.drop_constraint.call_args_list
            if call.kwargs.get("type_") == "unique"
        }
        created = {call.args[0] for call in op.create_unique_constraint.call_args_list}
        self.assertEqual(
            dropped,
            {
                "uq_todos_session_client_request",
                "uq_decisions_session_client_request",
                "uq_progress_session_client_request",
            },
        )
        self.assertEqual(
            created,
            {
                "uq_todos_user_client_request",
                "uq_decisions_user_client_request",
                "uq_progress_todo_client_request",
            },
        )

    def test_downgrade_drops_foreign_keys_before_dependent_indexes(self) -> None:
        events: list[str] = []
        op = MagicMock()
        op.drop_constraint.side_effect = lambda name, *args, **kwargs: events.append(name)
        op.drop_index.side_effect = lambda name, *args, **kwargs: events.append(name)

        with patch.object(users_auth_migration, "op", op):
            users_auth_migration.downgrade()

        dependencies = {
            "fk_decisions_user_id": (
                "uq_decisions_user_client_request",
                "idx_decisions_user_created",
            ),
            "fk_growth_cards_user_id": ("idx_growth_cards_user_completed",),
            "fk_todos_user_id": (
                "uq_todos_user_client_request",
                "idx_todos_user_status",
                "idx_todos_user_created_at",
            ),
            "fk_anonymous_sessions_user_id": ("idx_anonymous_sessions_user_id",),
        }
        for foreign_key, indexes in dependencies.items():
            for index in indexes:
                with self.subTest(foreign_key=foreign_key, index=index):
                    self.assertLess(events.index(foreign_key), events.index(index))
        restored = {call.args[0] for call in op.create_unique_constraint.call_args_list}
        self.assertEqual(
            restored,
            {
                "uq_todos_session_client_request",
                "uq_decisions_session_client_request",
                "uq_progress_session_client_request",
            },
        )
        op.drop_table.assert_called_once_with("users")


class AuthApiTests(unittest.TestCase):
    def setUp(self) -> None:
        origin_patch = patch.object(deps, "CORS_ALLOWED_ORIGINS", [ORIGIN])
        origin_patch.start()
        self.addCleanup(origin_patch.stop)
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app)

    def _login_state(self, db: FakeSession) -> None:
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[current_session_id] = lambda: "session-1"

    def test_me_restores_login_state(self) -> None:
        user = make_user()
        self._login_state(FakeSession(rows=[FakeResult(user.id)], user=user))

        response = self.client.get("/api/v1/auth/me")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["data"]["user"]["username"], "alice")
        self.assertNotIn("password_hash", body["data"]["user"])

    def test_me_rejects_anonymous_session(self) -> None:
        self._login_state(FakeSession(rows=[FakeResult(None)]))

        response = self.client.get("/api/v1/auth/me")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], AUTH_REQUIRED)

    def test_logout_endpoint_unbinds_session(self) -> None:
        session_row = make_session_row(user_id="user-1")
        self._login_state(FakeSession(rows=[FakeResult(session_row)]))

        response = self.client.post("/api/v1/auth/logout", headers={"Origin": ORIGIN})

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(session_row.user_id)
        self.assertNotEqual(session_row.token_hash, "old-token-hash")


class AiRequiresLoginTests(unittest.TestCase):
    """未登录时 AI 接口和个人数据接口都必须拒绝。"""

    def setUp(self) -> None:
        origin_patch = patch.object(deps, "CORS_ALLOWED_ORIGINS", [ORIGIN])
        origin_patch.start()
        self.addCleanup(origin_patch.stop)
        self.addCleanup(app.dependency_overrides.clear)
        app.dependency_overrides[get_db] = lambda: FakeSession(rows=[FakeResult(None)])
        app.dependency_overrides[current_session_id] = lambda: "session-1"
        self.client = TestClient(app)

    def _assert_unauthorized(self, response: Any) -> None:
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], AUTH_REQUIRED)

    def test_deep_ai_requires_login(self) -> None:
        response = self.client.post(
            "/api/v1/ai/deep/reply",
            json={"intent": "opening", "question": "要不要跨专业考研？"},
            headers={"Origin": ORIGIN},
        )

        self._assert_unauthorized(response)

    def test_quick_ai_requires_login(self) -> None:
        response = self.client.post(
            "/api/v1/decisions/quick",
            json={"question": "今天吃什么？"},
            headers={"Origin": ORIGIN},
        )

        self._assert_unauthorized(response)

    def test_impulse_ai_requires_login(self) -> None:
        response = self.client.post(
            "/api/v1/decisions/impulse-review",
            json={"question": "想买一台相机"},
            headers={"Origin": ORIGIN},
        )

        self._assert_unauthorized(response)

    def test_todo_list_requires_login(self) -> None:
        response = self.client.get("/api/v1/todos")

        self._assert_unauthorized(response)

    def test_growth_card_list_requires_login(self) -> None:
        response = self.client.get("/api/v1/growth-cards")

        self._assert_unauthorized(response)


if __name__ == "__main__":
    unittest.main()
