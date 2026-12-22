"""阶段 4.3：冲动拦截真实 AI 接入的离线自动化测试。

约束：
- 使用 Python 标准库 unittest；
- 用 fake client 替换模型调用，不连接网络、不调用真实 AI；
- 不读取或打印 .env 中的密钥。
"""

from __future__ import annotations

import asyncio
import copy
import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from openai import APIConnectionError, APITimeoutError
from pydantic import ValidationError
from starlette.requests import Request

from app.api import decisions as decisions_api
from app.core.errors import (
    AI_DISABLED,
    AI_INVALID_RESPONSE,
    AI_TIMEOUT,
    AI_UPSTREAM_ERROR,
    ApiError,
)
from app.schemas.ai import ImpulseAIRequest
from app.services import ai as ai_service
from app.services.ai import (
    _IMPULSE_MOTIVES_NOTE,
    _build_impulse_messages,
    _build_impulse_stream_messages,
    _get_deepseek_client,
    _parse_impulse,
    generate_impulse_ai,
    iter_impulse_sse,
    open_impulse_stream,
)


def json_text(fields: dict[str, object]) -> str:
    return json.dumps(fields, ensure_ascii=False)


def valid_impulse() -> dict[str, object]:
    """正常态合法输出；不含 mode、motives_note、result_source 与 id。"""
    return {
        "acknowledgement": "能理解你想马上行动的心情，先一起把代价看清楚。",
        "motive_summary": "推动你的可能既有真实需求，也有当下的情绪。",
        "motives": [
            {"statement": "你可能希望尽快结束反复纠结的状态。", "basis": "你提到想立刻做决定。"},
            {"statement": "优惠信息也许放大了紧迫感。", "basis": "描述里出现了限时提示。"},
        ],
        "costs": [
            {
                "key": "economic",
                "label": "经济成本",
                "status": "known",
                "detail": "你提到了具体金额，建议再核对附加花费。",
                "to_verify": None,
            },
            {
                "key": "time",
                "label": "时间成本",
                "status": "unknown",
                "detail": None,
                "to_verify": "需要投入多少时间、持续多久。",
            },
        ],
        "unknowns": ["这笔钱占可支配资金的比例"],
        "alternatives": [
            {
                "title": "先放进清单观察几天",
                "description": "把商品加入清单，暂时不付款。",
                "validation_signal": "几天后仍然能说出具体使用场景。",
            }
        ],
        "cooling_period": {
            "suggested_days": 3,
            "rationale": "金额不高、可逆性较好，三天足够区分需要和想要。",
            "during_period": ["记录想起它的次数。"],
            "revisit_conditions": ["三天后仍能说出具体使用场景。"],
        },
        "needs_clarification": False,
        "clarifying_question": None,
        "risk_notice": None,
    }


def clarification_impulse() -> dict[str, object]:
    """澄清态合法输出：分析区为空，冷静期严格零值。"""
    return {
        "acknowledgement": "",
        "motive_summary": "",
        "motives": [],
        "costs": [],
        "unknowns": [],
        "alternatives": [],
        "cooling_period": {
            "suggested_days": 0,
            "rationale": "",
            "during_period": [],
            "revisit_conditions": [],
        },
        "needs_clarification": True,
        "clarifying_question": "你具体想做什么，大概涉及多少钱或多少时间？",
        "risk_notice": None,
    }


def completion(content: str) -> SimpleNamespace:
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def delta_chunk(content: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content=content))]
    )


async def fake_stream(contents: list[str | None], exc: Exception | None = None):
    for content in contents:
        yield delta_chunk(content)
    if exc is not None:
        raise exc


class TrackedStream:
    def __init__(
        self,
        contents: list[str | None],
        exc: Exception | None = None,
        pause_at: int | None = None,
    ) -> None:
        self.contents = contents
        self.exc = exc
        self.pause_at = pause_at
        self.pause_event = asyncio.Event()
        self.pause_started = asyncio.Event()
        self.started = asyncio.Event()
        self.index = 0
        self.closed = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        self.started.set()
        if self.index == self.pause_at and not self.pause_started.is_set():
            self.pause_started.set()
            await self.pause_event.wait()
        if self.index < len(self.contents):
            content = self.contents[self.index]
            self.index += 1
            return delta_chunk(content)
        if self.exc is not None:
            exc = self.exc
            self.exc = None
            raise exc
        raise StopAsyncIteration

    async def aclose(self) -> None:
        self.closed = True


def decode_sse(event: str):
    if event.startswith(":"):
        return event
    data = event.removeprefix("data: ").strip()
    if data == "[DONE]":
        return data
    return json.loads(data)


