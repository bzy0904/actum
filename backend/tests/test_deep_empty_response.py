import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.api.deps import require_login
from app.core.config import CORS_ALLOWED_ORIGINS
from app.core.errors import AI_INVALID_RESPONSE, ApiError
from app.main import app
from app.schemas.ai import DeepAIRequest
from app.services import ai


EMPTY_MESSAGE = "AI 未返回有效内容，请稍后重试。"
FORMAT_MESSAGE = "AI 返回的内容格式不正确，请稍后重试"
SUMMARY = {
    "tendency": "先试行",
    "reasons": ["成本可控"],
    "uncertainties": [],
    "next_steps": ["尝试一天"],
    "staged_plan": None,
}


def completion(content=None, *, finish_reason="stop", refusal=None, tool_calls=None):
    return SimpleNamespace(
        model="test-model",
        choices=[SimpleNamespace(
            finish_reason=finish_reason,
            message=SimpleNamespace(
                content=content, refusal=refusal, tool_calls=tool_calls,
            ),
        )],
        usage=SimpleNamespace(prompt_tokens=355, completion_tokens=28),
    )


class DeepEmptyResponseTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.payload = DeepAIRequest(
            intent="summary", question="private-user-question",
            messages=[{"role": "user", "content": "private-user-history"}],
        )
        self.create = AsyncMock()
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
            create=self.create,
        )))
        for guard in (
            patch.object(ai, "AI_ENABLED", True),
            patch.object(ai, "_get_deepseek_client", return_value=client),
            patch("pymysql.connect", side_effect=AssertionError("No real database")),
        ):
            guard.start()
            self.addCleanup(guard.stop)

    async def assert_empty(self, result):
        self.create.return_value = result
        with self.assertLogs("shinian.ai", level="WARNING") as captured:
            with self.assertRaises(ApiError) as raised:
                await ai.generate_deep_ai(self.payload, request_id="test-request-123")
        self.assertEqual(raised.exception.status_code, 502)
        self.assertEqual(raised.exception.code, AI_INVALID_RESPONSE)
        self.assertEqual(raised.exception.message, EMPTY_MESSAGE)
        self.create.assert_awaited_once()
        return "\n".join(captured.output)

    async def test_none_content(self):
        log = await self.assert_empty(completion(None))
        self.assertIn("content_type=NoneType raw_chars=0 stripped_chars=0", log)

    async def test_empty_string_content(self):
        log = await self.assert_empty(completion(""))
        self.assertIn("content_type=str raw_chars=0 stripped_chars=0", log)

    async def test_whitespace_content(self):
        log = await self.assert_empty(completion(" \t\n\u3000"))
        self.assertIn("raw_chars=4 stripped_chars=0", log)

    async def test_empty_choices(self):
        log = await self.assert_empty(SimpleNamespace(choices=[]))
        self.assertIn("choices=0", log)
        self.assertIn("model=- finish_reason=-", log)

    async def test_stop_with_nonzero_usage_is_not_success(self):
        log = await self.assert_empty(completion("", finish_reason="stop"))
        self.assertIn("finish_reason=stop", log)

    async def test_empty_length_is_reported_as_empty(self):
        await self.assert_empty(completion(None, finish_reason="length"))

    async def test_metadata_contains_request_and_returned_model(self):
        log = await self.assert_empty(completion(""))
        self.assertIn("feature=deep intent=summary request_id=test-request-123", log)
        self.assertIn("model=test-model", log)
        self.assertIn("has_refusal=False has_tool_calls=False choices=1", log)
        self.assertNotIn("http_status=200", log)

    async def test_missing_optional_metadata(self):
        result = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=None),
        )])
        log = await self.assert_empty(result)
        self.assertIn("model=- finish_reason=-", log)

    async def test_refusal_is_not_summary(self):
        log = await self.assert_empty(completion(None, refusal="private-refusal"))
        self.assertIn("has_refusal=True", log)
        self.assertNotIn("private-refusal", log)

    async def test_tool_calls_are_not_summary(self):
        log = await self.assert_empty(completion(None, tool_calls=[{
            "function": {"name": "private-tool", "arguments": "private-arguments"},
        }]))
        self.assertIn("has_tool_calls=True", log)
        self.assertNotIn("private-tool", log)
        self.assertNotIn("private-arguments", log)

    async def test_log_does_not_leak_secrets_or_conversation(self):
        result = completion(None, refusal="private-refusal", tool_calls=["private-tool"])
        result.headers = {"Authorization": "Bearer private-token", "Cookie": "private-cookie"}
        result.model = "test-secret-api-key"
        result.choices[0].finish_reason = "test-secret-deepseek-key"
        with (
            patch.object(ai, "AI_API_KEY", "test-secret-api-key"),
            patch.object(ai, "DEEPSEEK_API_KEY", "test-secret-deepseek-key"),
        ):
            log = await self.assert_empty(result)
        for private_value in (
            "test-secret-api-key", "test-secret-deepseek-key", "private-token",
            "private-cookie", "private-user-question", "private-user-history",
            "private-refusal", "private-tool", "Authorization", "Cookie",
        ):
            self.assertNotIn(private_value, log)
        self.assertIn("model=[redacted] finish_reason=[redacted]", log)

    async def test_untrusted_metadata_cannot_inject_logs(self):
        result = completion(None, finish_reason="stop\nprivate-injected-line")
        result.model = "model\nprivate-model-text"
        log = await self.assert_empty(result)
        self.assertNotIn("private-injected-line", log)
        self.assertNotIn("private-model-text", log)

    async def test_summary_parse_failure_redacts_keys_and_finish_reason(self):
        result = completion(
            json.dumps({
                **SUMMARY,
                "tendency": None,
                "private-secret-key": "private-secret-value",
            }),
            finish_reason="stop\nprivate-injected-line",
        )
        self.create.return_value = result
        with self.assertLogs("shinian.ai", level="WARNING") as captured:
            with self.assertRaises(ApiError) as raised:
                await ai.generate_deep_ai(self.payload)
        log = "\n".join(captured.output)
        self.assertEqual(raised.exception.code, AI_INVALID_RESPONSE)
        self.assertIn("reason=tendency_invalid finish_reason=[redacted]", log)
        self.assertNotIn("keys=", log)
        for private_value in (
            "private-secret-key",
            "private-secret-value",
            "private-injected-line",
            "private-user-question",
            "private-user-history",
        ):
            self.assertNotIn(private_value, log)

    async def test_invalid_json_keeps_original_error(self):
        self.create.return_value = completion('{"tendency": invalid}')
        with self.assertRaises(ApiError) as raised:
            await ai.generate_deep_ai(self.payload)
        self.assertEqual(raised.exception.message, FORMAT_MESSAGE)
        self.assertEqual(raised.exception.status_code, 502)
        self.assertEqual(raised.exception.code, AI_INVALID_RESPONSE)

    async def test_invalid_summary_fields_keep_original_error(self):
        for invalid in ({**SUMMARY, "reasons": {}}, {**SUMMARY, "tendency": None}):
            with self.subTest(invalid=invalid):
                self.create.return_value = completion(json.dumps(invalid))
                with self.assertRaises(ApiError) as raised:
                    await ai.generate_deep_ai(self.payload)
                self.assertEqual(raised.exception.message, FORMAT_MESSAGE)
                self.assertEqual(raised.exception.code, AI_INVALID_RESPONSE)
                self.assertEqual(raised.exception.status_code, 502)

    async def test_nonempty_truncation_keeps_original_error(self):
        self.create.return_value = completion('{"tendency":', finish_reason="length")
        with self.assertRaises(ApiError) as raised:
            await ai.generate_deep_ai(self.payload)
        self.assertIn("截断", raised.exception.message)

    async def test_valid_summary_and_request_parameters_unchanged(self):
        self.create.return_value = completion(json.dumps(SUMMARY))
        result = await ai.generate_deep_ai(self.payload, request_id="test-request-123")
        self.assertEqual(result, {"summary": SUMMARY})
        self.create.assert_awaited_once()
        parameters = self.create.call_args.kwargs
        self.assertEqual(parameters["model"], ai.DEEPSEEK_STREAM_MODEL)
        self.assertEqual(parameters["timeout"], ai.AI_TIMEOUT_SECONDS)
        self.assertEqual(parameters["max_tokens"], ai._SUMMARY_MAX_TOKENS)
        self.assertEqual(parameters["response_format"], {"type": "json_object"})
        self.assertNotIn("request_id", parameters)

    async def test_empty_reply_behavior_unchanged(self):
        self.create.return_value = completion(None)
        with self.assertRaises(ApiError) as raised:
            await ai.generate_deep_ai(DeepAIRequest(intent="reply", question="test"))
        self.assertEqual(raised.exception.message, FORMAT_MESSAGE)


