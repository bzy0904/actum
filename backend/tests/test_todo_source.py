"""Stage D1：Todo 来源准入白名单的离线自动化测试。

约束：
- 使用 Python 标准库 unittest 与 unittest.mock；
- 用 fake 会话替换数据库会话，不连接 MySQL、不读写任何表；
- 不读取或输出 .env 中的密钥。
"""

from __future__ import annotations

import importlib
import os
import unittest
import uuid
from datetime import date
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

import app.core.config as config
from app.api import deps
from app.api.deps import AuthContext, current_user, get_db
from app.core.errors import IDEMPOTENCY_CONFLICT, SOURCE_NOT_SUPPORTED, ApiError
from app.main import app
from app.schemas.todo import TodoCreate
from app.services import todo as todo_service

ORIGIN = "http://127.0.0.1:5173"


def todo_payload(source_type: str = "impulse", **overrides: Any) -> TodoCreate:
    data: dict[str, Any] = {
        "title": "先放进清单观察三天",
        "goal": "想买一台相机",
        "next_action": "三天内不下单，只记录想买的次数",
        "source_type": source_type,
    }
    data.update(overrides)
    return TodoCreate(**data)


class FakeResult:
    def __init__(self, row: Any) -> None:
        self._row = row

    def scalar_one_or_none(self) -> Any:
        return self._row


class FakeSession:
    """只实现 create_todo 会用到的方法；duplicate=True 时模拟唯一键冲突。"""

    def __init__(self, existing: Any = None, duplicate: bool = False) -> None:
        self.existing = existing
        self.duplicate = duplicate
        self.added: list[Any] = []
        self.committed = 0
        self.rolled_back = 0

    def add(self, instance: Any) -> None:
        self.added.append(instance)

    def commit(self) -> None:
        if self.duplicate:
            self.duplicate = False
            raise IntegrityError(
                "INSERT INTO todos ...",
                {},
                Exception(
                    1062,
                    "Duplicate entry for key 'uq_todos_user_client_request'",
                ),
            )
        self.committed += 1

    def rollback(self) -> None:
        self.rolled_back += 1

    def execute(self, _statement: Any) -> FakeResult:
        return FakeResult(self.existing)


def create_todo(
    session: FakeSession,
    payload: TodoCreate,
    key: str | None = None,
) -> tuple[dict[str, Any], str]:
    return todo_service.create_todo(
        session,  # type: ignore[arg-type]
        "session-1",
        "user-1",
        key or str(uuid.uuid4()),
        payload,
    )


class SourceGateCase(unittest.TestCase):
    """统一替换会话行锁与来源白名单，避免依赖本机 .env。"""

    allowed: tuple[str, ...] = ("quick", "impulse", "deep")

    def setUp(self) -> None:
        lock_patch = patch.object(todo_service, "lock_session_for_write")
        lock_patch.start()
        self.addCleanup(lock_patch.stop)

        allow_patch = patch.object(
            todo_service, "TODO_ALLOWED_SOURCE_TYPES", list(self.allowed)
        )
        allow_patch.start()
        self.addCleanup(allow_patch.stop)

    def assert_source_rejected(self, source_type: str) -> None:
        with self.assertRaises(ApiError) as ctx:
            create_todo(FakeSession(), todo_payload(source_type))
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(ctx.exception.code, SOURCE_NOT_SUPPORTED)


class TodoSourceAllowedTests(SourceGateCase):
    def test_impulse_source_creates_todo(self) -> None:
        session = FakeSession()

        data, etag = create_todo(session, todo_payload("impulse"))

        self.assertEqual(data["source_type"], "impulse")
        self.assertEqual(data["status"], "todo")
        self.assertEqual(data["title"], "先放进清单观察三天")
        self.assertIsNone(data["due_date"])
        self.assertEqual(etag, '"0"')
        self.assertEqual(len(session.added), 1)
        self.assertEqual(session.committed, 1)

    def test_impulse_due_date_is_kept(self) -> None:
        data, _ = create_todo(
            FakeSession(), todo_payload("impulse", due_date=date(2026, 12, 17))
        )
        self.assertEqual(data["due_date"], "2026-12-17")

    def test_quick_source_still_creates_todo(self) -> None:
        data, _ = create_todo(FakeSession(), todo_payload("quick"))
        self.assertEqual(data["source_type"], "quick")

    def test_deep_source_creates_todo(self) -> None:
        data, _ = create_todo(FakeSession(), todo_payload("deep"))
        self.assertEqual(data["source_type"], "deep")

    def test_manual_source_stays_rejected(self) -> None:
        self.assert_source_rejected("manual")

    def test_unknown_source_stays_rejected(self) -> None:
        self.assert_source_rejected("brand_new_mode")