class FakeCompletions:
    def __init__(self, result: object | None = None, exc: Exception | None = None) -> None:
        self.result = result
        self.exc = exc
        self.calls: list[dict[str, object]] = []

    async def create(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        if self.exc is not None:
            raise self.exc
        assert self.result is not None
        return self.result


class FakeClient:
    def __init__(self, result: object | None = None, exc: Exception | None = None) -> None:
        self.chat = SimpleNamespace(completions=FakeCompletions(result=result, exc=exc))


class ImpulseRequestTests(unittest.TestCase):
    def test_accepts_max_length_question_and_supplement(self) -> None:
        payload = ImpulseAIRequest(question="问" * 500, supplement="补" * 500)

        self.assertEqual(len(payload.question), 500)
        self.assertEqual(len(payload.supplement or ""), 500)

    def test_rejects_empty_question(self) -> None:
        with self.assertRaises(ValidationError):
            ImpulseAIRequest(question="")

    def test_rejects_question_over_500(self) -> None:
        with self.assertRaises(ValidationError):
            ImpulseAIRequest(question="问" * 501)

    def test_rejects_supplement_over_500(self) -> None:
        with self.assertRaises(ValidationError):
            ImpulseAIRequest(question="问题", supplement="补" * 501)

    def test_blank_supplement_is_normalized_to_none(self) -> None:
        payload = ImpulseAIRequest(question="问题", supplement="   ")

        self.assertIsNone(payload.supplement)

    def test_rejects_extra_fields(self) -> None:
        with self.assertRaises(ValidationError):
            ImpulseAIRequest(question="问题", unexpected="x")


class ImpulseMessageBuildingTests(unittest.TestCase):
    def test_builds_system_and_user_with_supplement(self) -> None:
        payload = ImpulseAIRequest(question="  想换工作  ", supplement="  有点累  ")

        messages = _build_impulse_messages(payload)

        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("冲动拦截", messages[0]["content"])
        self.assertEqual(messages[1]["role"], "user")
        self.assertIn("用户想做的事：想换工作", messages[1]["content"])
        self.assertIn("用户补充（已提供，不得再次追问）：有点累", messages[1]["content"])

    def test_follow_up_prompt_requires_formal_analysis(self) -> None:
        payload = ImpulseAIRequest(question="想换工作", supplement="我月薪八千，存款三万")

        messages = _build_impulse_messages(payload)
        system = messages[0]["content"]

        self.assertIn("needs_clarification 必须为 false", system)
        self.assertIn("clarifying_question 必须为 null", system)
        self.assertIn("不得再向用户提问", system)
        self.assertIn("仍然缺失的信息写入 unknowns", system)
        self.assertIn("不得把用户补充中的数字擅自认定为预算、价格或其他确定信息", system)
        self.assertIn("cooling_period.suggested_days 至少为 1", system)

    def test_first_request_prompt_keeps_clarification_ability(self) -> None:
        payload = ImpulseAIRequest(question="想换工作")

        messages = _build_impulse_messages(payload)

        self.assertNotIn("这是第二轮", messages[0]["content"])

    def test_prompt_requests_concise_output(self) -> None:
        payload = ImpulseAIRequest(question="想换工作")

        messages = _build_impulse_messages(payload)
        system = messages[0]["content"]

        self.assertIn("acknowledgement 控制在 1—2 句话", system)
        self.assertIn("motives 最多 3 条", system)
        self.assertIn("优先只写最值得关注的 3 项", system)
        self.assertIn("unknowns 只列真正影响决策", system)
        self.assertIn("alternatives 最多 2 条", system)
        self.assertIn("每个字段只表达一个核心意思", system)
        self.assertIn("不重复用户已经说过的内容", system)

    def test_omits_empty_supplement(self) -> None:
        payload = ImpulseAIRequest(question="想换工作", supplement="   ")

        messages = _build_impulse_messages(payload)

        self.assertNotIn("用户补充", messages[1]["content"])


class ImpulseParseTests(unittest.TestCase):
    def assert_invalid(self, raw: str) -> None:
        with self.assertRaises(ApiError) as context:
            _parse_impulse(raw)
        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)

    def test_parses_valid_normal_result(self) -> None:
        result = _parse_impulse(json_text(valid_impulse()))

        self.assertEqual(result["mode"], "impulse")
        self.assertEqual(result["result_source"], "ai")
        self.assertEqual(result["motives_note"], _IMPULSE_MOTIVES_NOTE)
        self.assertFalse(result["needs_clarification"])
        self.assertEqual([item["id"] for item in result["motives"]], ["m-1", "m-2"])
        self.assertEqual([item["id"] for item in result["alternatives"]], ["a-1"])
        self.assertEqual(result["costs"][0]["label"], "经济成本")
        self.assertIsNone(result["risk_notice"])

    def test_injects_ids_without_relying_on_model(self) -> None:
        result = _parse_impulse(json_text(valid_impulse()))

        self.assertNotIn("id", valid_impulse()["motives"][0])
        self.assertEqual(result["motives"][0]["id"], "m-1")
        self.assertEqual(result["alternatives"][0]["id"], "a-1")

    def test_rejects_markdown_fenced_json(self) -> None:
        raw = "```json\n" + json_text(valid_impulse()) + "\n```"

        self.assert_invalid(raw)

    def test_rejects_json_with_surrounding_text(self) -> None:
        raw = "这是结果：" + json_text(valid_impulse())

        self.assert_invalid(raw)

    def test_rejects_invalid_json(self) -> None:
        self.assert_invalid("不是 JSON")

    def test_rejects_non_object_json(self) -> None:
        self.assert_invalid("[]")

    def test_rejects_model_supplied_injected_fields(self) -> None:
        data = valid_impulse()
        data["mode"] = "impulse"

        self.assert_invalid(json_text(data))

    def test_rejects_model_supplied_motive_id(self) -> None:
        data = valid_impulse()
        data["motives"][0]["id"] = "m-1"  # type: ignore[index]

        self.assert_invalid(json_text(data))

    def test_rejects_missing_clarifying_question_key(self) -> None:
        data = valid_impulse()
        data.pop("clarifying_question")

        self.assert_invalid(json_text(data))

    def test_rejects_missing_risk_notice_key(self) -> None:
        data = valid_impulse()
        data.pop("risk_notice")

        self.assert_invalid(json_text(data))

    def test_rejects_missing_cost_detail_key(self) -> None:
        data = valid_impulse()
        data["costs"][0].pop("detail")  # type: ignore[index]

        self.assert_invalid(json_text(data))

    def test_rejects_duplicate_cost_keys(self) -> None:
        data = valid_impulse()
        data["costs"][1]["key"] = "economic"  # type: ignore[index]

        self.assert_invalid(json_text(data))

    def test_rejects_more_than_five_costs(self) -> None:
        data = valid_impulse()
        keys = ["time", "economic", "opportunity", "reversibility", "failure"]
        data["costs"] = [
            {
                "key": key,
                "label": f"成本 {index}",
                "status": "known",
                "detail": "已明确。",
                "to_verify": None,
            }
            for index, key in enumerate(keys)
        ] + [
            {
                "key": "time",
                "label": "额外成本",
                "status": "known",
                "detail": "已明确。",
                "to_verify": None,
            }
        ]

        self.assert_invalid(json_text(data))

    def test_rejects_more_than_six_unknowns(self) -> None:
        data = valid_impulse()
        data["unknowns"] = [f"未知 {index}" for index in range(7)]

        self.assert_invalid(json_text(data))

    def test_rejects_normal_result_without_motives(self) -> None:
        data = valid_impulse()
        data["motives"] = []

        self.assert_invalid(json_text(data))

    def test_rejects_normal_result_without_alternatives(self) -> None:
        data = valid_impulse()
        data["alternatives"] = []

        self.assert_invalid(json_text(data))

    def test_rejects_normal_result_without_costs(self) -> None:
        data = valid_impulse()
        data["costs"] = []

        self.assert_invalid(json_text(data))

    def test_rejects_empty_acknowledgement_in_normal_result(self) -> None:
        data = valid_impulse()
        data["acknowledgement"] = "   "

        self.assert_invalid(json_text(data))

    def test_rejects_zero_cooling_days_in_normal_result(self) -> None:
        data = valid_impulse()
        data["cooling_period"]["suggested_days"] = 0  # type: ignore[index]

        self.assert_invalid(json_text(data))

    def test_rejects_clarifying_question_in_normal_result(self) -> None:
        data = valid_impulse()
        data["clarifying_question"] = "还需要了解什么？"

        self.assert_invalid(json_text(data))

    def test_rejects_known_cost_with_to_verify(self) -> None:
        data = valid_impulse()
        data["costs"][0]["to_verify"] = "还需要核对。"  # type: ignore[index]

        self.assert_invalid(json_text(data))

    def test_rejects_known_cost_with_empty_detail(self) -> None:
        data = valid_impulse()
        data["costs"][0]["detail"] = ""  # type: ignore[index]

        self.assert_invalid(json_text(data))

    def test_rejects_unknown_cost_with_detail(self) -> None:
        data = valid_impulse()
        data["costs"][1]["detail"] = "已经知道。"  # type: ignore[index]

        self.assert_invalid(json_text(data))

    def test_rejects_unknown_cost_with_empty_to_verify(self) -> None:
        data = valid_impulse()
        data["costs"][1]["to_verify"] = ""  # type: ignore[index]

        self.assert_invalid(json_text(data))

    def test_accepts_clarification_with_empty_analysis_and_risk_notice(self) -> None:
        data = clarification_impulse()
        data["risk_notice"] = "这件事涉及医疗判断，建议咨询专业人士。"

        result = _parse_impulse(json_text(data), require_analysis=False)

        self.assertTrue(result["needs_clarification"])
        self.assertEqual(result["clarifying_question"], "你具体想做什么，大概涉及多少钱或多少时间？")
        self.assertEqual(result["risk_notice"], "这件事涉及医疗判断，建议咨询专业人士。")
        self.assertEqual(
            result["cooling_period"],
            {
                "suggested_days": 0,
                "rationale": "",
                "during_period": [],
                "revisit_conditions": [],
            },
        )

    def test_rejects_clarification_when_analysis_required(self) -> None:
        with self.assertRaises(ApiError) as context:
            _parse_impulse(json_text(clarification_impulse()), require_analysis=True)

        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)

    def test_second_round_formal_analysis_keeps_unknowns(self) -> None:
        data = valid_impulse()
        data["unknowns"] = ["补充信息中的数字是否属于可支配预算", "这笔支出占月收入的比例"]

        result = _parse_impulse(json_text(data), require_analysis=True)

        self.assertFalse(result["needs_clarification"])
        self.assertIsNone(result["clarifying_question"])
        self.assertEqual(result["unknowns"], data["unknowns"])

    def test_rejects_clarification_with_empty_question(self) -> None:
        data = clarification_impulse()
        data["clarifying_question"] = "   "

        self.assert_invalid(json_text(data))

    def test_rejects_clarification_with_non_zero_cooling(self) -> None:
        data = clarification_impulse()
        data["cooling_period"]["suggested_days"] = 1  # type: ignore[index]

        self.assert_invalid(json_text(data))

    def test_normalizes_empty_risk_notice_to_none(self) -> None:
        result = _parse_impulse(json_text(valid_impulse()))

        self.assertIsNone(result["risk_notice"])

    def test_empty_analysis_is_allowed_only_in_clarification(self) -> None:
        data = copy.deepcopy(clarification_impulse())
        data["needs_clarification"] = False

        self.assert_invalid(json_text(data))


