"""第四次迁移：growth_cards

Revision ID: 0004_growth_cards
Revises: 0003_decisions
Create Date: 2026-12-03

范围严格对齐 docs/stage3-data-api-design.md 3.2 / 3.3，但本轮只支持行动来源：
- 新增 growth_cards 表；
- 每条卡片必须且只能关联一条已完成的 Todo（source_todo_id 非空 + 唯一）；
- 不新增 source_progress_id，不修改 todos、progress、decisions 与 anonymous_sessions；
- 不写入任何数据。
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision = "0004_growth_cards"
down_revision = "0003_decisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "growth_cards",
        sa.Column("id", mysql.CHAR(36), nullable=False),
        sa.Column("session_id", mysql.CHAR(36), nullable=False),
        sa.Column("source_todo_id", mysql.CHAR(36), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("source_project", sa.String(length=120), nullable=False),
        sa.Column("completed_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("achievement", sa.String(length=1000), nullable=False),
        sa.Column("reflection", sa.String(length=1000), nullable=False),
        sa.Column("proof_link", sa.String(length=500), nullable=True),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["anonymous_sessions.id"],
            name="fk_growth_cards_session_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_todo_id", "session_id"],
            ["todos.id", "todos.session_id"],
            name="fk_growth_cards_source_todo_session",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("source_todo_id", name="uq_growth_cards_source_todo"),
        sa.UniqueConstraint("id", "session_id", name="uq_growth_cards_id_session"),
        sa.CheckConstraint(
            "REGEXP_LIKE(name, '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_growth_cards_name_nonblank",
        ),
        sa.CheckConstraint(
            "REGEXP_LIKE(source_project, '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_growth_cards_source_project_nonblank",
        ),
        sa.CheckConstraint(
            "REGEXP_LIKE(achievement, '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_growth_cards_achievement_nonblank",
        ),
        sa.CheckConstraint(
            "REGEXP_LIKE(reflection, '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_growth_cards_reflection_nonblank",
        ),
        sa.CheckConstraint(
            "proof_link IS NULL OR REGEXP_LIKE(proof_link, '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_growth_cards_proof_link_nonblank",
        ),
    )
    op.create_index(
        "idx_growth_cards_session_completed",
        "growth_cards",
        ["session_id", "completed_at"],
    )
    op.create_index("idx_growth_cards_expires_at", "growth_cards", ["expires_at"])


def downgrade() -> None:
    op.drop_table("growth_cards")
