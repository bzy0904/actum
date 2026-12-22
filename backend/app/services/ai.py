"""第三方 AI 服务：OpenAI 兼容 Chat Completions 的薄封装。

安全约定：
- API Key 只从环境变量读取，不写入日志、不返回给调用方；
- 日志只记录意图、模型、耗时与上游状态码，不记录对话内容；
- 不在此处做 Mock 兜底，失败时抛出明确业务错误。
"""

import asyncio
import json
import logging
import re
import time
from typing import Any, AsyncIterator

from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI
from pydantic import ValidationError

from app.core.config import (
    AI_API_KEY,
    AI_BASE_URL,
    AI_ENABLED,
    AI_MAX_TOKENS,
    AI_MODEL,
    AI_SUMMARY_MAX_TOKENS,
    AI_TIMEOUT_SECONDS,
    DEEPSEEK_API_KEY,
    DEEPSEEK_BASE_URL,
    DEEPSEEK_STREAM_MODEL,
)
from app.core.errors import (
    AI_DISABLED,
    AI_INVALID_RESPONSE,
    AI_TIMEOUT,
    AI_UPSTREAM_ERROR,
    ApiError,
)
from app.schemas.ai import (
    AIMessage,
    DeepAIRequest,
    ImpulseAIRequest,
    ImpulseAIResult,
    ImpulseModelOutput,
    QuickAIRequest,
    QuickAIResult,
)
from app.services.impulse_json_stream import ImpulseJsonStreamParser, ImpulseStreamError

logger = logging.getLogger("shinian.ai")

_client: AsyncOpenAI | None = None
_deepseek_client: AsyncOpenAI | None = None

_SYSTEM_OPENING = (
    "你是「拾念」的深度思考陪练，陪用户想清楚重要的人生选择。"
    "请先用一句话复述你对用户问题的理解，再只提出一个最有价值的问题。"
    "不要给结论、不要列清单、不要一次问多个问题；语气温和、不评判；总字数不超过 120 字。"
)

_SYSTEM_REPLY = (
    "你是「拾念」的深度思考陪练，正在陪用户梳理一个重要选择。"
    "先简短回应对方刚才说的内容，再只提出一个最有价值的问题，帮助对方看清目标、顾虑或可选方案。"
    "不要给结论、不要列清单、不要一次问多个问题；语气温和、不评判；总字数不超过 140 字。"
)

_SYSTEM_SUMMARY = (
    "你是「拾念」的深度思考陪练。请根据对话给出阶段性总结，只输出一个 JSON 对象，不要 Markdown 代码块。"
    'JSON 结构：{"tendency": "一句话倾向", "reasons": ["2-4 条理由"], '
    '"uncertainties": ["2-4 条不确定"], "next_steps": ["1-3 条下一步"], '
    '"staged_plan": "可选的阶段性方案，没有则为 null"}。全部使用中文。'
)

_SYSTEM_QUICK = (
    "你是「拾念」的快速决定助手，帮用户在低风险、轻量问题上快速获得一个明确方向。"
    "先理解用户问题；如果缺少关键背景，不要硬给答案，只提出一个最重要的澄清问题。"
    "如果信息足够，给出一个明确但不过度武断的主要倾向、一句简短理由，以及一条具体可执行的下一步建议。"
    "遇到医疗、法律、重大财务、人身安全等高风险问题时保持谨慎，说明这不能替代专业判断，只给温和、不越界的方向。"
    "只输出一个 JSON 对象，不要 Markdown 代码块，不要输出 JSON 之外的解释，不要虚构事实。"
    'JSON 结构：{"mode":"quick","main_direction":"主要倾向","reason":"简短理由",'
    '"next_step":"一条可执行建议","risk_notice":"风险提示，没有则为空字符串",'
    '"needs_clarification":false,"clarifying_question":"需要澄清时的问题，不需要则为空字符串",'
    '"result_source":"ai"}。全部使用中文。'
)