class GenerateImpulseAITests(unittest.IsolatedAsyncioTestCase):
    async def test_returns_valid_structured_result(self) -> None:
        client = FakeClient(result=completion(json_text(valid_impulse())))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            result = await generate_impulse_ai(ImpulseAIRequest(question="要不要买新手机"))

        self.assertEqual(result["mode"], "impulse")
        self.assertEqual(result["result_source"], "ai")
        self.assertEqual(result["motives"][0]["id"], "m-1")
        self.assertFalse(result["needs_clarification"])

    async def test_passes_independent_timeout_to_model_call(self) -> None:
        client = FakeClient(result=completion(json_text(valid_impulse())))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            await generate_impulse_ai(ImpulseAIRequest(question="要不要买新手机"))

        self.assertEqual(client.chat.completions.calls[0]["timeout"], 90.0)

    async def test_calls_deepseek_client_with_json_mode(self) -> None:
        client = FakeClient(result=completion(json_text(valid_impulse())))

        with (
            patch.object(ai_service, "_get_deepseek_client", return_value=client),
            patch.object(
                ai_service,
                "_get_client",
                side_effect=AssertionError("普通 Impulse 不应再使用 KOpenAI 客户端"),
            ),
        ):
            await generate_impulse_ai(ImpulseAIRequest(question="要不要买新手机"))

        call = client.chat.completions.calls[0]
        self.assertEqual(call["model"], ai_service.DEEPSEEK_STREAM_MODEL)
        self.assertEqual(call["response_format"], {"type": "json_object"})
        self.assertEqual(call["max_tokens"], 4096)
        self.assertEqual(call["temperature"], 0.6)
        self.assertEqual(call["timeout"], 90.0)
        self.assertFalse(call.get("stream", False))

    async def test_disabled_ai_raises_before_creating_client(self) -> None:
        with (
            patch.object(ai_service, "AI_ENABLED", False),
            patch.object(
                ai_service,
                "_get_deepseek_client",
                side_effect=AssertionError("关闭状态下不应创建客户端"),
            ),
        ):
            with self.assertRaises(ApiError) as context:
                await generate_impulse_ai(ImpulseAIRequest(question="要不要买"))

        self.assertEqual(context.exception.status_code, 503)
        self.assertEqual(context.exception.code, AI_DISABLED)

    async def test_accepts_clarification_response(self) -> None:
        client = FakeClient(result=completion(json_text(clarification_impulse())))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            result = await generate_impulse_ai(ImpulseAIRequest(question="想换工作"))

        self.assertTrue(result["needs_clarification"])
        self.assertEqual(result["motives"], [])
        self.assertEqual(result["alternatives"], [])

    async def test_supplement_request_rejects_second_clarification(self) -> None:
        client = FakeClient(result=completion(json_text(clarification_impulse())))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            with self.assertRaises(ApiError) as context:
                await generate_impulse_ai(
                    ImpulseAIRequest(question="想换工作", supplement="我月薪八千，存款三万")
                )

        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)
        self.assertNotIn("澄清", context.exception.message)

    async def test_supplement_request_returns_formal_analysis_with_unknowns(self) -> None:
        data = valid_impulse()
        data["unknowns"] = ["补充中的八千元是否属于可支配预算", "这笔支出占月收入的比例"]
        client = FakeClient(result=completion(json_text(data)))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            result = await generate_impulse_ai(
                ImpulseAIRequest(question="想换工作", supplement="我月薪八千，存款三万")
            )

        self.assertFalse(result["needs_clarification"])
        self.assertIsNone(result["clarifying_question"])
        self.assertEqual(result["unknowns"], data["unknowns"])
        self.assertTrue(result["motives"])
        self.assertTrue(result["costs"])
        self.assertTrue(result["alternatives"])
        self.assertGreaterEqual(result["cooling_period"]["suggested_days"], 1)

    async def test_empty_model_content_raises_invalid_response(self) -> None:
        client = FakeClient(result=completion(""))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            with self.assertRaises(ApiError) as context:
                await generate_impulse_ai(ImpulseAIRequest(question="要不要买"))

        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)

    async def test_timeout_maps_to_business_error(self) -> None:
        client = FakeClient(exc=APITimeoutError(request=SimpleNamespace(headers={})))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            with self.assertRaises(ApiError) as context:
                await generate_impulse_ai(ImpulseAIRequest(question="要不要买"))

        self.assertEqual(context.exception.code, AI_TIMEOUT)

    async def test_upstream_connection_error_maps_to_business_error(self) -> None:
        client = FakeClient(exc=APIConnectionError(request=SimpleNamespace(headers={})))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            with self.assertRaises(ApiError) as context:
                await generate_impulse_ai(ImpulseAIRequest(question="要不要买"))

        self.assertEqual(context.exception.code, AI_UPSTREAM_ERROR)


