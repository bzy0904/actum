"""Decision 请求模型。"""

from pydantic import BaseModel, ConfigDict


class DecisionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tendency: str
    reasons: list[str]
    uncertainties: list[str]
    next_steps: list[str]
    staged_plan: str | None = None


class DecisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str
    question: str
    result: DecisionResult
