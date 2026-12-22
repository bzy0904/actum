"""用户数据隔离离线测试：所有读写按 user_id 限定，越权一律视为不存在。

约束：
- 用 fake 会话记录生成的 SQL 与写入对象，不连接 MySQL；
- 不修改、不删除任何真实数据。
"""

from __future__ import annotations

import unittest
import uuid
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import UniqueConstraint
from sqlalchemy.exc import IntegrityError

from app.api import decisions as decisions_api
from app.api import deps
from app.api.deps import AuthContext, current_user, get_db
from app.core.errors import (
    DECISION_NOT_FOUND,
    GROWTH_CARD_NOT_FOUND,
    TODO_HAS_GROWTH_CARD,
    TODO_NOT_FOUND,
    ApiError,
)
from app.main import app
from app.models.decision import Decision
from app.models.progress import Progress
from app.models.todo import Todo
from app.schemas.growth_card import GrowthCardCreate, GrowthCardUpdate
from app.schemas.progress import ProgressCreate
from app.schemas.todo import TodoCreate, TodoPatch
from app.services import decision as decision_service
from app.services import growth_card as growth_service
from app.services import progress as progress_service
from app.services import todo as todo_service

ORIGIN = "http://127.0.0.1:5173"
USER_A = "user-a"
USER_B = "user-b"


class FakeScalars:
    def all(self) -> list[Any]:
        return []


class FakeResult:
    def __init__(self, row: Any = None, rowcount: int = 0) -> None:
        self._row = row
        self.rowcount = rowcount

    def scalar_one_or_none(self) -> Any:
        return self._row

    def first(self) -> Any:
        return self._row

    def scalars(self) -> FakeScalars:
        return FakeScalars()


class RecordingSession:
    """所有查询都返回预置结果；不区分 SQL，只用于验证过滤条件与写入归属。"""

    def __init__(self, row: Any = None, rows: list[Any] | None = None) -> None:
        self.row = row
        # rows 按调用顺序依次返回，用于需要多次查询的用例（先查行动、再查成长卡片）
        self.rows: list[Any] = list(rows or [])
        self.statements: list[Any] = []
        self.added: list[Any] = []
        self.deleted: list[Any] = []
        self.commits = 0
        self.rollbacks = 0

    def execute(self, statement: Any) -> FakeResult:
        self.statements.append(statement)
        if self.rows:
            return FakeResult(self.rows.pop(0))
        return FakeResult(self.row)

    def add(self, instance: Any) -> None:
        self.added.append(instance)

    def delete(self, instance: Any) -> None:
        self.deleted.append(instance)

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1

    def sql(self) -> str:
        return " ".join(str(statement) for statement in self.statements)


class ProgressReplaySession(RecordingSession):
    """模拟数据库归属过滤；未按行动和用户查重时会返回其他账号的进展。"""

    def __init__(self, foreign_progress: Any) -> None:
        super().__init__(row=None)
        self.foreign_progress = foreign_progress

    def execute(self, statement: Any) -> FakeResult:
        sql = str(statement)
        if "FROM progress" in sql and sql.lstrip().upper().startswith("SELECT"):
            self.statements.append(statement)
            scoped = all(
                marker in sql
                for marker in ("JOIN todos", "todos.user_id", "progress.todo_id")
            )
            return FakeResult(None if scoped else self.foreign_progress)
        return super().execute(statement)


def todo_payload(source_type: str = "deep") -> TodoCreate:
    return TodoCreate(
        title="复盘一次跨专业选择",
        goal="确认是否跨专业考研",
        next_action="先约两位学长聊一小时",
        source_type=source_type,
    )


class ListScopeTests(unittest.TestCase):
    """列表查询必须按 user_id 过滤，不能带出其他用户的记录。"""

    def test_todo_list_is_scoped_by_user(self) -> None:
        db = RecordingSession()

        todo_service.list_todos(db, USER_A, None)  # type: ignore[arg-type]

        self.assertIn("todos.user_id", db.sql())

    def test_growth_card_list_is_scoped_by_user(self) -> None:
        db = RecordingSession()

        growth_service.list_growth_cards(db, USER_A)  # type: ignore[arg-type]

        self.assertIn("growth_cards.user_id", db.sql())

    def test_decision_list_is_scoped_by_user(self) -> None:
        db = RecordingSession()

        decision_service.list_decisions(db, USER_A)  # type: ignore[arg-type]

        self.assertIn("decisions.user_id", db.sql())


