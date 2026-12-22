"""请求模型：仅做类型与结构校验，trim 与业务规则在服务层执行。"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TodoStatus = Literal["todo", "doing", "done", "paused", "dropped"]


class StageGoal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    completed: int = Field(ge=0)
    total: int = Field(ge=1)

    @model_validator(mode="after")
    def _check_range(self) -> "StageGoal":
        if self.completed > self.total:
            raise ValueError("completed 不能大于 total")
        return self


class TodoCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    goal: str
    next_action: str
    due_date: date | None = None
    source_type: str


class TodoPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    goal: str | None = None
    next_action: str | None = None
    due_date: date | None = None
    status: TodoStatus | None = None
    stage_goal: StageGoal | None = None
    status_note: str | None = None