_SYSTEM_IMPULSE = (
    "你是「拾念」的冲动拦截助手，帮用户在想立刻行动之前，先看清可能的动机、需要付出的代价和更低成本的替代做法。"
    "你不是心理测评，不下结论、不贴标签、不评判；动机只能写成“可能”“也许”这类推测，并说明推测依据；"
    "不能编造用户没有提供的事实、金额或时间。"
    "首次请求中，如果用户描述过短、缺少关键信息，不要硬给分析，只提出一个最重要的澄清问题。"
    "只输出一个 JSON 对象，不要 Markdown 代码块，不要输出 JSON 之外的解释。"
    'JSON 结构：{"acknowledgement":"先接住用户想做的事，不否定",'
    '"motive_summary":"整体动机概述",'
    '"motives":[{"statement":"可能的动机","basis":"推测依据"}],'
    '"costs":[{"key":"time|economic|opportunity|reversibility|failure",'
    '"label":"中文成本名称","status":"known|unknown",'
    '"detail":"已明确时的说明或 null","to_verify":"待核对内容或 null"}],'
    '"unknowns":["影响判断但用户未说明的信息"],'
    '"alternatives":[{"title":"替代方案标题","description":"具体怎么做",'
    '"validation_signal":"验证什么信号"}],'
    '"cooling_period":{"suggested_days":3,"rationale":"时长依据",'
    '"during_period":["期间可以做的事"],"revisit_conditions":["重新评估的条件"]},'
    '"needs_clarification":false,"clarifying_question":null,"risk_notice":null}。'
    "规则：不要输出 mode、motives_note、result_source，motives 与 alternatives 不要输出 id。"
    "正常分析时：acknowledgement、motive_summary 不能为空；motives、costs、alternatives 至少各 1 项；"
    "costs 最多 5 项且 key 不能重复；unknowns 为 0 到 6 项；cooling_period.suggested_days 至少为 1；"
    "clarifying_question 必须为 null。"
    "每个 cost 的 key、label、status、detail、to_verify 都必须出现；status 为 known 时 detail 为非空说明、"
    "to_verify 为 null；status 为 unknown 时 to_verify 为非空核对项、detail 为 null。"
    "只输出与当前场景相关的成本维度，不强行凑满五项。"
    "信息不足时：needs_clarification 为 true，clarifying_question 为一句最关键的问题；"
    "其余分析内容可以为空；cooling_period 必须严格为 "
    '{"suggested_days":0,"rationale":"","during_period":[],"revisit_conditions":[]}。'
    "表达要精简：acknowledgement 控制在 1—2 句话；motive_summary 用 1 句话概括核心动机；"
    "motives 最多 3 条，每条只写简洁判断和对应依据，避免重复；"
    "costs 最多 5 项，但优先只写最值得关注的 3 项，并按重要性从高到低排列，detail 和 to_verify 各用一句说清；"
    "unknowns 只列真正影响决策、目前无法确定且没有在 costs 中重复的信息；"
    "alternatives 最多 2 条，必须是具体可执行的下一步；"
    "cooling_period 要给出明确天数、期间可做的事和重新评估条件，rationale、during_period、revisit_conditions 保持简短，不展开说教。"
    "使用日常中文，避免报告腔；每个字段只表达一个核心意思，能用一句话说清就不写成一段；"
    "不重复用户已经说过的内容，不把推测写成事实，也不为了精简删除重要风险或编造信息。"
    "遇到医疗、法律、重大财务、人身安全等高风险内容，用 risk_notice 给出一句简短提醒；没有必要时保持 null，不替代专业判断。"
    "全部使用中文。"
)

_SYSTEM_IMPULSE_FOLLOW_UP = (
    "本次请求包含用户补充信息，这是第二轮，且只允许一轮澄清。"
    "必须直接生成正式分析，禁止再次澄清：needs_clarification 必须为 false，clarifying_question 必须为 null。"
    "不得再向用户提问，也不得要求用户继续补充信息。"
    "仍然缺失的信息写入 unknowns；相关成本写入 costs，无法确认的内容使用 status=unknown 并在 to_verify 中说明。"
    "不得把用户补充中的数字擅自认定为预算、价格或其他确定信息；必须结合原始问题判断，无法确认的内容列入 unknowns。"
    "正式分析必须满足：acknowledgement、motive_summary 非空；motives、costs、alternatives 至少各 1 项；"
    "cooling_period.suggested_days 至少为 1。"
)

_SYSTEM_IMPULSE_STREAM = (
    _SYSTEM_IMPULSE
    + "流式输出额外要求：JSON 对象首先依次完整输出 needs_clarification、"
    "clarifying_question、risk_notice 三个控制字段，再输出其他字段；"
    "三个控制字段之后仍必须保持原有 JSON 结构和全部字段，不得省略。"
)

# 快速决定需要一次输出多个字段，300 tokens 容易被截断，仅在 quick 内部使用
_QUICK_MAX_TOKENS = 800

# 冲动拦截回答更长，仅在 impulse 服务内部使用，不修改全局配置
_IMPULSE_MAX_TOKENS = 4096
# 冲动拦截模型返回通常超过 30 秒，仅本次请求使用独立超时，不影响其他模式
_IMPULSE_TIMEOUT_SECONDS = 90.0
_IMPULSE_STREAM_MAX_TOKENS = 4096
_IMPULSE_STREAM_TOTAL_TIMEOUT_SECONDS = 120.0
_IMPULSE_STREAM_HEARTBEAT_SECONDS = 15.0
# 总结输出为结构化 JSON，结构开销比自然语言大；长对话时易被 900 token 截断
_SUMMARY_MAX_TOKENS = 1600

# 动机推测固定免责提示，由后端注入，模型不输出
_IMPULSE_MOTIVES_NOTE = (
    "以上只是根据你的描述做出的可能推测，不是心理测评结论。如果你不认同，可以直接跳过。"
)

# 普通回复上下文限制：最近 10 条消息，常规正文合计不超过 2500 字符；
# 当前用户最新问题始终完整保留，其单独超长时允许突破常规预算。
_REPLY_HISTORY_LIMIT = 10
_REPLY_CONTEXT_CHARS = 2500
_REPLY_MESSAGE_CHARS = 1200

