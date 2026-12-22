"""匿名会话模型（首迁表 anonymous_sessions）。"""

from datetime import datetime

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AnonymousSession(Base):
    __tablename__ = "anonymous_sessions"

    id: Mapped[str] = mapped_column(mysql.CHAR(36), primary_key=True)
    # 登录后绑定用户；退出登录时解绑为空，会话与历史数据均保留
    user_id: Mapped[str | None] = mapped_column(
        mysql.CHAR(36),
        ForeignKey(
            "users.id",
            name="fk_anonymous_sessions_user_id",
            ondelete="RESTRICT",
        ),
        nullable=True,
        default=None,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(mysql.DATETIME(fsp=6), nullable=False)
    deletion_requested_at: Mapped[datetime | None] = mapped_column(
        mysql.DATETIME(fsp=6), nullable=True, default=None
    )

    __table_args__ = (
        Index("idx_anonymous_sessions_user_id", "user_id"),
        Index("uq_anonymous_sessions_token_hash", "token_hash", unique=True),
        Index("idx_anonymous_sessions_expires_at", "expires_at"),
        Index("idx_anonymous_sessions_deletion_requested_at", "deletion_requested_at"),
    )