class CorsPreflightTests(unittest.TestCase):
    """三类历史记录的 DELETE 预检都必须直接由 CORS 中间件放行。"""

    def test_delete_preflight_allowed_for_history_resources(self) -> None:
        client = TestClient(app)
        for path in (
            "/api/v1/todos/todo-id",
            "/api/v1/decisions/decision-id",
            "/api/v1/growth-cards/card-id",
        ):
            with self.subTest(path=path):
                response = client.options(
                    path,
                    headers={
                        "Origin": ORIGIN,
                        "Access-Control-Request-Method": "DELETE",
                    },
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["access-control-allow-origin"], ORIGIN)
                self.assertIn("DELETE", response.headers["access-control-allow-methods"])


class IdempotencyScopeTests(unittest.TestCase):
    def test_model_constraints_match_post_auth_idempotency_scope(self) -> None:
        expected = {
            Todo: ("uq_todos_user_client_request", ("user_id", "client_request_id")),
            Decision: (
                "uq_decisions_user_client_request",
                ("user_id", "client_request_id"),
            ),
            Progress: (
                "uq_progress_todo_client_request",
                ("todo_id", "client_request_id"),
            ),
        }
        for model, (name, columns) in expected.items():
            with self.subTest(model=model.__tablename__):
                constraints = {
                    constraint.name: tuple(column.name for column in constraint.columns)
                    for constraint in model.__table__.constraints
                    if isinstance(constraint, UniqueConstraint)
                }
                self.assertEqual(constraints.get(name), columns)
                self.assertNotIn(
                    f"uq_{model.__tablename__}_session_client_request", constraints
                )

    def test_progress_replay_cannot_read_previous_account_in_same_session(self) -> None:
        payload = ProgressCreate(summary="只属于自己的进展")
        foreign_progress = SimpleNamespace(
            request_hash=progress_service._request_hash(
                "todo-of-a", payload.summary, None, None
            )
        )
        db = ProgressReplaySession(foreign_progress)

        with (
            patch.object(progress_service, "lock_session_for_write"),
            patch.object(
                progress_service,
                "progress_to_dict",
                return_value={"id": "private-progress-of-a"},
            ),
            self.assertRaises(ApiError) as ctx,
        ):
            progress_service.create_progress(
                db,  # type: ignore[arg-type]
                "session-shared",
                USER_B,
                "todo-of-a",
                "shared-idempotency-key",
                payload,
            )

        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.code, TODO_NOT_FOUND)
        self.assertEqual(db.added, [])
        self.assertEqual(db.commits, 0)


class CrossUserWriteTests(unittest.TestCase):
    """用户 A 拿用户 B 的资源 ID 操作时，一律返回找不到。"""

    def setUp(self) -> None:
        for module in (
            todo_service,
            growth_service,
            progress_service,
        ):
            lock_patch = patch.object(module, "lock_session_for_write")
            lock_patch.start()
            self.addCleanup(lock_patch.stop)

    def test_patch_other_users_todo_is_not_found(self) -> None:
        db = RecordingSession(row=None)

        with self.assertRaises(ApiError) as ctx:
            todo_service.patch_todo(
                db,  # type: ignore[arg-type]
                "session-a",
                USER_A,
                "todo-of-b",
                0,
                TodoPatch(title="篡改标题"),
            )

        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.code, TODO_NOT_FOUND)
        self.assertIn("todos.user_id", db.sql())
        self.assertEqual(db.added, [])

    def test_update_other_users_growth_card_is_not_found(self) -> None:
        db = RecordingSession(row=None)

        with self.assertRaises(ApiError) as ctx:
            growth_service.update_growth_card(
                db,  # type: ignore[arg-type]
                "session-a",
                USER_A,
                "card-of-b",
                GrowthCardUpdate(name="篡改能力"),
            )

        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.code, GROWTH_CARD_NOT_FOUND)
        self.assertIn("growth_cards.user_id", db.sql())

    def test_delete_other_users_growth_card_is_not_found(self) -> None:
        db = RecordingSession(row=None)

        with self.assertRaises(ApiError) as ctx:
            growth_service.delete_growth_card(
                db,  # type: ignore[arg-type]
                "session-a",
                USER_A,
                "card-of-b",
            )

        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.code, GROWTH_CARD_NOT_FOUND)
        self.assertIn("growth_cards.user_id", db.sql())

    def test_create_growth_card_from_other_users_todo_is_not_found(self) -> None:
        db = RecordingSession(row=None)

        with self.assertRaises(ApiError) as ctx:
            growth_service.create_growth_card(
                db,  # type: ignore[arg-type]
                "session-a",
                USER_A,
                GrowthCardCreate(
                    source_todo_id=str(uuid.uuid4()),
                    name="能力",
                    achievement="成果",
                    reflection="复盘",
                ),
            )

        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.code, TODO_NOT_FOUND)
        self.assertIn("todos.user_id", db.sql())

    def test_list_other_users_progress_is_not_found(self) -> None:
        db = RecordingSession(row=None)

        with self.assertRaises(ApiError) as ctx:
            progress_service.list_progress(db, USER_A, "todo-of-b")  # type: ignore[arg-type]

        self.assertEqual(ctx.exception.status_code, 404)
        self.assertIn("todos.user_id", db.sql())