# 总结上下文限制：最近 10 条消息，正文合计不超过 3500 字符
_SUMMARY_HISTORY_LIMIT = 10
_SUMMARY_CONTEXT_CHARS = 3500
_SUMMARY_MESSAGE_CHARS = 1200


def _fit_history(
    messages: list[AIMessage],
    limit: int,
    context_chars: int,
    message_chars: int,
    trim_latest: bool = True,
) -> list[dict[str, str]]:
    """从最新消息向前取用，控制输入长度；原始问题始终由 system 携带，不在此处处理。

    - 最多取最近 limit 条；
    - 正文合计不超过 context_chars，超预算时从最早的历史消息开始整条舍弃；
    - 最新一条始终完整保留（哪怕单独超长），避免丢失用户刚发送的问题；
    - trim_latest 为 True 时，summary 可按 message_chars 单条截断所有选中消息；
      reply 传 False 时不截断历史消息，只按完整消息整条取舍。
    """
    selected: list[dict[str, str]] = []
    used = 0
    for index, message in enumerate(reversed(messages[-limit:])):
        content = message.content.strip()
        if trim_latest and len(content) > message_chars:
            content = content[:message_chars] + "…"
        if selected and used + len(content) > context_chars:
            break
        selected.append({"role": message.role, "content": content})
        used += len(content)
    selected.reverse()
    return selected


def _summary_history(payload: DeepAIRequest) -> list[dict[str, str]]:
    return _fit_history(
        payload.messages,
        _SUMMARY_HISTORY_LIMIT,
        _SUMMARY_CONTEXT_CHARS,
        _SUMMARY_MESSAGE_CHARS,
        trim_latest=True,
    )


def _reply_history(payload: DeepAIRequest) -> list[dict[str, str]]:
    return _fit_history(
        payload.messages,
        _REPLY_HISTORY_LIMIT,
        _REPLY_CONTEXT_CHARS,
        _REPLY_MESSAGE_CHARS,
        trim_latest=False,
    )


def _get_client() -> AsyncOpenAI:
    """原 KOpenAI 客户端；三种模式已切换到 DeepSeek 官方，此处仅作备用配置保留。"""
    global _client
    if not AI_ENABLED:
        raise ApiError(503, AI_DISABLED, "AI 服务未开启")
    if not AI_API_KEY or not AI_BASE_URL or not AI_MODEL:
        raise ApiError(503, AI_DISABLED, "AI 服务未配置完整")
    if _client is None:
        _client = AsyncOpenAI(
            api_key=AI_API_KEY,
            base_url=AI_BASE_URL,
            timeout=AI_TIMEOUT_SECONDS,
            max_retries=0,
        )
    return _client


def _get_deepseek_client() -> AsyncOpenAI:
    """Impulse 流式专用客户端，与原 OpenAI 兼容客户端完全独立。"""
    global _deepseek_client
    if not DEEPSEEK_API_KEY or not DEEPSEEK_BASE_URL or not DEEPSEEK_STREAM_MODEL:
        raise ApiError(503, AI_DISABLED, "DeepSeek 流式服务未配置完整")
    if _deepseek_client is None:
        _deepseek_client = AsyncOpenAI(
            api_key=DEEPSEEK_API_KEY,
            base_url=DEEPSEEK_BASE_URL,
            timeout=_IMPULSE_STREAM_TOTAL_TIMEOUT_SECONDS,
            max_retries=0,
        )
    return _deepseek_client


def _build_messages(payload: DeepAIRequest) -> list[dict[str, str]]:
    if payload.intent == "opening":
        system = _SYSTEM_OPENING
        history: list[dict[str, str]] = []
    elif payload.intent == "summary":
        system = _SYSTEM_SUMMARY
        history = _summary_history(payload)
    else:
        system = _SYSTEM_REPLY
        history = _reply_history(payload)

    messages = [
        {"role": "system", "content": f"{system}\n\n用户的原始问题：{payload.question}"}
    ]
    messages.extend(history)
    return messages


def _invalid_response() -> ApiError:
    return ApiError(502, AI_INVALID_RESPONSE, "AI 返回的内容格式不正确，请稍后重试")


def _clean_list(data: dict[str, Any], key: str) -> list[str]:
    """校验字符串数组字段：允许空数组，拒绝非数组与结构化元素。"""
    value = data.get(key)
    if not isinstance(value, list):
        raise _invalid_response()
    items: list[str] = []
    for item in value:
        # 只接受字符串与数字；对象、数组等结构视为类型错误
        if not isinstance(item, (str, int, float)):
            raise _invalid_response()
        text = str(item).strip()
        if text:
            items.append(text)
    # 空数组合法：模型可能判断“暂无明显项”，不应当作格式错误
    return items[:5]