class DeepEmptyResponseRouteTests(unittest.TestCase):
    def test_request_id_and_compatible_error_response(self):
        create = AsyncMock(return_value=completion(None))
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        with (
            patch.dict(app.dependency_overrides, {require_login: lambda: None}),
            patch.object(ai, "AI_ENABLED", True),
            patch.object(ai, "_get_deepseek_client", return_value=client),
            patch("pymysql.connect", side_effect=AssertionError("No real database")),
            self.assertLogs("shinian.ai", level="WARNING") as captured,
            TestClient(app) as http_client,
        ):
            response = http_client.post("/api/v1/ai/deep/reply", json={
                "intent": "summary", "question": "private-route-question",
            }, headers={"Origin": CORS_ALLOWED_ORIGINS[0], "X-Request-ID": "summary-request-123"})
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["error"]["code"], AI_INVALID_RESPONSE)
        self.assertEqual(response.json()["error"]["message"], EMPTY_MESSAGE)
        self.assertEqual(response.json()["request_id"], "summary-request-123")
        self.assertEqual(response.headers["X-Request-ID"], "summary-request-123")
        self.assertIn("request_id=summary-request-123", "\n".join(captured.output))
        self.assertNotIn("private-route-question", "\n".join(captured.output))
        create.assert_awaited_once()