class TodoOwnershipTests(unittest.TestCase):
    def setUp(self) -> None:
        lock_patch = patch.object(todo_service, "lock_session_for_write")
        lock_patch.start()
        self.addCleanup(lock_patch.stop)

    def test_created_todo_binds_session_and_user(self) -> None:
        db = RecordingSession()

        todo_service.create_todo(
            db,  # type: ignore[arg-type]
            "session-a",
            USER_A,
            str(uuid.uuid4()),
            todo_payload("deep"),
        )

        stored = db.added[0]
        self.assertEqual(stored.session_id, "session-a")
        self.assertEqual(stored.user_id, USER_A)
        self.assertEqual(stored.source_type, "deep")


class TodoApiOwnershipTests(unittest.TestCase):
    """接口层：Deep 与 Impulse 创建的行动归属当前登录用户。"""

    def setUp(self) -> None:
        self.db = RecordingSession()
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[current_user] = lambda: AuthContext(
            user=SimpleNamespace(id=USER_A), session_id="session-a"
        )
        self.addCleanup(app.dependency_overrides.clear)
        origin_patch = patch.object(deps, "CORS_ALLOWED_ORIGINS", [ORIGIN])
        origin_patch.start()
        self.addCleanup(origin_patch.stop)
        lock_patch = patch.object(todo_service, "lock_session_for_write")
        lock_patch.start()
        self.addCleanup(lock_patch.stop)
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
            headers={"Idempotency-Key": str(uuid.uuid4()), "Origin": ORIGIN},
        )

    def test_deep_todo_belongs_to_current_user(self) -> None:
        response = self._post("deep")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.db.added[0].user_id, USER_A)
        self.assertEqual(self.db.added[0].source_type, "deep")

    def test_impulse_todo_belongs_to_current_user(self) -> None:
        response = self._post("impulse")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.db.added[0].user_id, USER_A)
        self.assertEqual(self.db.added[0].source_type, "impulse")


class QuickDoesNotPersistTests(unittest.TestCase):
    """Quick 只返回建议，不写任何记录。"""

    def setUp(self) -> None:
        self.db = RecordingSession()
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[current_user] = lambda: AuthContext(
            user=SimpleNamespace(id=USER_A), session_id="session-a"
        )
        self.addCleanup(app.dependency_overrides.clear)
        origin_patch = patch.object(deps, "CORS_ALLOWED_ORIGINS", [ORIGIN])
        origin_patch.start()
        self.addCleanup(origin_patch.stop)
        self.client = TestClient(app)

    def test_quick_does_not_write_records(self) -> None:
        quick_patch = patch.object(
            decisions_api,
            "generate_quick_ai",
            AsyncMock(
                return_value={
                    "mode": "quick",
                    "main_direction": "先别急着答应",
                    "reason": "信息还不完整",
                    "next_step": "先问清楚对方的具体期待",
                    "risk_notice": "",
                    "needs_clarification": False,
                    "clarifying_question": "",
                    "result_source": "ai",
                }
            ),
        )
        quick_patch.start()
        self.addCleanup(quick_patch.stop)

        response = self.client.post(
            "/api/v1/decisions/quick",
            json={"question": "今天吃什么？"},
            headers={"Origin": ORIGIN},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.db.added, [])
        self.assertEqual(self.db.commits, 0)
        self.assertEqual(self.db.statements, [])