class TodoSourcePreChangeTests(SourceGateCase):
    """模拟修改前的默认白名单，确认旧行为确实会拒绝 impulse。"""

    allowed: tuple[str, ...] = ("quick",)

    def test_impulse_source_rejected_before_allowlist_open(self) -> None:
        self.assert_source_rejected("impulse")

    def test_quick_source_still_allowed(self) -> None:
        data, _ = create_todo(FakeSession(), todo_payload("quick"))
        self.assertEqual(data["source_type"], "quick")


class TodoIdempotencyTests(SourceGateCase):
    def _stored_todo(self) -> tuple[dict[str, Any], Any]:
        session = FakeSession()
        created, _ = create_todo(session, todo_payload("impulse"), "key-1")
        return created, session.added[0]

    def test_impulse_replay_returns_existing_todo(self) -> None:
        created, stored = self._stored_todo()
        replay_session = FakeSession(existing=stored, duplicate=True)

        replayed, etag = create_todo(replay_session, todo_payload("impulse"), "key-1")

        self.assertEqual(replayed["id"], created["id"])
        self.assertEqual(etag, '"0"')
        self.assertEqual(replay_session.committed, 0)
        # 冲突分支回滚一次，取到同内容记录后再回滚一次，均不产生新记录
        self.assertEqual(replay_session.rolled_back, 2)

    def test_impulse_same_key_different_content_conflicts(self) -> None:
        _, stored = self._stored_todo()
        conflict_session = FakeSession(existing=stored, duplicate=True)

        with self.assertRaises(ApiError) as ctx:
            create_todo(
                conflict_session,
                todo_payload("impulse", title="换一个标题"),
                "key-1",
            )

        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.code, IDEMPOTENCY_CONFLICT)


class TodoSourceApiTests(SourceGateCase):
    """接口层：确认 impulse 来源返回 201，非法来源仍是 422。"""

    def setUp(self) -> None:
        super().setUp()
        self.session = FakeSession()
        app.dependency_overrides[get_db] = lambda: self.session
        app.dependency_overrides[current_user] = lambda: AuthContext(
            user=SimpleNamespace(id="user-1"), session_id="session-1"
        )
        origin_patch = patch.object(deps, "CORS_ALLOWED_ORIGINS", [ORIGIN])
        origin_patch.start()
        self.addCleanup(origin_patch.stop)
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app)

    def _post(self, source_type: str) -> Any:
        return self.client.post(
            "/api/v1/todos",
            json={
                "title": "先放进清单观察三天",
                "goal": "想买一台相机",
                "next_action": "三天内不下单，只记录想买的次数",
                "source_type": source_type,
            },
            headers={
                "Idempotency-Key": str(uuid.uuid4()),
                "Origin": ORIGIN,
            },
        )

    def test_impulse_source_returns_201(self) -> None:
        response = self._post("impulse")

        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["data"]["source_type"], "impulse")
        self.assertEqual(body["data"]["status"], "todo")
        self.assertEqual(response.headers.get("etag"), '"0"')

    def test_deep_source_returns_201(self) -> None:
        response = self._post("deep")

        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["data"]["source_type"], "deep")

    def test_unauthorized_source_returns_422(self) -> None:
        response = self._post("manual")

        self.assertEqual(response.status_code, 422)
        body = response.json()
        self.assertFalse(body["success"])
        self.assertEqual(body["error"]["code"], SOURCE_NOT_SUPPORTED)


class TodoSourceConfigDefaultTests(unittest.TestCase):
    def test_default_allowlist_includes_impulse(self) -> None:
        try:
            with patch.dict(os.environ, {}, clear=True), patch("dotenv.load_dotenv"):
                reloaded = importlib.reload(config)
                self.assertEqual(
                    reloaded.TODO_ALLOWED_SOURCE_TYPES, ["quick", "impulse", "deep"]
                )
                # 决策白名单不受本次修改影响
                self.assertEqual(reloaded.DECISION_ALLOWED_MODES, ["deep"])
        finally:
            importlib.reload(config)


if __name__ == "__main__":
    unittest.main()