def _parse_summary(raw: str, *, finish_reason: str | None = None) -> dict[str, Any]:
    """解析模型返回的 JSON 总结；解析失败时明确报错，不猜测内容。

    失败时只记录静态错误类型、脱敏 finish_reason 与字符数，
    不记录原始输出、对话内容或 JSON 字段名。
    """
    text = raw.strip()

    def fail(reason: str) -> ApiError:
        logger.warning(
            "summary parse failed reason=%s finish_reason=%s chars=%d",
            reason,
            _diagnostic_identifier(finish_reason),
            len(raw),
        )
        return _invalid_response()

    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise fail("no_json_object")
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise fail("json_decode_error") from exc
    if not isinstance(data, dict):
        raise fail("root_not_object")

    tendency = data.get("tendency")
    if not isinstance(tendency, str) or not tendency.strip():
        raise fail("tendency_invalid")

    staged_plan = data.get("staged_plan")
    if staged_plan is not None and not isinstance(staged_plan, str):
        staged_plan = None

    try:
        reasons = _clean_list(data, "reasons")
        uncertainties = _clean_list(data, "uncertainties")
        next_steps = _clean_list(data, "next_steps")
    except ApiError:
        raise fail("list_field_invalid") from None

    return {
        "tendency": tendency.strip(),
        "reasons": reasons,
        "uncertainties": uncertainties,
        "next_steps": next_steps,
        "staged_plan": staged_plan.strip() if isinstance(staged_plan, str) and staged_plan.strip() else None,
    }


def _build_quick_messages(payload: QuickAIRequest) -> list[dict[str, str]]:
    user = f"用户的问题：{payload.question.strip()}"
    if payload.supplement:
        user += f"\n用户补充：{payload.supplement.strip()}"
    return [
        {"role": "system", "content": _SYSTEM_QUICK},
        {"role": "user", "content": user},
    ]


def _parse_quick(raw: str) -> dict[str, Any]:
    """解析快速决定 JSON；字段缺失或类型不合法时报错，不补造答案内容。"""
    text = raw.strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise _invalid_response()
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise _invalid_response() from exc
    if not isinstance(data, dict):
        raise _invalid_response()

    data["result_source"] = "ai"
    try:
        result = QuickAIResult.model_validate(data)
    except ValidationError as exc:
        raise _invalid_response() from exc
    return result.model_dump()


async def generate_quick_ai(payload: QuickAIRequest) -> dict[str, Any]:
    """调用真实模型生成快速决定；失败抛出 ApiError，不做本地随机兜底。"""
    if not AI_ENABLED:
        raise ApiError(503, AI_DISABLED, "AI 服务未开启")
    # 与其他模式共用 DeepSeek 官方客户端；原 KOpenAI 客户端仅作备用配置保留
    client = _get_deepseek_client()
    started = time.monotonic()

    try:
        completion = await client.chat.completions.create(
            model=DEEPSEEK_STREAM_MODEL,
            messages=_build_quick_messages(payload),
            temperature=0.6,
            response_format={"type": "json_object"},
            max_tokens=_QUICK_MAX_TOKENS,
            timeout=AI_TIMEOUT_SECONDS,
        )
    except APITimeoutError as exc:
        raise ApiError(504, AI_TIMEOUT, "AI 响应超时，请稍后重试") from exc
    except APIConnectionError as exc:
        raise ApiError(502, AI_UPSTREAM_ERROR, "暂时无法连接 AI 服务，请稍后重试") from exc
    except APIStatusError as exc:
        logger.warning("ai upstream error intent=quick status=%s", exc.status_code)
        raise ApiError(502, AI_UPSTREAM_ERROR, "AI 服务返回异常，请稍后重试") from exc
    except ApiError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("ai call failed intent=quick")
        raise ApiError(502, AI_UPSTREAM_ERROR, "AI 服务暂时不可用") from exc

    elapsed_ms = int((time.monotonic() - started) * 1000)
    logger.info("ai call intent=quick model=%s elapsed_ms=%d", DEEPSEEK_STREAM_MODEL, elapsed_ms)

    choices = completion.choices or []
    content = (choices[0].message.content or "").strip() if choices else ""
    if not content:
        raise _invalid_response()
    return _parse_quick(content)


