"""GrowthCard 请求模型：只接收用户填写的沉淀内容与来源行动。"""

from pydantic import BaseModel, ConfigDict, model_validator


class GrowthCardCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_todo_id: str
    name: str
    achievement: str
    reflection: str


class GrowthCardUpdate(BaseModel):
    """编辑能力卡片：仅允许修改用户可编辑的四个字段。

    - `name` / `achievement` / `reflection` 提交时不能为 null；
    - `proof_link` 允许显式提交 null 或空串，表示清除证明链接；
    - 来源行动、来源项目、完成时间不可修改（不在本模型内）。
    """

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    achievement: str | None = None
    reflection: str | None = None
    proof_link: str | None = None

    @model_validator(mode="after")
    def _require_at_least_one(self) -> "GrowthCardUpdate":
        if not self.model_fields_set:
            raise ValueError("至少需要提交一个可修改字段")
        return self
