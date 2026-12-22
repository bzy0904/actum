"""第三次迁移：decisions

Revision ID: 0003_decisions
Revises: 0002_progress
Create Date: 2026-11-30

范围严格对齐 docs/stage3-data-api-design.md 第 5.5 节：
只新增 decisions 表，不修改 todos、progress 与 anonymous_sessions，不写入数据。
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision = "0003_decisions"
down_revision = "0002_progress"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "decisions",
        sa.Column("id", mysql.CHAR(36), nullable=False),
        sa.Column("session_id", mysql.CHAR(36), nullable=False),
        sa.Column("client_request_id", mysql.CHAR(36), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("question", sa.String(length=300), nullable=False),
        sa.Column("result_json", mysql.JSON(), nullable=False),
        sa.Column("result_source", sa.String(length=8), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["anonymous_sessions.id"],
            name="fk_decisions_session_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "session_id",
            "client_request_id",
            name="uq_decisions_session_client_request",
        ),
        sa.CheckConstraint(
            "REGEXP_LIKE(request_hash, '^[0-9a-f]{64}$')",
            name="chk_decisions_request_hash",
        ),
        sa.CheckConstraint(
            "mode IN ('quick', 'impulse', 'deep')",
            name="chk_decisions_mode",
        ),
        sa.CheckConstraint(
            "result_source IN ('mock', 'ai')",
            name="chk_decisions_result_source",
        ),
        sa.CheckConstraint(
            "REGEXP_LIKE(question, '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_decisions_question_nonblank",
        ),
    )
    op.create_index(
        "idx_decisions_session_created",
        "decisions",
        ["session_id", "created_at"],
    )
    op.create_index("idx_decisions_expires_at", "decisions", ["expires_at"])


def downgrade() -> None:
    op.drop_table("decisions")