def _build_impulse_messages(payload: ImpulseAIRequest) -> list[dict[str, str]]:
    user = f"用户想做的事：{payload.question.strip()}"
    system = _SYSTEM_IMPULSE
    if payload.supplement:
        # 第二轮不允许再澄清，系统提示必须明确覆盖首次请求的澄清规则
        system = f"{_SYSTEM_IMPULSE}\n\n{_SYSTEM_IMPULSE_FOLLOW_UP}"
        user += f"\n用户补充（已提供，不得再次追问）：{payload.supplement.strip()}"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _build_impulse_stream_messages(payload: ImpulseAIRequest) -> list[dict[str, str]]:
    user = f"用户想做的事：{payload.question.strip()}"
    system = _SYSTEM_IMPULSE_STREAM
    if payload.supplement:
        system = f"{system}\n\n{_SYSTEM_IMPULSE_FOLLOW_UP}"
        user += f"\n用户补充（已提供，不得再次追问）：{payload.supplement.strip()}"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _parse_impulse(raw: str, *, require_analysis: bool = False) -> dict[str, Any]:
    """整段直接解析冲动拦截 JSON；补充请求必须返回正式分析。"""
    try:
        data = json.loads(raw.strip())
    except json.JSONDecodeError as exc:
        raise _invalid_response() from exc
    if not isinstance(data, dict):
        raise _invalid_response()

    try:
        output = ImpulseModelOutput.model_validate(data)
    except ValidationError as exc:
        raise _invalid_response() from exc

    if require_analysis and output.needs_clarification:
        raise ApiError(502, AI_INVALID_RESPONSE, "AI 未能生成正式分析，请稍后重试")

    result = output.model_dump()
    result["mode"] = "impulse"
    result["motives_note"] = _IMPULSE_MOTIVES_NOTE
    result["result_source"] = "ai"
    result["motives"] = [
        {**motive, "id": f"m-{index}"}
        for index, motive in enumerate(result["motives"], start=1)
    ]
    result["alternatives"] = [
        {**alternative, "id": f"a-{index}"}
        for index, alternative in enumerate(result["alternatives"], start=1)
    ]

    try:
        validated = ImpulseAIResult.model_validate(result)
    except ValidationError as exc:
        raise _invalid_response() from exc
    return validated.model_dump()


async def generate_impulse_ai(payload: ImpulseAIRequest) -> dict[str, Any]:
    """调用真实模型生成冲动拦截分析；失败抛出 ApiError，不做本地 Mock 兜底。"""
    if not AI_ENABLED:
        raise ApiError(503, AI_DISABLED, "AI 服务未开启")
    # 统一使用 DeepSeek 官方客户端；原 KOpenAI 客户端保留但已无调用方
    client = _get_deepseek_client()
    started = time.monotonic()

    try:
        completion = await client.chat.completions.create(
            model=DEEPSEEK_STREAM_MODEL,
            messages=_build_impulse_messages(payload),
            temperature=0.6,
            response_format={"type": "json_object"},
            max_tokens=_IMPULSE_MAX_TOKENS,
            timeout=_IMPULSE_TIMEOUT_SECONDS,
        )
    except APITimeoutError as exc:
        raise ApiError(504, AI_TIMEOUT, "AI 响应超时，请稍后重试") from exc
    except APIConnectionError as exc:
        raise ApiError(502, AI_UPSTREAM_ERROR, "暂时无法连接 AI 服务，请稍后重试") from exc
    except APIStatusError as exc:
        logger.warning("ai upstream error intent=impulse status=%s", exc.status_code)
        raise ApiError(502, AI_UPSTREAM_ERROR, "AI 服务返回异常，请稍后重试") from exc
    except ApiError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("ai call failed intent=impulse")
        raise ApiError(502, AI_UPSTREAM_ERROR, "AI 服务暂时不可用") from exc

    elapsed_ms = int((time.monotonic() - started) * 1000)
    logger.info(
        "ai call intent=impulse model=%s elapsed_ms=%d", DEEPSEEK_STREAM_MODEL, elapsed_ms
    )

    choices = completion.choices or []
    content = (choices[0].message.content or "").strip() if choices else ""
    if not content:
        raise _invalid_response()
    return _parse_impulse(content, require_analysis=bool(payload.supplement))


class _ImpulseControlGate:
    """按根对象字段顺序确认三个控制字段，不依赖 Prompt 保证字段顺序。"""

    _REQUIRED = {"needs_clarification", "clarifying_question", "risk_notice"}

    def __init__(self) -> None:
        self._text = ""
        self._pos = 0
        self._state = "root"
        self._key: str | None = None
        self._controls: dict[str, Any] = {}
        self._decoder = json.JSONDecoder()

    @property
    def controls(self) -> dict[str, Any] | None:
        if len(self._controls) != len(self._REQUIRED):
            return None
        return dict(self._controls)

    def feed(self, chunk: str) -> dict[str, Any] | None:
        controls = self.controls
        if controls is not None:
            return controls
        self._text += chunk
        return self._advance()

    def finish(self) -> dict[str, Any]:
        controls = self.controls
        if controls is None:
            raise _invalid_response()
        return controls

    def _skip_whitespace(self) -> None:
        while self._pos < len(self._text) and self._text[self._pos] in " \t\r\n":
            self._pos += 1

    def _advance(self) -> dict[str, Any] | None:
        while True:
            self._skip_whitespace()
            if self._state == "root":
                if self._pos >= len(self._text):
                    return None
                if self._text[self._pos] != "{":
                    raise _invalid_response()
                self._pos += 1
                self._state = "key_or_end"
                continue

            if self._state in {"key", "key_or_end"}:
                if self._pos >= len(self._text):
                    return None
                if self._state == "key_or_end" and self._text[self._pos] == "}":
                    raise _invalid_response()
                if self._text[self._pos] != '"':
                    raise _invalid_response()
                try:
                    key, end = self._decoder.raw_decode(self._text, self._pos)
                except json.JSONDecodeError:
                    return None
                if not isinstance(key, str):
                    raise _invalid_response()
                self._key = key
                self._pos = end
                self._state = "colon"
                continue

            if self._state == "colon":
                if self._pos >= len(self._text):
                    return None
                if self._text[self._pos] != ":":
                    raise _invalid_response()
                self._pos += 1
                self._state = "value"
                continue

            if self._state == "value":
                if self._pos >= len(self._text):
                    return None
                value_start = self._pos
                try:
                    value, end = self._decoder.raw_decode(self._text, value_start)
                except json.JSONDecodeError:
                    return None
                except RecursionError as exc:
                    raise _invalid_response() from exc
                self._pos = end
                self._skip_whitespace()
                if self._pos >= len(self._text):
                    self._pos = value_start
                    return None
                delimiter = self._text[self._pos]
                if delimiter not in ",}":
                    self._pos = value_start
                    return None
                self._store_control(value)
                controls = self.controls
                if controls is not None:
                    return controls
                if delimiter == "}":
                    raise _invalid_response()
                self._pos += 1
                self._state = "key"
                continue

            raise _invalid_response()

    def _store_control(self, value: Any) -> None:
        key = self._key
        if key not in self._REQUIRED:
            return
        if key in self._controls:
            raise _invalid_response()
        if key == "needs_clarification" and type(value) is not bool:
            raise _invalid_response()
        if key in {"clarifying_question", "risk_notice"} and value is not None:
            if not isinstance(value, str):
                raise _invalid_response()
        self._controls[key] = value
        controls = self.controls
        if controls is None:
            return
        if controls["needs_clarification"]:
            question = controls["clarifying_question"]
            if not isinstance(question, str) or not question.strip():
                raise _invalid_response()
        elif controls["clarifying_question"] is not None:
            raise _invalid_response()