class ImpulseStreamingTests(unittest.IsolatedAsyncioTestCase):
    def assert_terminal_error(self, events: list[str], code: str):
        decoded = [decode_sse(event) for event in events]
        self.assertFalse(any(item == "[DONE]" for item in decoded))
        self.assertFalse(
            any(
                isinstance(item, dict) and item.get("type") == "analysis_complete"
                for item in decoded
            )
        )
        self.assertIsInstance(decoded[-1], dict)
        self.assertEqual(decoded[-1]["type"], "error")
        self.assertEqual(decoded[-1]["error"]["code"], code)
        return decoded

    async def test_success_emits_sections_before_analysis_complete_and_done(self) -> None:
        raw = json_text(valid_impulse())
        payload = ImpulseAIRequest(question="要不要买新手机")
        stream = TrackedStream([raw])

        events = [event async for event in iter_impulse_sse(stream, payload)]

        decoded = [decode_sse(event) for event in events]
        event_types = [
            item.get("type") if isinstance(item, dict) else item for item in decoded
        ]
        self.assertIn("section_start", event_types)
        self.assertLess(
            event_types.index("section_start"), event_types.index("analysis_complete")
        )
        self.assertEqual(event_types[-2:], ["analysis_complete", "[DONE]"])
        self.assertNotIn("error", event_types)
        result = decoded[-2]["data"]
        self.assertEqual(result["mode"], "impulse")
        self.assertEqual(result["motives"][0]["id"], "m-1")
        self.assertEqual(result["alternatives"][0]["id"], "a-1")
        completed = {
            (item["section"], item["index"])
            for item in decoded
            if isinstance(item, dict) and item.get("type") == "section_complete"
        }
        self.assertIn(("acknowledgement", None), completed)
        self.assertIn(("motives", 0), completed)
        self.assertIn(("costs", 0), completed)
        self.assertIn(("alternatives", 0), completed)
        self.assertIn(("unknowns", 0), completed)
        self.assertIn(("cooling_period", None), completed)
        self.assertTrue(stream.closed)

    async def test_split_json_chunks_reach_final_parser_verbatim(self) -> None:
        raw = json_text(valid_impulse())
        chunks = [raw[index : index + 11] for index in range(0, len(raw), 11)]
        payload = ImpulseAIRequest(question="要不要买新手机", supplement="补充使用需求")

        with patch.object(
            ai_service, "_parse_impulse", wraps=ai_service._parse_impulse
        ) as parse_mock:
            events = [
                event
                async for event in iter_impulse_sse(
                    fake_stream([None, "", *chunks]), payload
                )
            ]

        parse_mock.assert_called_once_with(raw, require_analysis=True)
        self.assertEqual(decode_sse(events[-1]), "[DONE]")
        self.assertEqual(decode_sse(events[-2])["type"], "analysis_complete")

    async def test_upstream_exception_after_ready_has_no_final_result(self) -> None:
        raw = json_text(valid_impulse())
        payload = ImpulseAIRequest(question="要不要买新手机")
        stream = TrackedStream([raw], RuntimeError("upstream interrupted"))

        events = [event async for event in iter_impulse_sse(stream, payload)]

        decoded = self.assert_terminal_error(events, AI_UPSTREAM_ERROR)
        self.assertTrue(
            any(
                isinstance(item, dict) and item.get("type") == "analysis_ready"
                for item in decoded
            )
        )
        self.assertTrue(stream.closed)

    async def test_feed_failure_has_no_final_result_or_done(self) -> None:
        payload = ImpulseAIRequest(question="要不要买新手机")
        stream = TrackedStream(["not JSON"])

        events = [event async for event in iter_impulse_sse(stream, payload)]

        self.assert_terminal_error(events, AI_INVALID_RESPONSE)
        self.assertTrue(stream.closed)

    async def test_finish_failure_has_no_final_result_or_done(self) -> None:
        payload = ImpulseAIRequest(question="要不要买新手机")

        events = [
            event
            async for event in iter_impulse_sse(fake_stream(["{"]), payload)
        ]

        self.assert_terminal_error(events, AI_INVALID_RESPONSE)

    async def test_final_validation_failure_has_no_result_or_done(self) -> None:
        raw = json_text(clarification_impulse())
        payload = ImpulseAIRequest(question="想换工作", supplement="已经补充信息")

        events = [event async for event in iter_impulse_sse(fake_stream([raw]), payload)]

        self.assert_terminal_error(events, AI_INVALID_RESPONSE)

    async def test_open_stream_uses_independent_deepseek_parameters(self) -> None:
        stream = TrackedStream([json_text(valid_impulse())])
        client = FakeClient(result=stream)
        payload = ImpulseAIRequest(question="要不要买新手机")

        with (
            patch.object(ai_service, "_get_deepseek_client", return_value=client),
            patch.object(
                ai_service,
                "_get_client",
                side_effect=AssertionError("KOpenAI client must not be used"),
            ),
        ):
            opened, deadline = await open_impulse_stream(payload)

        self.assertIs(opened, stream)
        self.assertGreater(deadline, time.monotonic())
        call = client.chat.completions.calls[0]
        self.assertTrue(call["stream"])
        self.assertEqual(call["response_format"], {"type": "json_object"})
        self.assertEqual(call["timeout"], 120.0)
        self.assertEqual(call["max_tokens"], 4096)
        self.assertEqual(call["model"], ai_service.DEEPSEEK_STREAM_MODEL)
        self.assertNotIn("stream_options", call)
        self.assertEqual(call["messages"], _build_impulse_stream_messages(payload))
        self.assertNotEqual(call["messages"], _build_impulse_messages(payload))
        await stream.aclose()

    async def test_open_stream_rejects_when_ai_disabled(self) -> None:
        payload = ImpulseAIRequest(question="要不要买新手机")

        with (
            patch.object(ai_service, "AI_ENABLED", False),
            patch.object(
                ai_service,
                "_get_deepseek_client",
                side_effect=AssertionError("关闭时不应创建 DeepSeek 客户端"),
            ),
        ):
            with self.assertRaises(ApiError) as context:
                await open_impulse_stream(payload)

        self.assertEqual(context.exception.status_code, 503)
        self.assertEqual(context.exception.code, AI_DISABLED)

    async def test_stream_endpoint_returns_sse_response(self) -> None:
        raw = json_text(valid_impulse())
        payload = ImpulseAIRequest(question="要不要买新手机")

        async def fake_open(_payload: ImpulseAIRequest):
            return fake_stream([raw]), time.monotonic() + 120.0

        with patch.object(decisions_api, "open_impulse_stream", new=fake_open):
            response = await decisions_api.impulse_review_stream_endpoint(payload)

        events = [event async for event in response.body_iterator]
        self.assertEqual(response.media_type, "text/event-stream")
        self.assertEqual(response.headers["Cache-Control"], "no-cache")
        self.assertEqual(decode_sse(events[-2])["type"], "analysis_complete")
        self.assertEqual(decode_sse(events[-1]), "[DONE]")


    async def test_control_gate_holds_sections_until_all_three_fields(self) -> None:
        raw = json_text(valid_impulse())
        control_start = raw.index('"risk_notice"')
        stream = TrackedStream(
            [raw[:control_start], raw[control_start:]], pause_at=1
        )
        payload = ImpulseAIRequest(question="要不要买新手机")

        with patch.object(ai_service, "_IMPULSE_STREAM_HEARTBEAT_SECONDS", 0.01):
            generator = iter_impulse_sse(stream, payload)
            first_task = asyncio.create_task(anext(generator))
            await asyncio.wait_for(stream.pause_started.wait(), timeout=0.5)
            first = await asyncio.wait_for(first_task, timeout=0.5)
            self.assertEqual(first, ": heartbeat\n\n")
            stream.pause_event.set()
            remaining = [event async for event in generator]

        decoded = [decode_sse(event) for event in remaining]
        self.assertTrue(
            any(
                isinstance(item, dict) and item.get("type") == "section_start"
                for item in decoded
            )
        )
        self.assertEqual(decode_sse(remaining[-1]), "[DONE]")
        self.assertTrue(stream.closed)

    async def test_clarification_never_emits_formal_analysis_sections(self) -> None:
        stream = TrackedStream([json_text(clarification_impulse())])
        payload = ImpulseAIRequest(question="想换工作")

        events = [event async for event in iter_impulse_sse(stream, payload)]

        decoded = [decode_sse(event) for event in events]
        self.assertFalse(
            any(
                isinstance(item, dict)
                and item.get("type") in {
                    "section_start",
                    "section_delta",
                    "section_complete",
                    "analysis_ready",
                }
                for item in decoded
            )
        )
        self.assertEqual(decoded[-2]["type"], "analysis_complete")
        self.assertTrue(decoded[-2]["data"]["needs_clarification"])
        self.assertEqual(decoded[-1], "[DONE]")

    async def test_missing_control_never_forces_section_release(self) -> None:
        data = valid_impulse()
        data["acknowledgement"] = "很长的分析内容" * 100
        del data["risk_notice"]
        stream = TrackedStream([json_text(data)])
        payload = ImpulseAIRequest(question="要不要买新手机")

        events = [event async for event in iter_impulse_sse(stream, payload)]

        decoded = self.assert_terminal_error(events, AI_INVALID_RESPONSE)
        self.assertFalse(
            any(
                isinstance(item, dict) and item.get("type") == "section_start"
                for item in decoded
            )
        )
        self.assertTrue(stream.closed)

    async def test_unclosed_control_string_is_not_confirmed(self) -> None:
        raw = (
            '{"needs_clarification":false,"clarifying_question":null,'
            '"risk_notice":"unfinished'
        )
        payload = ImpulseAIRequest(question="要不要买新手机")

        events = [event async for event in iter_impulse_sse(fake_stream([raw]), payload)]

        decoded = self.assert_terminal_error(events, AI_INVALID_RESPONSE)
        self.assertFalse(
            any(
                isinstance(item, dict) and item.get("type") == "section_start"
                for item in decoded
            )
        )

    async def test_invalid_array_element_has_no_section_complete(self) -> None:
        data = valid_impulse()
        del data["motives"][0]["basis"]  # type: ignore[index]
        payload = ImpulseAIRequest(question="要不要买新手机")

        events = [
            event async for event in iter_impulse_sse(fake_stream([json_text(data)]), payload)
        ]

        decoded = self.assert_terminal_error(events, AI_INVALID_RESPONSE)
        self.assertFalse(
            any(
                isinstance(item, dict)
                and item.get("type") == "section_complete"
                and item.get("section") == "motives"
                and item.get("index") == 0
                for item in decoded
            )
        )

    async def test_invalid_cooling_object_has_no_section_complete(self) -> None:
        data = valid_impulse()
        data["cooling_period"]["suggested_days"] = 0  # type: ignore[index]
        payload = ImpulseAIRequest(question="要不要买新手机")

        events = [
            event async for event in iter_impulse_sse(fake_stream([json_text(data)]), payload)
        ]

        decoded = self.assert_terminal_error(events, AI_INVALID_RESPONSE)
        self.assertFalse(
            any(
                isinstance(item, dict)
                and item.get("type") == "section_complete"
                and item.get("section") == "cooling_period"
                for item in decoded
            )
        )

    async def test_unclosed_analysis_string_has_no_section_complete(self) -> None:
        payload = ImpulseAIRequest(question="要不要买新手机")

        events = [
            event
            async for event in iter_impulse_sse(
                fake_stream(['{"acknowledgement":"unfinished']), payload
            )
        ]

        decoded = self.assert_terminal_error(events, AI_INVALID_RESPONSE)
        self.assertFalse(
            any(
                isinstance(item, dict) and item.get("type") == "section_complete"
                for item in decoded
            )
        )

    async def test_heartbeat_is_comment_frame_and_success_still_completes(self) -> None:
        self.assertEqual(ai_service._IMPULSE_STREAM_HEARTBEAT_SECONDS, 15.0)
        self.assertEqual(ai_service._IMPULSE_STREAM_TOTAL_TIMEOUT_SECONDS, 120.0)
        stream = TrackedStream([json_text(valid_impulse())], pause_at=0)
        payload = ImpulseAIRequest(question="要不要买新手机")

        with patch.object(ai_service, "_IMPULSE_STREAM_HEARTBEAT_SECONDS", 0.01):
            generator = iter_impulse_sse(stream, payload)
            first_task = asyncio.create_task(anext(generator))
            await asyncio.wait_for(stream.started.wait(), timeout=0.5)
            first = await asyncio.wait_for(first_task, timeout=0.5)
            self.assertEqual(first, ": heartbeat\n\n")
            stream.pause_event.set()
            remaining = [event async for event in generator]

        self.assertEqual(decode_sse(remaining[-2])["type"], "analysis_complete")
        self.assertEqual(decode_sse(remaining[-1]), "[DONE]")
        self.assertTrue(stream.closed)

    async def test_total_timeout_closes_stream_without_success(self) -> None:
        stream = TrackedStream([], pause_at=0)
        payload = ImpulseAIRequest(question="要不要买新手机")

        with (
            patch.object(ai_service, "_IMPULSE_STREAM_TOTAL_TIMEOUT_SECONDS", 0.02),
            patch.object(ai_service, "_IMPULSE_STREAM_HEARTBEAT_SECONDS", 0.005),
        ):
            events = [event async for event in iter_impulse_sse(stream, payload)]

        self.assert_terminal_error(events, AI_TIMEOUT)
        self.assertTrue(stream.closed)

    async def test_open_stream_timeout_is_normal_http_business_error(self) -> None:
        class HangingCompletions:
            async def create(self, **kwargs: object) -> object:
                await asyncio.Event().wait()
                raise AssertionError("unreachable")

        client = SimpleNamespace(
            chat=SimpleNamespace(completions=HangingCompletions())
        )
        payload = ImpulseAIRequest(question="要不要买新手机")

        with (
            patch.object(ai_service, "_IMPULSE_STREAM_TOTAL_TIMEOUT_SECONDS", 0.01),
            patch.object(ai_service, "_get_deepseek_client", return_value=client),
        ):
            with self.assertRaises(ApiError) as context:
                await open_impulse_stream(payload)

        self.assertEqual(context.exception.code, AI_TIMEOUT)

    async def test_client_cancellation_closes_stream_without_error_event(self) -> None:
        stream = TrackedStream([], pause_at=0)
        payload = ImpulseAIRequest(question="要不要买新手机")
        generator = iter_impulse_sse(stream, payload)
        task = asyncio.create_task(anext(generator))
        await asyncio.wait_for(stream.started.wait(), timeout=0.5)

        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

        self.assertTrue(stream.closed)


