"""时间工具：数据库统一保存 UTC，API 输出 ISO 8601 UTC。"""

from datetime import datetime, timezone


def utcnow() -> datetime:
    """当前 UTC 时间（精确到秒，避免示例时间出现多余微秒）。"""
    return datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)


def to_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat(timespec="seconds") + "Z"