class DeleteOwnershipTests(unittest.TestCase):
    """删除只作用于当前用户自己的记录；不连带删除其他业务类型。"""

    def setUp(self) -> None:
        for module in (todo_service, decision_service):
            lock_patch = patch.object(module, "lock_session_for_write")
            lock_patch.start()
            self.addCleanup(lock_patch.stop)

    def test_delete_other_users_todo_is_not_found(self) -> None:
        db = RecordingSession(row=None)

        with self.assertRaises(ApiError) as ctx:
            todo_service.delete_todo(
                db,  # type: ignore[arg-type]
                "session-a",
                USER_A,
                "todo-of-b",
            )

        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.code, TODO_NOT_FOUND)
        self.assertIn("todos.user_id", db.sql())
        self.assertEqual(db.deleted, [])
        self.assertEqual(db.commits, 0)

    def test_delete_own_todo_removes_its_progress_and_commits(self) -> None:
        todo_row = SimpleNamespace(id="todo-a")
        db = RecordingSession(rows=[todo_row, None])

        todo_service.delete_todo(
            db,  # type: ignore[arg-type]
            "session-a",
            USER_A,
            "todo-a",
        )

        self.assertEqual([row.id for row in db.deleted], ["todo-a"])
        self.assertIn("DELETE FROM progress", db.sql())
        self.assertIn("todos.user_id", db.sql())
        # 不查询、不删除成长卡片以外的业务表
        self.assertNotIn("DELETE FROM growth_cards", db.sql())
        self.assertNotIn("decisions", db.sql())
        self.assertEqual(db.commits, 1)

    def test_delete_todo_with_growth_card_from_other_session_is_blocked(self) -> None:
        todo_row = SimpleNamespace(id="todo-a", session_id="session-a")
        db = RecordingSession(rows=[todo_row, "card-of-a"])

        with self.assertRaises(ApiError) as ctx:
            todo_service.delete_todo(
                db,  # type: ignore[arg-type]
                "session-b",
                USER_A,
                "todo-a",
            )

        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.code, TODO_HAS_GROWTH_CARD)
        self.assertIn("growth_cards.user_id", db.sql())
        self.assertNotIn("growth_cards.session_id", db.sql())
        self.assertEqual(db.deleted, [])
        self.assertEqual(db.commits, 0)

    def test_concurrent_growth_card_foreign_key_conflict_is_blocked(self) -> None:
        todo_row = SimpleNamespace(id="todo-a", session_id="session-a")
        db = RecordingSession(rows=[todo_row, None])
        db.commit = MagicMock(
            side_effect=IntegrityError(
                "DELETE FROM todos",
                {},
                Exception(1451, "Cannot delete or update a parent row"),
            )
        )

        with self.assertRaises(ApiError) as ctx:
            todo_service.delete_todo(
                db,  # type: ignore[arg-type]
                "session-a",
                USER_A,
                "todo-a",
            )

        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.code, TODO_HAS_GROWTH_CARD)
        self.assertEqual(db.rollbacks, 1)

    def test_delete_other_users_decision_is_not_found(self) -> None:
        db = RecordingSession(row=None)

        with self.assertRaises(ApiError) as ctx:
            decision_service.delete_decision(
                db,  # type: ignore[arg-type]
                "session-a",
                USER_A,
                "decision-of-b",
            )

        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.code, DECISION_NOT_FOUND)
        self.assertIn("decisions.user_id", db.sql())
        self.assertEqual(db.deleted, [])
        self.assertEqual(db.commits, 0)

    def test_delete_own_decision_only_deletes_decision(self) -> None:
        decision_row = SimpleNamespace(id="decision-a")
        db = RecordingSession(rows=[decision_row])

        decision_service.delete_decision(
            db,  # type: ignore[arg-type]
            "session-a",
            USER_A,
            "decision-a",
        )

        self.assertEqual([row.id for row in db.deleted], ["decision-a"])
        self.assertIn("decisions.user_id", db.sql())
        self.assertNotIn("todos", db.sql())
        self.assertNotIn("growth_cards", db.sql())
        self.assertEqual(db.commits, 1)

    def test_repeated_delete_decision_is_not_found(self) -> None:
        # 第二次删除时记录已不存在，按约定返回 404
        db = RecordingSession(row=None)

        with self.assertRaises(ApiError) as ctx:
            decision_service.delete_decision(
                db,  # type: ignore[arg-type]
                "session-a",
                USER_A,
                "decision-a",
            )

        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.code, DECISION_NOT_FOUND)


class DeleteApiAuthTests(unittest.TestCase):
    """接口层：未登录不能删除任何记录。"""

    def setUp(self) -> None:
        self.db = RecordingSession()
        app.dependency_overrides[get_db] = lambda: self.db
        self.addCleanup(app.dependency_overrides.clear)
        origin_patch = patch.object(deps, "CORS_ALLOWED_ORIGINS", [ORIGIN])
        origin_patch.start()
        self.addCleanup(origin_patch.stop)
        self.client = TestClient(app)

    def test_delete_todo_requires_login(self) -> None:
        response = self.client.delete(
            "/api/v1/todos/todo-a", headers={"Origin": ORIGIN}
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], "AUTH_REQUIRED")
        self.assertEqual(self.db.deleted, [])

    def test_delete_decision_requires_login(self) -> None:
        response = self.client.delete(
            "/api/v1/decisions/decision-a", headers={"Origin": ORIGIN}
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], "AUTH_REQUIRED")
        self.assertEqual(self.db.deleted, [])


if __name__ == "__main__":
    unittest.main()
