"""阶段 4.1：深度思考 AI 上下文与流式输出的离线自动化测试。

运行方式（在 backend 目录）：
    python -m unittest discover -s tests -p "test_*.py" -v

约束：
- 只测试消息构造、历史裁剪、SSE 序列化和错误映射；
- 不创建模型客户端、不连接网络、不调用真实 AI；
- 不读取或打印 .env 中的密钥。
"""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from openai import APITimeoutError

from app.core.errors import AI_DISABLED, AI_INVALID_RESPONSE, AI_TIMEOUT, ApiError
from app.schemas.ai import AIMessage, DeepAIRequest
from app.services import ai as ai_service
from app.services.ai import (
    _build_messages,
    _reply_history,
    _summary_history,
    generate_deep_ai,
    iter_sse,
    open_deep_stream,
)


def message(role: str, content: str) -> AIMessage:
    return AIMessage(role=role, content=content)


def reply_payload(messages: list[AIMessage], question: str = "原始问题") -> DeepAIRequest:
    return DeepAIRequest(intent="reply", question=question, messages=messages, stream=True)


def history_total(history: list[dict[str, str]]) -> int:
    return sum(len(item["content"]) for item in history)


def history_roles(history: list[dict[str, str]]) -> list[str]:
    return [item["role"] for item in history]


class ReplyHistoryTrimmingTests(unittest.TestCase):
    def test_keeps_all_messages_when_fewer_than_limit(self) -> None:
        messages = [
            message("user", "问题一"),
            message("assistant", "回答一"),
            message("user", "当前问题"),
        ]

        history = _reply_history(reply_payload(messages))

        self.assertEqual(len(history), 3)
        self.assertEqual(history_roles(history), ["user", "assistant", "user"])
        self.assertEqual(history[-1]["content"], "当前问题")

    def test_keeps_only_latest_ten_messages_in_time_order(self) -> None:
        messages = [
            message("user" if index % 2 == 0 else "assistant", f"m{index}-" + "x" * 20)
            for index in range(15)
        ]

        history = _reply_history(reply_payload(messages))
        ids = [item["content"].split("-")[0] for item in history]

        self.assertEqual(len(history), 10)
        self.assertEqual(ids, [f"m{index}" for index in range(5, 15)])
        self.assertEqual(history[-1]["content"], messages[-1].content)
        self.assertEqual(history[-1]["role"], "user")

    def test_drops_oldest_whole_messages_when_over_budget(self) -> None:
        messages = [
            message("user" if index % 2 == 0 else "assistant", "字" * 400)
            for index in range(10)
        ]

        history = _reply_history(reply_payload(messages))

        self.assertEqual(len(history), 6)
        self.assertLessEqual(history_total(history), 2500)
        self.assertEqual(history_total(history), 2400)
        self.assertTrue(all(len(item["content"]) == 400 for item in history))
        self.assertEqual(history[-1]["content"], "字" * 400)

    def test_does_not_truncate_non_latest_long_message(self) -> None:
        messages = [
            message("user", "长" * 1500),
            message("assistant", "短" * 50),
            message("user", "中" * 50),
            message("user", "当前问题"),
        ]

        history = _reply_history(reply_payload(messages))

        self.assertEqual(len(history), 4)
        self.assertEqual(len(history[0]["content"]), 1500)
        self.assertFalse(history[0]["content"].endswith("…"))
        self.assertEqual(history[-1]["content"], "当前问题")
        self.assertEqual(history_total(history), 1500 + 50 + 50 + len("当前问题"))

    def test_drops_over_budget_long_history_without_truncation(self) -> None:
        messages = [
            message("assistant", "早" * 100),
            message("user", "长" * 3000),
            message("user", "当前问题"),
        ]

        history = _reply_history(reply_payload(messages))

        self.assertEqual(history, [{"role": "user", "content": "当前问题"}])

    def test_latest_question_over_budget_is_kept_complete(self) -> None:
        messages = [
            message("assistant", "过" * 100),
            message("user", "往" * 100),
            message("user", "当" * 3000),
        ]

        history = _reply_history(reply_payload(messages))

        self.assertEqual(len(history), 1)
        self.assertEqual(len(history[0]["content"]), 3000)
        self.assertEqual(history_total(history), 3000)

    def test_does_not_mutate_original_messages(self) -> None:
        messages = [
            message("user", "原始问题一"),
            message("assistant", "原始回答"),
            message("user", "当前问题"),
        ]
        original = [(item.role, item.content) for item in messages]

        _reply_history(reply_payload(messages))

        self.assertEqual([(item.role, item.content) for item in messages], original)


