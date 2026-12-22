"""Progress 请求模型。"""

from pydantic import BaseModel, ConfigDict


class ProgressCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str
    obstacle: str | None = None
    next_step: str | None = None