class DeepSeekClientTests(unittest.TestCase):
    def test_uses_independent_config_and_lazy_singleton(self) -> None:
        sentinel = object()
        with (
            patch.object(ai_service, "_deepseek_client", None),
            patch.object(ai_service, "DEEPSEEK_API_KEY", "stream-test-key"),
            patch.object(ai_service, "DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
            patch.object(ai_service, "DEEPSEEK_STREAM_MODEL", "deepseek-chat"),
            patch.object(ai_service, "AsyncOpenAI") as factory,
        ):
            factory.return_value = sentinel
            first = _get_deepseek_client()
            second = _get_deepseek_client()

        self.assertIs(first, sentinel)
        self.assertIs(second, sentinel)
        factory.assert_called_once_with(
            api_key="stream-test-key",
            base_url="https://api.deepseek.com",
            timeout=120.0,
            max_retries=0,
        )


class ImpulseRouteTests(unittest.TestCase):
    def test_route_is_registered(self) -> None:
        routes = {
            (route.path, tuple(sorted(getattr(route, "methods", set()))))
            for route in decisions_api.router.routes
        }

        self.assertIn(("/api/v1/decisions/impulse-review", ("POST",)), routes)
        self.assertIn(("/api/v1/decisions/impulse-review/stream", ("POST",)), routes)


class ImpulseEndpointTests(unittest.IsolatedAsyncioTestCase):
    async def test_endpoint_returns_unified_success_response(self) -> None:
        data = _parse_impulse(json_text(valid_impulse()))
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/decisions/impulse-review",
            "headers": [],
            "query_string": b"",
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
            "scheme": "http",
        }
        request = Request(scope)
        request.state.request_id = "test-request-id"

        async def fake_generate(_payload: ImpulseAIRequest) -> dict[str, object]:
            return data

        with patch.object(decisions_api, "generate_impulse_ai", new=fake_generate):
            response = await decisions_api.impulse_review_endpoint(
                ImpulseAIRequest(question="要不要买新手机"), request
            )

        body = json.loads(response.body)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["success"])
        self.assertEqual(body["data"]["mode"], "impulse")
        self.assertEqual(body["data"]["motives"][0]["id"], "m-1")
        self.assertEqual(body["data"]["alternatives"][0]["id"], "a-1")
        self.assertEqual(body["request_id"], "test-request-id")


if __name__ == "__main__":
    unittest.main()