class BuildMessagesTests(unittest.TestCase):
    def test_reply_history_keeps_roles_and_excludes_system_from_budget(self) -> None:
        messages = [
            message("user", "u" * 500),
            message("assistant", "a" * 500),
            message("user", "current"),
        ]
        payload = reply_payload(messages)
        history = _reply_history(payload)
        built = _build_messages(payload)

        self.assertEqual(history_roles(history), ["user", "assistant", "user"])
        self.assertEqual(history_total(history), 1007)
        self.assertEqual(built[0]["role"], "system")
        self.assertEqual(len(built), 4)
        self.assertNotIn("用户的原始问题", history[0]["content"])

    def test_opening_carries_no_history(self) -> None:
        payload = DeepAIRequest(
            intent="opening",
            question="原始问题",
            messages=[message("user", "x" * 100)],
            stream=True,
        )

        built = _build_messages(payload)

        self.assertEqual(len(built), 1)
        self.assertEqual(built[0]["role"], "system")

    def test_summary_uses_independent_trimming_rule(self) -> None:
        payload = DeepAIRequest(
            intent="summary",
            question="原始问题",
            messages=[message("user", "y" * 1500)],
            stream=False,
        )

        history = _summary_history(payload)
        built = _build_messages(payload)

        self.assertEqual(len(history[-1]["content"]), 1201)
        self.assertTrue(history[-1]["content"].endswith("…"))
        self.assertEqual(built[0]["role"], "system")
        self.assertEqual(len(built), 2)


class StreamingOutputTests(unittest.IsolatedAsyncioTestCase):
    async def test_iter_sse_emits_deltas_and_done(self) -> None:
        async def fake_stream():
            yield SimpleNamespace(
                choices=[SimpleNamespace(delta=SimpleNamespace(content="你"))]
            )
            yield SimpleNamespace(
                choices=[SimpleNamespace(delta=SimpleNamespace(content="好"))]
            )
            yield SimpleNamespace(choices=[])

        events = [event async for event in iter_sse(fake_stream(), "reply")]

        self.assertEqual(
            events,
            [
                'data: {"delta": "你"}\n\n',
                'data: {"delta": "好"}\n\n',
                "data: [DONE]\n\n",
            ],
        )

    async def test_iter_sse_maps_stream_exception_to_error_event(self) -> None:
        class BrokenStream:
            def __aiter__(self) -> "BrokenStream":
                return self

            async def __anext__(self) -> None:
                raise RuntimeError("upstream interrupted")

        events = [event async for event in iter_sse(BrokenStream(), "reply")]

        self.assertEqual(len(events), 1)
        self.assertIn('"error"', events[0])
        self.assertIn("AI 输出中断，请重试", events[0])


class FakeCompletions:
    def __init__(self, completion: object | None = None, exc: Exception | None = None) -> None:
        self.completion = completion
        self.exc = exc

    async def create(self, **_kwargs: object) -> object:
        if self.exc is not None:
            raise self.exc
        assert self.completion is not None
        return self.completion


class FakeClient:
    def __init__(self, completion: object | None = None, exc: Exception | None = None) -> None:
        self.chat = SimpleNamespace(completions=FakeCompletions(completion=completion, exc=exc))


class GenerateDeepAIErrorTests(unittest.IsolatedAsyncioTestCase):
    def _completion(self, content: str) -> SimpleNamespace:
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )

    async def test_returns_content_for_valid_reply(self) -> None:
        client = FakeClient(completion=self._completion("这是一轮回复"))
        payload = reply_payload([message("user", "当前问题")])

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            result = await generate_deep_ai(payload)

        self.assertEqual(result, {"content": "这是一轮回复"})

    async def test_empty_model_content_raises_invalid_response(self) -> None:
        client = FakeClient(completion=self._completion(""))
        payload = reply_payload([message("user", "当前问题")])

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            with self.assertRaises(ApiError) as context:
                await generate_deep_ai(payload)

        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)

    async def test_timeout_maps_to_business_error(self) -> None:
        client = FakeClient(exc=APITimeoutError(request=SimpleNamespace(headers={})))
        payload = reply_payload([message("user", "当前问题")])

        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            with self.assertRaises(ApiError) as context:
                await generate_deep_ai(payload)

        self.assertEqual(context.exception.code, AI_TIMEOUT)


class RecordingCompletions:
    """记录调用参数，用于断言 provider、JSON 模式与超时。"""

    def __init__(self, content: str, finish_reason: str | None = "stop") -> None:
        self.content = content
        self.finish_reason = finish_reason
        self.calls: list[dict[str, object]] = []

    async def create(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=self.content),
                    finish_reason=self.finish_reason,
                )
            ]
        )


