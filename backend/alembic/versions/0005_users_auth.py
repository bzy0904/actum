"""第五次迁移：账号体系（users 与 user_id 归属）

Revision ID: 0005_users_auth
Revises: 0004_growth_cards
Create Date: 2026-12-17

范围：
- 新增 users 表（用户名必填且唯一，邮箱选填且唯一，只存密码哈希）；
- 给 anonymous_sessions、todos、growth_cards、decisions 增加可空 user_id 外键；
- 将 Todo、Decision 的幂等唯一键调整为按用户隔离，Progress 调整为按所属行动隔离；
- 不删除任何旧业务字段、不清空数据、不重建表；
- 匿名旧数据的 user_id 保持 NULL，等待用户注册或登录时按会话认领；
- downgrade 对称恢复本轮新增和替换的对象，不触碰其他原有表结构。
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision = "0005_users_auth"
down_revision = "0004_growth_cards"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", mysql.CHAR(36), nullable=False),
        sa.Column("username", sa.String(length=40), nullable=False),
        sa.Column("email", sa.String(length=120), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("username", name="uq_users_username"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )

    # 匿名会话：登录后绑定用户，退出登录时解绑
    op.add_column(
        "anonymous_sessions", sa.Column("user_id", mysql.CHAR(36), nullable=True)
    )
    op.create_index(
        "idx_anonymous_sessions_user_id", "anonymous_sessions", ["user_id"]
    )
    op.create_foreign_key(
        "fk_anonymous_sessions_user_id",
        "anonymous_sessions",
        "users",
        ["user_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    # 行动
    op.add_column("todos", sa.Column("user_id", mysql.CHAR(36), nullable=True))
    op.drop_constraint("uq_todos_session_client_request", "todos", type_="unique")
    op.create_index("idx_todos_user_created_at", "todos", ["user_id", "created_at"])
    op.create_index("idx_todos_user_status", "todos", ["user_id", "status"])
    op.create_foreign_key(
        "fk_todos_user_id",
        "todos",
        "users",
        ["user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    # 登录后的幂等键按用户隔离；user_id 为 NULL 的匿名旧数据不受影响
    op.create_unique_constraint(
        "uq_todos_user_client_request", "todos", ["user_id", "client_request_id"]
    )

    # 成长卡片
    op.add_column("growth_cards", sa.Column("user_id", mysql.CHAR(36), nullable=True))
    op.create_index(
        "idx_growth_cards_user_completed", "growth_cards", ["user_id", "completed_at"]
    )
    op.create_foreign_key(
        "fk_growth_cards_user_id",
        "growth_cards",
        "users",
        ["user_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    # 决定记录
    op.add_column("decisions", sa.Column("user_id", mysql.CHAR(36), nullable=True))
    op.drop_constraint(
        "uq_decisions_session_client_request", "decisions", type_="unique"
    )
    op.create_index("idx_decisions_user_created", "decisions", ["user_id", "created_at"])
    op.create_foreign_key(
        "fk_decisions_user_id",
        "decisions",
        "users",
        ["user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        "uq_decisions_user_client_request", "decisions", ["user_id", "client_request_id"]
    )

    # Progress 是 Todo 子资源：按所属行动隔离幂等键，避免同会话换账号相互影响
    op.drop_constraint(
        "uq_progress_session_client_request", "progress", type_="unique"
    )
    op.create_unique_constraint(
        "uq_progress_todo_client_request", "progress", ["todo_id", "client_request_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_progress_todo_client_request", "progress", type_="unique")
    op.create_unique_constraint(
        "uq_progress_session_client_request", "progress", ["session_id", "client_request_id"]
    )

    op.drop_constraint("fk_decisions_user_id", "decisions", type_="foreignkey")
    op.drop_constraint("uq_decisions_user_client_request", "decisions", type_="unique")
    op.drop_index("idx_decisions_user_created", table_name="decisions")
    op.create_unique_constraint(
        "uq_decisions_session_client_request",
        "decisions",
        ["session_id", "client_request_id"],
    )
    op.drop_column("decisions", "user_id")

    op.drop_constraint("fk_growth_cards_user_id", "growth_cards", type_="foreignkey")
    op.drop_index("idx_growth_cards_user_completed", table_name="growth_cards")
    op.drop_column("growth_cards", "user_id")

    op.drop_constraint("fk_todos_user_id", "todos", type_="foreignkey")
    op.drop_constraint("uq_todos_user_client_request", "todos", type_="unique")
    op.drop_index("idx_todos_user_status", table_name="todos")
    op.drop_index("idx_todos_user_created_at", table_name="todos")
    op.create_unique_constraint(
        "uq_todos_session_client_request", "todos", ["session_id", "client_request_id"]
    )
    op.drop_column("todos", "user_id")

    op.drop_constraint(
        "fk_anonymous_sessions_user_id", "anonymous_sessions", type_="foreignkey"
    )
    op.drop_index("idx_anonymous_sessions_user_id", table_name="anonymous_sessions")
    op.drop_column("anonymous_sessions", "user_id")

    op.drop_table("users")
