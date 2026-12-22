"""第二次迁移：progress

Revision ID: 0002_progress
Revises: 0001_initial
Create Date: 2026-11-30

范围严格对齐 docs/stage3-data-api-design.md 第 5.4 节：
只新增 progress 表，不修改 todos 与 anonymous_sessions，不写入数据。
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision = "0002_progress"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "progress",
        sa.Column("id", mysql.CHAR(36), nullable=False),
        sa.Column("session_id", mysql.CHAR(36), nullable=False),
        sa.Column("todo_id", mysql.CHAR(36), nullable=False),
        sa.Column("client_request_id", mysql.CHAR(36), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("summary", sa.String(length=500), nullable=False),
        sa.Column("obstacle", sa.String(length=500), nullable=True),
        sa.Column("next_step", sa.String(length=200), nullable=True),
        sa.Column("occurred_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["anonymous_sessions.id"],
            name="fk_progress_session_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["todo_id", "session_id"],
            ["todos.id", "todos.session_id"],
            name="fk_progress_todo_session",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "session_id",
            "client_request_id",
            name="uq_progress_session_client_request",
        ),
        sa.UniqueConstraint("id", "session_id", name="uq_progress_id_session"),
        sa.CheckConstraint(
            "REGEXP_LIKE(summary, '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_progress_summary_nonblank",
        ),
        sa.CheckConstraint(
            "obstacle IS NULL OR REGEXP_LIKE(obstacle,"
            " '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_progress_obstacle_nonblank",
        ),
        sa.CheckConstraint(
            "next_step IS NULL OR REGEXP_LIKE(next_step,"
            " '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_progress_next_step_nonblank",
        ),
        sa.CheckConstraint(
            "REGEXP_LIKE(request_hash, '^[0-9a-f]{64}$')",
            name="chk_progress_request_hash",
        ),
    )
    op.create_index(
        "idx_progress_todo_occurred",
        "progress",
        ["todo_id", "session_id", "occurred_at"],
    )
    op.create_index(
        "idx_progress_session_created_at",
        "progress",
        ["session_id", "created_at"],
    )
    op.create_index("idx_progress_expires_at", "progress", ["expires_at"])


def downgrade() -> None:
    op.drop_table("progress")