class RecordingClient:
    def __init__(self, content: str, finish_reason: str | None = "stop") -> None:
        self.completions = RecordingCompletions(content, finish_reason)
        self.chat = SimpleNamespace(completions=self.completions)


SUMMARY_JSON = json.dumps(
    {
        "tendency": "倾向于继续留在现岗位观察三个月",
        "reasons": ["现岗位仍有可积累的项目", "换岗成本尚未算清"],
        "uncertainties": ["下家是否真的更好", "团队调整后的实际变化"],
        "next_steps": ["列出三个最在意的条件并逐项核对"],
        "staged_plan": None,
    },
    ensure_ascii=False,
)


class GenerateDeepAIProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_summary_uses_json_mode(self) -> None:
        client = RecordingClient(SUMMARY_JSON)
        payload = DeepAIRequest(
            intent="summary",
            question="原始问题",
            messages=[message("user", "当前问题")],
            stream=False,
        )

        with patch.object(ai_service, "_get_deepseek_client", return_value=client), patch.object(
            ai_service,
            "_get_client",
            side_effect=AssertionError("deep 不应再使用原 KOpenAI 客户端"),
        ):
            result = await generate_deep_ai(payload)

        call = client.completions.calls[0]
        self.assertEqual(call["model"], ai_service.DEEPSEEK_STREAM_MODEL)
        self.assertEqual(call["response_format"], {"type": "json_object"})
        self.assertEqual(call["timeout"], ai_service.AI_TIMEOUT_SECONDS)
        self.assertEqual(call["max_tokens"], ai_service._SUMMARY_MAX_TOKENS)
        self.assertEqual(call["temperature"], 0.3)
        self.assertIn("tendency", result["summary"])

    async def test_reply_keeps_natural_language(self) -> None:
        client = RecordingClient("这是一轮回复")
        payload = reply_payload([message("user", "当前问题")])

        with patch.object(ai_service, "_get_deepseek_client", return_value=client), patch.object(
            ai_service,
            "_get_client",
            side_effect=AssertionError("deep 不应再使用原 KOpenAI 客户端"),
        ):
            result = await generate_deep_ai(payload)

        call = client.completions.calls[0]
        self.assertEqual(call["model"], ai_service.DEEPSEEK_STREAM_MODEL)
        self.assertNotIn("response_format", call)
        self.assertEqual(call["max_tokens"], ai_service.AI_MAX_TOKENS)
        self.assertEqual(call["temperature"], 0.6)
        self.assertEqual(result, {"content": "这是一轮回复"})

    async def test_disabled_ai_raises_before_creating_client(self) -> None:
        with patch.object(ai_service, "AI_ENABLED", False), patch.object(
            ai_service,
            "_get_deepseek_client",
            side_effect=AssertionError("关闭时不应创建客户端"),
        ):
            with self.assertRaises(ApiError) as context:
                await generate_deep_ai(reply_payload([message("user", "当前问题")]))

        self.assertEqual(context.exception.code, AI_DISABLED)