async def open_impulse_stream(payload: ImpulseAIRequest) -> tuple[Any, float]:
    """在响应头返回前建立 DeepSeek 流，并返回全链路截止时刻。"""
    if not AI_ENABLED:
        raise ApiError(503, AI_DISABLED, "AI 服务未开启")
    client = _get_deepseek_client()
    started = time.monotonic()
    deadline = started + _IMPULSE_STREAM_TOTAL_TIMEOUT_SECONDS
    try:
        stream = await asyncio.wait_for(
            client.chat.completions.create(
                model=DEEPSEEK_STREAM_MODEL,
                messages=_build_impulse_stream_messages(payload),
                temperature=0.6,
                response_format={"type": "json_object"},
                max_tokens=_IMPULSE_STREAM_MAX_TOKENS,
                timeout=_IMPULSE_STREAM_TOTAL_TIMEOUT_SECONDS,
                stream=True,
            ),
            timeout=_IMPULSE_STREAM_TOTAL_TIMEOUT_SECONDS,
        )
    except (asyncio.TimeoutError, APITimeoutError) as exc:
        raise ApiError(504, AI_TIMEOUT, "AI 响应超时，请稍后重试") from exc
    except APIConnectionError as exc:
        raise ApiError(502, AI_UPSTREAM_ERROR, "暂时无法连接 AI 服务，请稍后重试") from exc
    except APIStatusError as exc:
        logger.warning("ai upstream error intent=impulse status=%s", exc.status_code)
        raise ApiError(502, AI_UPSTREAM_ERROR, "AI 服务返回异常，请稍后重试") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("ai stream open failed intent=impulse")
        raise ApiError(502, AI_UPSTREAM_ERROR, "AI 服务暂时不可用") from exc

    logger.info(
        "ai stream opened intent=impulse model=%s elapsed_ms=%d",
        DEEPSEEK_STREAM_MODEL,
        int((time.monotonic() - started) * 1000),
    )
    return stream, deadline


def _visible_impulse_events(
    events: list[dict[str, Any]], controls: dict[str, Any]
) -> list[dict[str, Any]]:
    if not controls["needs_clarification"]:
        return events
    return [
        event
        for event in events
        if event.get("type")
        not in {"section_start", "section_delta", "section_complete", "analysis_ready"}
    ]


