"""首次迁移：anonymous_sessions 与 todos

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-30

范围严格对齐 docs/stage3-data-api-design.md 第 8.1 节：
只建两张表，不建独立幂等表，不写入演示数据。
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "anonymous_sessions",
        sa.Column("id", mysql.CHAR(36), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("last_seen_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("deletion_requested_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_anonymous_sessions_token_hash",
        "anonymous_sessions",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "idx_anonymous_sessions_expires_at", "anonymous_sessions", ["expires_at"]
    )
    op.create_index(
        "idx_anonymous_sessions_deletion_requested_at",
        "anonymous_sessions",
        ["deletion_requested_at"],
    )

    op.create_table(
        "todos",
        sa.Column("id", mysql.CHAR(36), nullable=False),
        sa.Column("session_id", mysql.CHAR(36), nullable=False),
        sa.Column("client_request_id", mysql.CHAR(36), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("goal", sa.String(length=500), nullable=False),
        sa.Column("next_action", sa.String(length=200), nullable=False),
        sa.Column("due_date", mysql.DATE(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'todo'"),
        ),
        sa.Column(
            "version",
            mysql.INTEGER(unsigned=True),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("stage_label", sa.String(length=80), nullable=True),
        sa.Column("stage_completed", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("stage_total", mysql.INTEGER(unsigned=True), nullable=True),
        sa.Column("completion_note", sa.String(length=1000), nullable=True),
        sa.Column("pause_reason", sa.String(length=1000), nullable=True),
        sa.Column("drop_reason", sa.String(length=1000), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("completed_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["anonymous_sessions.id"],
            name="fk_todos_session_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "session_id",
            "client_request_id",
            name="uq_todos_session_client_request",
        ),
        sa.UniqueConstraint("id", "session_id", name="uq_todos_id_session"),
        sa.CheckConstraint(
            "source_type IN ('quick','impulse','deep','manual')",
            name="chk_todos_source_type",
        ),
        sa.CheckConstraint(
            "status IN ('todo','doing','done','paused','dropped')",
            name="chk_todos_status",
        ),
        sa.CheckConstraint(
            "(stage_label IS NULL AND stage_completed IS NULL AND stage_total IS NULL)"
            " OR (stage_label IS NOT NULL AND stage_completed IS NOT NULL"
            " AND stage_total IS NOT NULL AND stage_total >= 1"
            " AND stage_completed <= stage_total)",
            name="chk_todos_stage_goal",
        ),
        sa.CheckConstraint(
            "(status = 'done' AND pause_reason IS NULL AND drop_reason IS NULL)"
            " OR (status = 'paused' AND pause_reason IS NOT NULL"
            " AND completion_note IS NULL AND drop_reason IS NULL)"
            " OR (status = 'dropped' AND drop_reason IS NOT NULL"
            " AND completion_note IS NULL AND pause_reason IS NULL)"
            " OR (status IN ('todo','doing') AND completion_note IS NULL"
            " AND pause_reason IS NULL AND drop_reason IS NULL)",
            name="chk_todos_status_note",
        ),
        sa.CheckConstraint(
            "completion_note IS NULL OR REGEXP_LIKE(completion_note,"
            " '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_todos_completion_note_nonblank",
        ),
        sa.CheckConstraint(
            "pause_reason IS NULL OR REGEXP_LIKE(pause_reason,"
            " '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_todos_pause_reason_nonblank",
        ),
        sa.CheckConstraint(
            "drop_reason IS NULL OR REGEXP_LIKE(drop_reason,"
            " '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_todos_drop_reason_nonblank",
        ),
        sa.CheckConstraint(
            "REGEXP_LIKE(request_hash, '^[0-9a-f]{64}$')",
            name="chk_todos_request_hash",
        ),
    )
    op.create_index(
        "idx_todos_session_created_at", "todos", ["session_id", "created_at"]
    )
    op.create_index("idx_todos_session_status", "todos", ["session_id", "status"])
    op.create_index("idx_todos_expires_at", "todos", ["expires_at"])


def downgrade() -> None:
    op.drop_table("todos")
    op.drop_table("anonymous_sessions")