class SummaryParseTests(unittest.IsolatedAsyncioTestCase):
    """总结解析：覆盖截断、空数组、类型错误等真实失败形态。"""

    def _payload(self) -> DeepAIRequest:
        return DeepAIRequest(
            intent="summary",
            question="原始问题",
            messages=[message("user", "当前问题")],
            stream=False,
        )

    async def _generate(self, content: str, finish_reason: str | None = "stop") -> dict:
        client = RecordingClient(content, finish_reason)
        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            return await generate_deep_ai(self._payload())

    async def test_plain_json_is_parsed(self) -> None:
        result = await self._generate(SUMMARY_JSON)

        self.assertEqual(result["summary"]["tendency"], "倾向于继续留在现岗位观察三个月")
        self.assertEqual(len(result["summary"]["reasons"]), 2)
        self.assertIsNone(result["summary"]["staged_plan"])

    async def test_markdown_fenced_json_is_accepted(self) -> None:
        content = f"根据对话总结如下：\n```json\n{SUMMARY_JSON}\n```\n以上仅供参考。"
        result = await self._generate(content)

        self.assertIn("tendency", result["summary"])

    async def test_truncated_json_raises_invalid_response(self) -> None:
        truncated = SUMMARY_JSON[: len(SUMMARY_JSON) // 2]

        with self.assertRaises(ApiError) as context:
            await self._generate(truncated)

        self.assertEqual(context.exception.status_code, 502)
        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)
        self.assertIn("格式不正确", context.exception.message)

    async def test_finish_reason_length_reports_truncation(self) -> None:
        with self.assertRaises(ApiError) as context:
            await self._generate(SUMMARY_JSON[: len(SUMMARY_JSON) // 2], "length")

        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)
        self.assertIn("截断", context.exception.message)
        self.assertNotIn("格式不正确", context.exception.message)

    async def test_empty_uncertainties_is_accepted(self) -> None:
        content = json.dumps(
            {
                "tendency": "倾向于先留在现岗位",
                "reasons": ["暂时没有更好的选择"],
                "uncertainties": [],
                "next_steps": ["三个月后重新评估"],
                "staged_plan": None,
            },
            ensure_ascii=False,
        )
        result = await self._generate(content)

        self.assertEqual(result["summary"]["uncertainties"], [])

    async def test_reasons_wrong_type_raises_invalid_response(self) -> None:
        content = json.dumps(
            {
                "tendency": "倾向于先留在现岗位",
                "reasons": "暂时没有更好的选择",
                "uncertainties": [],
                "next_steps": ["三个月后重新评估"],
                "staged_plan": None,
            },
            ensure_ascii=False,
        )

        with self.assertRaises(ApiError) as context:
            await self._generate(content)

        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)

    async def test_structured_list_item_raises_invalid_response(self) -> None:
        content = json.dumps(
            {
                "tendency": "倾向于先留在现岗位",
                "reasons": [{"text": "对象元素"}],
                "uncertainties": [],
                "next_steps": ["三个月后重新评估"],
                "staged_plan": None,
            },
            ensure_ascii=False,
        )

        with self.assertRaises(ApiError) as context:
            await self._generate(content)

        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)

    async def test_missing_tendency_raises_invalid_response(self) -> None:
        content = json.dumps(
            {
                "倾向": "倾向于先留在现岗位",
                "reasons": ["暂时没有更好的选择"],
                "uncertainties": [],
                "next_steps": ["三个月后重新评估"],
            },
            ensure_ascii=False,
        )

        with self.assertRaises(ApiError) as context:
            await self._generate(content)

        self.assertEqual(context.exception.code, AI_INVALID_RESPONSE)

    async def test_summary_uses_dedicated_max_tokens(self) -> None:
        client = RecordingClient(SUMMARY_JSON)
        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            await generate_deep_ai(self._payload())

        call = client.completions.calls[0]
        self.assertEqual(call["max_tokens"], ai_service._SUMMARY_MAX_TOKENS)
        self.assertEqual(ai_service._SUMMARY_MAX_TOKENS, 1600)
        self.assertEqual(call["response_format"], {"type": "json_object"})

    async def test_reply_keeps_original_max_tokens(self) -> None:
        client = RecordingClient("这是一轮回复")
        with patch.object(ai_service, "_get_deepseek_client", return_value=client):
            await generate_deep_ai(reply_payload([message("user", "当前问题")]))

        call = client.completions.calls[0]
        self.assertEqual(call["max_tokens"], ai_service.AI_MAX_TOKENS)
        self.assertNotIn("response_format", call)


class OpenDeepStreamProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_stream_uses_deepseek_without_json_mode(self) -> None:
        client = RecordingClient("")

        with patch.object(ai_service, "_get_deepseek_client", return_value=client), patch.object(
            ai_service,
            "_get_client",
            side_effect=AssertionError("deep 流式不应再使用原 KOpenAI 客户端"),
        ):
            stream = await open_deep_stream(reply_payload([message("user", "当前问题")]))

        call = client.completions.calls[0]
        self.assertEqual(call["model"], ai_service.DEEPSEEK_STREAM_MODEL)
        self.assertTrue(call["stream"])
        self.assertNotIn("response_format", call)
        self.assertEqual(call["timeout"], ai_service.AI_TIMEOUT_SECONDS)
        self.assertEqual(call["max_tokens"], ai_service.AI_MAX_TOKENS)
        self.assertIsNotNone(stream)

    async def test_stream_disabled_ai_raises_before_creating_client(self) -> None:
        with patch.object(ai_service, "AI_ENABLED", False), patch.object(
            ai_service,
            "_get_deepseek_client",
            side_effect=AssertionError("关闭时不应创建客户端"),
        ):
            with self.assertRaises(ApiError) as context:
                await open_deep_stream(reply_payload([message("user", "当前问题")]))

        self.assertEqual(context.exception.code, AI_DISABLED)


if __name__ == "__main__":
    unittest.main()
