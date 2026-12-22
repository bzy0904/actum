"""Progress 模型（进展记录，追加型子资源）。约束以迁移脚本为准，此处声明保持一致。"""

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


def _optional_non_blank(col: str) -> str:
    return f"{col} IS NULL OR REGEXP_LIKE({col}, '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')"


class Progress(Base):
    __tablename__ = "progress"

    id: Mapped[str] = mapped_column(mysql.CHAR(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        mysql.CHAR(36),
        ForeignKey(
            "anonymous_sessions.id",
            name="fk_progress_session_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    todo_id: Mapped[str] = mapped_column(mysql.CHAR(36), nullable=False)
    client_request_id: Mapped[str] = mapped_column(mysql.CHAR(36), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    obstacle: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    next_step: Mapped[str | None] = mapped_column(String(200), nullable=True, default=None)
    occurred_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)
    created_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["todo_id", "session_id"],
            ["todos.id", "todos.session_id"],
            name="fk_progress_todo_session",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "todo_id", "client_request_id", name="uq_progress_todo_client_request"
        ),
        UniqueConstraint("id", "session_id", name="uq_progress_id_session"),
        Index(
            "idx_progress_todo_occurred",
            "todo_id",
            "session_id",
            "occurred_at",
        ),
        Index("idx_progress_session_created_at", "session_id", "created_at"),
        Index("idx_progress_expires_at", "expires_at"),
        CheckConstraint(
            "REGEXP_LIKE(summary, '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_progress_summary_nonblank",
        ),
        CheckConstraint(
            _optional_non_blank("obstacle"), name="chk_progress_obstacle_nonblank"
        ),
        CheckConstraint(
            _optional_non_blank("next_step"), name="chk_progress_next_step_nonblank"
        ),
        CheckConstraint(
            "REGEXP_LIKE(request_hash, '^[0-9a-f]{64}$')",
            name="chk_progress_request_hash",
        ),
    )
