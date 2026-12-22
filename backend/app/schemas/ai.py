"""AI 接口请求模型：覆盖深度思考与快速决定模式。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AIMessage(BaseModel):
    """对话历史中的一条消息。"""

    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8000)


class DeepAIRequest(BaseModel):
    """POST /api/v1/ai/deep/reply 的请求体。"""

    model_config = ConfigDict(extra="forbid")

    intent: Literal["opening", "reply", "summary"]
    question: str = Field(min_length=1, max_length=500)
    messages: list[AIMessage] = Field(default_factory=list, max_length=40)
    # opening 与 reply 支持流式；summary 仍走普通 JSON 响应（结构化解析需要完整内容）
    stream: bool = False


class QuickAIRequest(BaseModel):
    """POST /api/v1/decisions/quick 的请求体。"""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=300)
    supplement: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def normalize_supplement(self) -> "QuickAIRequest":
        if self.supplement is not None:
            cleaned = self.supplement.strip()
            self.supplement = cleaned or None
        return self


class ImpulseAIRequest(BaseModel):
    """POST /api/v1/decisions/impulse-review 的请求体。"""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=500)
    supplement: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def normalize_supplement(self) -> "ImpulseAIRequest":
        if self.supplement is not None:
            cleaned = self.supplement.strip()
            self.supplement = cleaned or None
        return self


ImpulseCostKey = Literal["time", "economic", "opportunity", "reversibility", "failure"]


class ImpulseCostOutput(BaseModel):
    """成本维度；known 与 unknown 的 detail / to_verify 必须互斥。"""

    model_config = ConfigDict(extra="forbid")

    key: ImpulseCostKey
    label: str = Field(min_length=1)
    status: Literal["known", "unknown"]
    # 必填但允许显式 null，不设置默认值；不适用时由模型显式给出 null
    detail: str | None
    to_verify: str | None

    @model_validator(mode="after")
    def validate_detail_fields(self) -> "ImpulseCostOutput":
        self.label = self.label.strip()
        if not self.label:
            raise ValueError("成本 label 不能为空")

        if self.status == "known":
            detail = (self.detail or "").strip()
            if not detail:
                raise ValueError("known 成本必须提供 detail")
            if self.to_verify is not None:
                raise ValueError("known 成本的 to_verify 必须为 null")
            self.detail = detail
        else:
            to_verify = (self.to_verify or "").strip()
            if not to_verify:
                raise ValueError("unknown 成本必须提供 to_verify")
            if self.detail is not None:
                raise ValueError("unknown 成本的 detail 必须为 null")
            self.to_verify = to_verify
        return self


class ImpulseMotiveOutput(BaseModel):
    """模型输出的动机推测；id 由后端注入，不接受模型自带 id。"""

    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1)
    basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def strip_fields(self) -> "ImpulseMotiveOutput":
        self.statement = self.statement.strip()
        self.basis = self.basis.strip()
        if not self.statement or not self.basis:
            raise ValueError("动机 statement 与 basis 不能为空")
        return self


class ImpulseAlternativeOutput(BaseModel):
    """模型输出的替代方案；id 由后端注入，不接受模型自带 id。"""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    validation_signal: str = Field(min_length=1)

    @model_validator(mode="after")
    def strip_fields(self) -> "ImpulseAlternativeOutput":
        self.title = self.title.strip()
        self.description = self.description.strip()
        self.validation_signal = self.validation_signal.strip()
        if not self.title or not self.description or not self.validation_signal:
            raise ValueError("替代方案的 title、description、validation_signal 不能为空")
        return self


class ImpulseCoolingOutput(BaseModel):
    """冷静期建议；澄清态必须严格为零值结构。"""

    model_config = ConfigDict(extra="forbid")

    suggested_days: int = Field(ge=0)
    rationale: str
    during_period: list[str]
    revisit_conditions: list[str]


class ImpulseModelOutput(BaseModel):
    """冲动拦截模型原始输出；不含 mode、motives_note、result_source 与各项 id。"""

    model_config = ConfigDict(extra="forbid")

    acknowledgement: str
    motive_summary: str
    motives: list[ImpulseMotiveOutput]
    costs: list[ImpulseCostOutput] = Field(max_length=5)
    unknowns: list[str] = Field(max_length=6)
    alternatives: list[ImpulseAlternativeOutput]
    cooling_period: ImpulseCoolingOutput
    needs_clarification: bool
    # 必填但允许显式 null，不设置默认值
    clarifying_question: str | None
    risk_notice: str | None

    @model_validator(mode="after")
    def validate_state(self) -> "ImpulseModelOutput":
        self.acknowledgement = self.acknowledgement.strip()
        self.motive_summary = self.motive_summary.strip()
        self.unknowns = [item.strip() for item in self.unknowns]

        if self.needs_clarification:
            question = (self.clarifying_question or "").strip()
            if not question:
                raise ValueError("需要澄清时必须提供 clarifying_question")
            self.clarifying_question = question

            cooling = self.cooling_period
            if (
                cooling.suggested_days != 0
                or cooling.rationale != ""
                or cooling.during_period
                or cooling.revisit_conditions
            ):
                raise ValueError("澄清态的 cooling_period 必须严格为零值结构")
        else:
            if not self.acknowledgement or not self.motive_summary:
                raise ValueError("正常分析时 acknowledgement 与 motive_summary 不能为空")
            if not self.motives or not self.costs or not self.alternatives:
                raise ValueError("正常分析时 motives、costs、alternatives 至少各有一项")
            if self.cooling_period.suggested_days < 1:
                raise ValueError("正常分析时 cooling_period.suggested_days 必须至少为 1")
            keys = [cost.key for cost in self.costs]
            if len(keys) != len(set(keys)):
                raise ValueError("costs 的 key 不能重复")
            if self.clarifying_question is not None:
                raise ValueError("正常分析时 clarifying_question 必须为 null")

        risk = self.risk_notice.strip() if self.risk_notice is not None else None
        self.risk_notice = risk or None
        return self


class ImpulseMotive(ImpulseMotiveOutput):
    """最终响应中的动机，id 由后端按顺序注入。"""

    id: str = Field(min_length=1)


class ImpulseAlternative(ImpulseAlternativeOutput):
    """最终响应中的替代方案，id 由后端按顺序注入。"""

    id: str = Field(min_length=1)


class ImpulseAIResult(ImpulseModelOutput):
    """冲动拦截最终响应；mode、motives_note、result_source 与 id 均由后端注入。"""

    mode: Literal["impulse"]
    motives: list[ImpulseMotive]
    motives_note: str = Field(min_length=1)
    alternatives: list[ImpulseAlternative]
    result_source: Literal["ai"]


class QuickAIResult(BaseModel):
    """快速决定模型输出；由服务端解析校验，不自行补全缺失内容。"""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["quick"]
    main_direction: str = Field(default="", max_length=200)
    reason: str = Field(default="", max_length=400)
    next_step: str = Field(default="", max_length=300)
    risk_notice: str = Field(default="", max_length=300)
    needs_clarification: bool
    clarifying_question: str = Field(default="", max_length=200)
    result_source: Literal["ai"]

    @model_validator(mode="after")
    def validate_answer_fields(self) -> "QuickAIResult":
        main_direction = self.main_direction.strip()
        reason = self.reason.strip()
        next_step = self.next_step.strip()
        risk_notice = self.risk_notice.strip()
        clarifying_question = self.clarifying_question.strip()

        if self.needs_clarification:
            if not clarifying_question:
                raise ValueError("需要澄清时必须提供 clarifying_question")
        elif not main_direction or not reason or not next_step:
            raise ValueError("不需要澄清时 main_direction、reason、next_step 不能为空")

        self.main_direction = main_direction
        self.reason = reason
        self.next_step = next_step
        self.risk_notice = risk_notice
        self.clarifying_question = clarifying_question
        return self
