"""Todo 模型（首迁表 todos）。约束以迁移脚本为准，此处声明保持一致。"""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

def _non_blank(col: str) -> str:
    return f"{col} IS NULL OR REGEXP_LIKE({col}, '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')"


class Todo(Base):
    __tablename__ = "todos"

    id: Mapped[str] = mapped_column(mysql.CHAR(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        mysql.CHAR(36),
        ForeignKey(
            "anonymous_sessions.id",
            name="fk_todos_session_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    user_id: Mapped[str | None] = mapped_column(
        mysql.CHAR(36),
        ForeignKey("users.id", name="fk_todos_user_id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
    )
    client_request_id: Mapped[str] = mapped_column(mysql.CHAR(36), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(80), nullable=False)
    goal: Mapped[str] = mapped_column(String(500), nullable=False)
    next_action: Mapped[str] = mapped_column(String(200), nullable=False)
    due_date: Mapped[date | None] = mapped_column(mysql.DATE, nullable=True, default=None)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'todo'"))
    version: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False, server_default=text("0")
    )
    stage_label: Mapped[str | None] = mapped_column(String(80), nullable=True, default=None)
    stage_completed: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=True, default=None
    )
    stage_total: Mapped[int | None] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=True, default=None
    )
    completion_note: Mapped[str | None] = mapped_column(String(1000), nullable=True, default=None)
    pause_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True, default=None)
    drop_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=True, default=None
    )
    expires_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)

    __table_args__ = (
        # user_id 为 NULL 的匿名旧数据不参与该唯一约束（MySQL 允许多个 NULL）
        UniqueConstraint(
            "user_id", "client_request_id", name="uq_todos_user_client_request"
        ),
        UniqueConstraint("id", "session_id", name="uq_todos_id_session"),
        Index("idx_todos_user_created_at", "user_id", "created_at"),
        Index("idx_todos_user_status", "user_id", "status"),
        Index("idx_todos_session_created_at", "session_id", "created_at"),
        Index("idx_todos_session_status", "session_id", "status"),
        Index("idx_todos_expires_at", "expires_at"),
        CheckConstraint(
            "source_type IN ('quick','impulse','deep','manual')",
            name="chk_todos_source_type",
        ),
        CheckConstraint(
            "status IN ('todo','doing','done','paused','dropped')",
            name="chk_todos_status",
        ),
        CheckConstraint(
            "(stage_label IS NULL AND stage_completed IS NULL AND stage_total IS NULL)"
            " OR (stage_label IS NOT NULL AND stage_completed IS NOT NULL"
            " AND stage_total IS NOT NULL AND stage_total >= 1"
            " AND stage_completed <= stage_total)",
            name="chk_todos_stage_goal",
        ),
        CheckConstraint(
            "(status = 'done' AND pause_reason IS NULL AND drop_reason IS NULL)"
            " OR (status = 'paused' AND pause_reason IS NOT NULL"
            " AND completion_note IS NULL AND drop_reason IS NULL)"
            " OR (status = 'dropped' AND drop_reason IS NOT NULL"
            " AND completion_note IS NULL AND pause_reason IS NULL)"
            " OR (status IN ('todo','doing') AND completion_note IS NULL"
            " AND pause_reason IS NULL AND drop_reason IS NULL)",
            name="chk_todos_status_note",
        ),
        CheckConstraint(_non_blank("completion_note"), name="chk_todos_completion_note_nonblank"),
        CheckConstraint(_non_blank("pause_reason"), name="chk_todos_pause_reason_nonblank"),
        CheckConstraint(_non_blank("drop_reason"), name="chk_todos_drop_reason_nonblank"),
        CheckConstraint(
            "REGEXP_LIKE(request_hash, '^[0-9a-f]{64}$')",
            name="chk_todos_request_hash",
        ),
    )
