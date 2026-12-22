"""阶段 4.2：快速决定真实 AI 接入的离线自动化测试。

约束：
- 使用 Python 标准库 unittest；
- 用 fake client 替换模型调用，不连接网络、不调用真实 AI；
- 不读取或打印 .env 中的密钥。
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from openai import APIConnectionError, APITimeoutError

from app.core.errors import (
    AI_DISABLED,
    AI_INVALID_RESPONSE,
    AI_TIMEOUT,
    AI_UPSTREAM_ERROR,
    ApiError,
)
from app.schemas.ai import QuickAIRequest
from app.services import ai as ai_service
from app.services.ai import _build_quick_messages, _parse_quick, generate_quick_ai


def quick_payload(question: str = "今晚要不要去跑步", supplement: str | None = None) -> QuickAIRequest:
    return QuickAIRequest(question=question, supplement=supplement)


def json_text(fields: dict[str, object]) -> str:
    import json

    return json.dumps(fields, ensure_ascii=False)


def valid_quick() -> str:
    return json_text(
        {
            "mode": "quick",
            "main_direction": "今晚可以先去跑 20 分钟",
            "reason": "你只是在低风险小事上犹豫，先动起来更容易判断感受。",
            "next_step": "换上运动鞋，先出门走 5 分钟。",
            "risk_notice": "",
            "needs_clarification": False,
            "clarifying_question": "",
            "result_source": "ai",
        }
    )


def completion(content: str) -> SimpleNamespace:
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


class FakeCompletions:
    def __init__(self, result: object | None = None, exc: Exception | None = None) -> None:
        self.result = result
        self.exc = exc

    async def create(self, **_kwargs: object) -> object:
        if self.exc is not None:
            raise self.exc
        assert self.result is not None
        return self.result


class FakeClient:
    def __init__(self, result: object | None = None, exc: Exception | None = None) -> None:
        self.chat = SimpleNamespace(completions=FakeCompletions(result=result, exc=exc))


class RecordingCompletions:
    """记录每次调用参数，用于断言 provider 与请求参数。"""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    async def create(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        return completion(valid_quick())


class RecordingClient:
    def __init__(self) -> None:
        self.completions = RecordingCompletions()
        self.chat = SimpleNamespace(completions=self.completions)


class QuickMessageBuildingTests(unittest.TestCase):
    def test_builds_system_and_user_with_supplement(self) -> None:
        messages = _build_quick_messages(quick_payload(supplement="今天有点累"))

        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[1]["role"], "user")
        self.assertIn("用户的问题：今晚要不要去跑步", messages[1]["content"])
        self.assertIn("用户补充：今天有点累", messages[1]["content"])

    def test_empty_supplement_is_treated_as_none(self) -> None:
        payload = quick_payload(supplement="   ")

        messages = _build_quick_messages(payload)

        self.assertNotIn("用户补充", messages[1]["content"])


class QuickParseTests(unittest.TestCase):
    def test_parses_valid_quick_result(self) -> None:
        result = _parse_quick(valid_quick())

        self.assertEqual(result["mode"], "quick")
        self.assertEqual(result["result_source"], "ai")
        self.assertEqual(result["main_direction"], "今晚可以先去跑 20 分钟")
        self.assertFalse(result["needs_clarification"])

    def test_invalid_json_raises_invalid_response(self) -> None:
        with self.assertRaises(ApiError) as context:
            _parse_quick("不是 JSON")

        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)

    def test_missing_required_answer_fields_raises_invalid_response(self) -> None:
        raw = json_text(
            {
                "mode": "quick",
                "main_direction": "",
                "reason": "有理由",
                "next_step": "有下一步",
                "needs_clarification": False,
                "clarifying_question": "",
                "result_source": "ai",
            }
        )

        with self.assertRaises(ApiError) as context:
            _parse_quick(raw)

        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)

    def test_clarification_requires_question(self) -> None:
        raw = json_text(
            {
                "mode": "quick",
                "main_direction": "",
                "reason": "",
                "next_step": "",
                "needs_clarification": True,
                "clarifying_question": "",
                "result_source": "ai",
            }
        )

        with self.assertRaises(ApiError) as context:
            _parse_quick(raw)

        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)

    def test_does_not_invent_result_source(self) -> None:
        raw = json_text(
            {
                "mode": "quick",
                "main_direction": "可以去",
                "reason": "理由",
                "next_step": "下一步",
                "risk_notice": "",
                "needs_clarification": False,
                "clarifying_question": "",
            }
        )

        result = _parse_quick(raw)

        self.assertEqual(result["result_source"], "ai")


class GenerateQuickAITests(unittest.IsolatedAsyncioTestCase):
    async def test_returns_valid_structured_result(self) -> None:
        client = FakeClient(result=completion(valid_quick()))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            result = await generate_quick_ai(quick_payload())

        self.assertEqual(result["mode"], "quick")
        self.assertEqual(result["result_source"], "ai")
        self.assertFalse(result["needs_clarification"])

    async def test_accepts_clarification_response(self) -> None:
        raw = json_text(
            {
                "mode": "quick",
                "main_direction": "",
                "reason": "",
                "next_step": "",
                "risk_notice": "",
                "needs_clarification": True,
                "clarifying_question": "你更在意今天的体力，还是这周的训练计划？",
                "result_source": "ai",
            }
        )
        client = FakeClient(result=completion(raw))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            result = await generate_quick_ai(quick_payload("要不要换工作"))

        self.assertTrue(result["needs_clarification"])
        self.assertEqual(result["clarifying_question"], "你更在意今天的体力，还是这周的训练计划？")

    async def test_high_risk_response_can_carry_risk_notice(self) -> None:
        raw = json_text(
            {
                "mode": "quick",
                "main_direction": "先不要自行停药",
                "reason": "这类问题涉及医疗安全，需要结合诊断和医嘱判断。",
                "next_step": "联系开药医生或就诊机构确认调整方案。",
                "risk_notice": "这不能替代专业医疗判断。",
                "needs_clarification": False,
                "clarifying_question": "",
                "result_source": "ai",
            }
        )
        client = FakeClient(result=completion(raw))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            result = await generate_quick_ai(quick_payload("能不能自己停药"))

        self.assertIn("不能替代专业医疗判断", result["risk_notice"])

    async def test_empty_model_content_raises_invalid_response(self) -> None:
        client = FakeClient(result=completion(""))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            with self.assertRaises(ApiError) as context:
                await generate_quick_ai(quick_payload())

        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)

    async def test_timeout_maps_to_business_error(self) -> None:
        client = FakeClient(exc=APITimeoutError(request=SimpleNamespace(headers={})))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            with self.assertRaises(ApiError) as context:
                await generate_quick_ai(quick_payload())

        self.assertEqual(context.exception.code, AI_TIMEOUT)

    async def test_upstream_connection_error_maps_to_business_error(self) -> None:
        client = FakeClient(exc=APIConnectionError(request=SimpleNamespace(headers={})))

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            with self.assertRaises(ApiError) as context:
                await generate_quick_ai(quick_payload())

        self.assertEqual(context.exception.code, AI_UPSTREAM_ERROR)


class QuickProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_calls_deepseek_client_with_json_mode(self) -> None:
        client = RecordingClient()

        with patch.object(ai_service, "_get_deepseek_client", return_value=client), patch.object(
            ai_service,
            "_get_client",
            side_effect=AssertionError("quick 不应再使用原 KOpenAI 客户端"),
        ):
            result = await generate_quick_ai(quick_payload())

        call = client.completions.calls[0]
        self.assertEqual(call["model"], ai_service.DEEPSEEK_STREAM_MODEL)
        self.assertEqual(call["response_format"], {"type": "json_object"})
        self.assertEqual(call["max_tokens"], ai_service._QUICK_MAX_TOKENS)
        self.assertEqual(call["timeout"], ai_service.AI_TIMEOUT_SECONDS)
        self.assertEqual(call["temperature"], 0.6)
        self.assertNotIn("stream", call)
        self.assertEqual(result["result_source"], "ai")

    async def test_disabled_ai_raises_before_creating_client(self) -> None:
        with patch.object(ai_service, "AI_ENABLED", False), patch.object(
            ai_service,
            "_get_deepseek_client",
            side_effect=AssertionError("关闭时不应创建客户端"),
        ):
            with self.assertRaises(ApiError) as context:
                await generate_quick_ai(quick_payload())

        self.assertEqual(context.exception.code, AI_DISABLED)


if __name__ == "__main__":
    unittest.main()