async def iter_impulse_sse(
    stream: Any,
    payload: ImpulseAIRequest,
    *,
    deadline: float | None = None,
) -> AsyncIterator[str]:
    """门禁并下发分节事件；终校前关闭上游，仅终校成功可完成分析。"""
    parser = ImpulseJsonStreamParser()
    control_gate = _ImpulseControlGate()
    raw_parts: list[str] = []
    pending_events: list[dict[str, Any]] = []
    next_task: asyncio.Task[Any] | None = None
    terminal_error: ApiError | None = None
    result: dict[str, Any] | None = None
    started = time.monotonic()
    if deadline is None:
        deadline = started + _IMPULSE_STREAM_TOTAL_TIMEOUT_SECONDS

    try:
        iterator = stream.__aiter__()
        while True:
            if time.monotonic() >= deadline:
                raise asyncio.TimeoutError
            next_task = asyncio.create_task(anext(iterator))
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise asyncio.TimeoutError
                done, _ = await asyncio.wait(
                    {next_task},
                    timeout=min(_IMPULSE_STREAM_HEARTBEAT_SECONDS, remaining),
                )
                if next_task in done:
                    break
                if time.monotonic() >= deadline:
                    raise asyncio.TimeoutError
                yield ": heartbeat\n\n"

            task = next_task
            next_task = None
            try:
                chunk = task.result()
            except StopAsyncIteration:
                break
            if time.monotonic() >= deadline:
                raise asyncio.TimeoutError

            choices = getattr(chunk, "choices", None) or []
            content = getattr(choices[0].delta, "content", None) if choices else None
            if not content:
                continue
            raw_parts.append(content)
            events = parser.feed(content)
            controls = control_gate.feed(content)
            if controls is None:
                pending_events.extend(events)
                continue
            if pending_events:
                events = [*pending_events, *events]
                pending_events.clear()
            for event in _visible_impulse_events(events, controls):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        final_events = parser.finish()
        controls = control_gate.finish()
        if parser.mode != controls["needs_clarification"]:
            raise _invalid_response()
        if pending_events:
            final_events = [*pending_events, *final_events]
            pending_events.clear()
        for event in _visible_impulse_events(final_events, controls):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        result = _parse_impulse(
            "".join(raw_parts), require_analysis=bool(payload.supplement)
        )
        if time.monotonic() >= deadline:
            raise asyncio.TimeoutError
    except asyncio.TimeoutError:
        logger.warning("ai stream timeout intent=impulse")
        terminal_error = ApiError(504, AI_TIMEOUT, "AI 响应超时，请稍后重试")
    except ImpulseStreamError as exc:
        logger.warning("ai stream parse failed intent=impulse stage=%s", exc.stage)
        terminal_error = _invalid_response()
    except ApiError as exc:
        logger.warning("ai stream result invalid intent=impulse code=%s", exc.code)
        terminal_error = exc
    except Exception:  # noqa: BLE001
        logger.warning("ai stream interrupted intent=impulse")
        terminal_error = ApiError(502, AI_UPSTREAM_ERROR, "AI 输出中断，请重试")
    finally:
        if next_task is not None:
            if not next_task.done():
                next_task.cancel()
            await asyncio.gather(next_task, return_exceptions=True)
        close = getattr(stream, "aclose", None)
        if close is not None:
            try:
                await close()
            except Exception:  # noqa: BLE001
                logger.warning("ai stream close failed intent=impulse")

    if terminal_error is not None:
        data = {
            "type": "error",
            "error": {"code": terminal_error.code, "message": terminal_error.message},
        }
        yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
        return

    yield f"data: {json.dumps({'type': 'analysis_complete', 'data': result}, ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"
    logger.info(
        "ai stream done intent=impulse elapsed_ms=%d",
        int((time.monotonic() - started) * 1000),
    )


def _diagnostic_identifier(value: Any) -> str:
    if value is None:
        return "-"
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,128}", value):
        return "[redacted]"
    if any(secret and secret in value for secret in (AI_API_KEY, DEEPSEEK_API_KEY)):
        return "[redacted]"
    return value


