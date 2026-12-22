"""Decision 模型（深度抉择决策记录）。约束以迁移脚本为准，此处声明保持一致。"""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Decision(Base):
    __tablename__ = "decisions"

    id: Mapped[str] = mapped_column(mysql.CHAR(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        mysql.CHAR(36),
        ForeignKey(
            "anonymous_sessions.id",
            name="fk_decisions_session_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    user_id: Mapped[str | None] = mapped_column(
        mysql.CHAR(36),
        ForeignKey("users.id", name="fk_decisions_user_id", ondelete="RESTRICT"),
        nullable=True,
        default=None,
    )
    client_request_id: Mapped[str] = mapped_column(mysql.CHAR(36), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    question: Mapped[str] = mapped_column(String(300), nullable=False)
    result_json: Mapped[dict[str, Any]] = mapped_column(mysql.JSON, nullable=False)
    result_source: Mapped[str] = mapped_column(String(8), nullable=False)
    created_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "client_request_id",
            name="uq_decisions_user_client_request",
        ),
        Index("idx_decisions_session_created", "session_id", "created_at"),
        Index("idx_decisions_user_created", "user_id", "created_at"),
        Index("idx_decisions_expires_at", "expires_at"),
        CheckConstraint(
            "REGEXP_LIKE(request_hash, '^[0-9a-f]{64}$')",
            name="chk_decisions_request_hash",
        ),
        CheckConstraint(
            "mode IN ('quick', 'impulse', 'deep')",
            name="chk_decisions_mode",
        ),
        CheckConstraint(
            "result_source IN ('mock', 'ai')",
            name="chk_decisions_result_source",
        ),
        CheckConstraint(
            "REGEXP_LIKE(question, '[^ \\\\t\\\\n\\\\r\\\\f\\\\v]')",
            name="chk_decisions_question_nonblank",
        ),
    )
