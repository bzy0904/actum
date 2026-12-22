"""GrowthCard 模型（growth_cards 表）。

本轮只支持「行动来源」：每条成长卡片必须且只能关联一条已完成的 Todo。
- 一条行动最多生成一张卡片（uq_growth_cards_source_todo）；
- 复合外键保证卡片与来源行动属于同一匿名会话；
- 约束以迁移脚本为准，此处声明保持一致。
"""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _non_blank(col: str) -> str:
    return f"{col} IS NULL OR REGEXP_LIKE({col}, '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')"


class GrowthCard(Base):
    __tablename__ = "growth_cards"

    id: Mapped[str] = mapped_column(mysql.CHAR(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        mysql.CHAR(36),
        ForeignKey(
            "anonymous_sessions.id",
            name="fk_growth_cards_session_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    user_id: Mapped[str | None] = mapped_column(
        mysql.CHAR(36),
        ForeignKey("users.id", name="fk_growth_cards_user_id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
    )
    source_todo_id: Mapped[str] = mapped_column(mysql.CHAR(36), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    source_project: Mapped[str] = mapped_column(String(120), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)
    achievement: Mapped[str] = mapped_column(String(1000), nullable=False)
    reflection: Mapped[str] = mapped_column(String(1000), nullable=False)
    proof_link: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["source_todo_id", "session_id"],
            ["todos.id", "todos.session_id"],
            name="fk_growth_cards_source_todo_session",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("source_todo_id", name="uq_growth_cards_source_todo"),
        UniqueConstraint("id", "session_id", name="uq_growth_cards_id_session"),
        Index(
            "idx_growth_cards_session_completed",
            "session_id",
            "completed_at",
        ),
        Index("idx_growth_cards_user_completed", "user_id", "completed_at"),
        Index("idx_growth_cards_expires_at", "expires_at"),
        CheckConstraint(_non_blank("name"), name="chk_growth_cards_name_nonblank"),
        CheckConstraint(
            _non_blank("source_project"),
            name="chk_growth_cards_source_project_nonblank",
        ),
        CheckConstraint(
            _non_blank("achievement"), name="chk_growth_cards_achievement_nonblank"
        ),
        CheckConstraint(
            _non_blank("reflection"), name="chk_growth_cards_reflection_nonblank"
        ),
        CheckConstraint(
            _non_blank("proof_link"), name="chk_growth_cards_proof_link_nonblank"
        ),
    )