async def generate_deep_ai(
    payload: DeepAIRequest, *, request_id: str | None = None
) -> dict[str, Any]:
    """调用真实模型；成功返回 {content} 或 {summary}，失败抛出 ApiError。"""
    if not AI_ENABLED:
        raise ApiError(503, AI_DISABLED, "AI 服务未开启")
    # 与其他模式共用 DeepSeek 官方客户端；原 KOpenAI 客户端仅作备用配置保留
    client = _get_deepseek_client()
    started = time.monotonic()

    request: dict[str, Any] = {
        "model": DEEPSEEK_STREAM_MODEL,
        "messages": _build_messages(payload),
        "temperature": 0.3 if payload.intent == "summary" else 0.6,
        "max_tokens": _SUMMARY_MAX_TOKENS if payload.intent == "summary" else AI_MAX_TOKENS,
        "timeout": AI_TIMEOUT_SECONDS,
    }
    if payload.intent == "summary":
        # 只有总结需要结构化 JSON；开场与回复是自然语言，套用 JSON 模式会破坏输出
        request["response_format"] = {"type": "json_object"}

    try:
        completion = await client.chat.completions.create(**request)
    except APITimeoutError as exc:
        raise ApiError(504, AI_TIMEOUT, "AI 响应超时，请稍后重试") from exc
    except APIConnectionError as exc:
        raise ApiError(502, AI_UPSTREAM_ERROR, "暂时无法连接 AI 服务，请稍后重试") from exc
    except APIStatusError as exc:
        logger.warning(
            "ai upstream error intent=%s status=%s", payload.intent, exc.status_code
        )
        raise ApiError(502, AI_UPSTREAM_ERROR, "AI 服务返回异常，请稍后重试") from exc
    except ApiError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("ai call failed intent=%s", payload.intent)
        raise ApiError(502, AI_UPSTREAM_ERROR, "AI 服务暂时不可用") from exc

    elapsed_ms = int((time.monotonic() - started) * 1000)
    logger.info(
        "ai call intent=%s model=%s elapsed_ms=%d",
        payload.intent,
        DEEPSEEK_STREAM_MODEL,
        elapsed_ms,
    )

    choices = completion.choices or []
    choice = choices[0] if choices else None
    response_message = choice.message if choice is not None else None
    raw_content = response_message.content if response_message is not None else None
    content = (raw_content or "").strip()
    finish_reason = getattr(choice, "finish_reason", None) if choice is not None else None

    if payload.intent == "summary" and not content:
        logger.warning(
            "ai empty content feature=deep intent=summary request_id=%s model=%s "
            "finish_reason=%s content_type=%s raw_chars=%d stripped_chars=%d "
            "has_refusal=%s has_tool_calls=%s choices=%d",
            _diagnostic_identifier(request_id),
            _diagnostic_identifier(getattr(completion, "model", None)),
            _diagnostic_identifier(finish_reason),
            type(raw_content).__name__,
            len(raw_content) if isinstance(raw_content, str) else 0,
            len(content),
            bool(getattr(response_message, "refusal", None)),
            bool(getattr(response_message, "tool_calls", None)),
            len(choices),
        )
        raise ApiError(502, AI_INVALID_RESPONSE, "AI 未返回有效内容，请稍后重试。")

    if payload.intent == "summary" and finish_reason == "length":
        # 输出被 max_tokens 截断时 JSON 必然不完整，单独提示，避免误报为格式错误
        logger.warning(
            "ai summary truncated finish_reason=length chars=%d", len(content)
        )
        raise ApiError(
            502,
            AI_INVALID_RESPONSE,
            "总结内容较长被截断，请稍后重试，或先继续对话再生成总结",
        )

    if not content:
        # 空正文是独立失败形态：上游可能返回空 choices 或空字符串，需与解析失败区分
        usage = getattr(completion, "usage", None)
        logger.warning(
            "ai empty content intent=%s finish_reason=%s choices=%d prompt_tokens=%s completion_tokens=%s",
            payload.intent,
            _diagnostic_identifier(finish_reason),
            len(choices),
            getattr(usage, "prompt_tokens", None),
            getattr(usage, "completion_tokens", None),
        )
        raise _invalid_response()

    if payload.intent == "summary":
        return {"summary": _parse_summary(content, finish_reason=finish_reason)}
    return {"content": content}


async def open_deep_stream(payload: DeepAIRequest) -> Any:
    """发起流式请求。

    在响应头返回前完成建连与错误映射，上游 4xx/超时仍能返回普通 JSON 错误；
    之后的增量由 iter_sse 逐段下发。
    """
    if not AI_ENABLED:
        raise ApiError(503, AI_DISABLED, "AI 服务未开启")
    # 与其他模式共用 DeepSeek 官方客户端；原 KOpenAI 客户端仅作备用配置保留
    client = _get_deepseek_client()
    started = time.monotonic()
    try:
        stream = await client.chat.completions.create(
            model=DEEPSEEK_STREAM_MODEL,
            messages=_build_messages(payload),
            temperature=0.6,
            max_tokens=AI_MAX_TOKENS,
            timeout=AI_TIMEOUT_SECONDS,
            stream=True,
        )
    except APITimeoutError as exc:
        raise ApiError(504, AI_TIMEOUT, "AI 响应超时，请稍后重试") from exc
    except APIConnectionError as exc:
        raise ApiError(502, AI_UPSTREAM_ERROR, "暂时无法连接 AI 服务，请稍后重试") from exc
    except APIStatusError as exc:
        logger.warning(
            "ai upstream error intent=%s status=%s", payload.intent, exc.status_code
        )
        raise ApiError(502, AI_UPSTREAM_ERROR, "AI 服务返回异常，请稍后重试") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("ai stream open failed intent=%s", payload.intent)
        raise ApiError(502, AI_UPSTREAM_ERROR, "AI 服务暂时不可用") from exc

    logger.info(
        "ai stream opened intent=%s model=%s elapsed_ms=%d",
        payload.intent,
        DEEPSEEK_STREAM_MODEL,
        int((time.monotonic() - started) * 1000),
    )
    return stream


async def iter_sse(stream: Any, intent: str) -> AsyncIterator[str]:
    """把上游增量转换为 SSE；流中异常以 error 事件结束，不泄漏上游细节。"""
    started = time.monotonic()
    try:
        async for chunk in stream:
            choices = getattr(chunk, "choices", None) or []
            delta = getattr(choices[0].delta, "content", None) if choices else None
            if delta:
                yield f"data: {json.dumps({'delta': delta}, ensure_ascii=False)}\n\n"
    except Exception:  # noqa: BLE001
        logger.warning("ai stream interrupted intent=%s", intent)
        payload = {
            "error": {"code": AI_UPSTREAM_ERROR, "message": "AI 输出中断，请重试"}
        }
        yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
        return

    yield "data: [DONE]\n\n"
    logger.info(
        "ai stream done intent=%s elapsed_ms=%d",
        intent,
        int((time.monotonic() - started) * 1000),
    )
