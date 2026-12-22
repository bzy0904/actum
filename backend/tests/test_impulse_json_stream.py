"""Impulse 增量 JSON 解析器的离线测试（不联网、不调用真实模型）。"""

from __future__ import annotations

import json
import random
import unittest

from app.services.impulse_json_stream import (
    ImpulseJsonStreamParser,
    InvalidJsonError,
    MissingControlFieldError,
    ResourceLimitError,
    SectionValidationError,
    TruncatedJsonError,
)


def normal_payload() -> dict[str, object]:
    return {
        "acknowledgement": "能理解你现在的纠结，先把不确定的部分摊开看。",
        "motive_summary": "你既想改变现状，也担心一年投入没有回报。",
        "motives": [
            {"statement": "你可能希望尽快结束反复权衡的状态。", "basis": "你提到担心最终结果。"},
            {"statement": "也许你更在意机会成本。", "basis": "描述里出现了「一年」这个时间尺度。"},
        ],
        "costs": [
            {
                "key": "time",
                "label": "时间成本",
                "status": "unknown",
                "detail": None,
                "to_verify": "需要投入多少个月、每天多少小时。",
            },
            {
                "key": "economic",
                "label": "经济成本",
                "status": "known",
                "detail": "备考期间的资料与培训支出需要提前估算。",
                "to_verify": None,
            },
        ],
        "unknowns": ["目标院校与专业的报录比", "如果失败是否有备选路径"],
        "alternatives": [
            {
                "title": "先做两周的小规模尝试",
                "description": "按考研作息试运行两周，记录真实投入感。",
                "validation_signal": "两周后是否仍愿意维持同样的强度。",
            }
        ],
        "cooling_period": {
            "suggested_days": 7,
            "rationale": "一年周期的决定值得先验证投入感。",
            "during_period": ["整理目标院校信息", "记录每天有效学习时长"],
            "revisit_conditions": ["两周尝试后仍然目标清晰"],
        },
        "needs_clarification": False,
        "clarifying_question": None,
        "risk_notice": None,
    }


def clarification_payload() -> dict[str, object]:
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
        "clarifying_question": "你目前的基础和目标院校大概是什么情况？",
        "risk_notice": None,
    }


def dump(payload: dict[str, object]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def run(parser: ImpulseJsonStreamParser, chunks: list[str]) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    for chunk in chunks:
        events.extend(parser.feed(chunk))
    events.extend(parser.finish())
    return events


def split_every(text: str, size: int) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)] or [""]


def deltas_by_key(events: list[dict[str, object]]) -> dict[tuple[object, object, object], str]:
    merged: dict[tuple[object, object, object], str] = {}
    for event in events:
        if event.get("type") != "section_delta":
            continue
        key = (event.get("section"), event.get("index"), event.get("field"))
        merged[key] = merged.get(key, "") + str(event.get("delta", ""))
    return merged


class ImpulseJsonStreamBasicTests(unittest.TestCase):
    def test_single_feed_complete_document(self) -> None:
        payload = normal_payload()
        parser = ImpulseJsonStreamParser()

        events = run(parser, [dump(payload)])

        self.assertFalse(parser.mode)
        self.assertTrue(parser.root_closed)
        self.assertTrue(parser.analysis_ready)
        ready = [event for event in events if event["type"] == "analysis_ready"]
        self.assertEqual(len(ready), 1)
        self.assertEqual(ready[0]["data"], payload)
        sections = [
            event["section"] for event in events if event["type"] == "section_complete"
        ]
        for section in ("acknowledgement", "motive_summary", "motives", "costs", "alternatives", "unknowns", "cooling_period"):
            self.assertIn(section, sections)

    def test_char_by_char_matches_json(self) -> None:
        payload = normal_payload()
        parser = ImpulseJsonStreamParser()

        events = run(parser, list(dump(payload)))

        merged = deltas_by_key(events)
        self.assertEqual(merged[("acknowledgement", None, None)], payload["acknowledgement"])
        self.assertEqual(merged[("motive_summary", None, None)], payload["motive_summary"])
        self.assertEqual(merged[("motives", 0, "statement")], payload["motives"][0]["statement"])
        self.assertEqual(merged[("unknowns", 1, None)], payload["unknowns"][1])
        self.assertEqual(
            merged[("cooling_period", None, "rationale")],
            payload["cooling_period"]["rationale"],
        )

    def test_random_chunk_splits(self) -> None:
        payload = normal_payload()
        text = dump(payload)
        rng = random.Random(20261213)
        for _ in range(20):
            chunks: list[str] = []
            cursor = 0
            while cursor < len(text):
                size = rng.randint(1, 9)
                chunks.append(text[cursor : cursor + size])
                cursor += size
            parser = ImpulseJsonStreamParser()
            events = run(parser, chunks)
            ready = [event for event in events if event["type"] == "analysis_ready"]
            self.assertEqual(len(ready), 1)
            self.assertEqual(ready[0]["data"], payload)

    def test_chinese_split_across_chunks(self) -> None:
        # 特殊文本放在完整合法业务文档中，验证中文字符跨 chunk 仍能正确合并
        payload = normal_payload()
        payload["acknowledgement"] = "你好世界"
        text = dump(payload)
        chunks = [text[i : i + 1] for i in range(len(text))]

        parser = ImpulseJsonStreamParser()
        events = run(parser, chunks)

        merged = deltas_by_key(events)
        self.assertEqual(merged[("acknowledgement", None, None)], "你好世界")

    def test_escaped_quote_and_backslash(self) -> None:
        # 特殊文本放在完整合法业务文档中，验证转义引号 / 反斜杠跨 3 字符分块仍正确
        payload = normal_payload()
        payload["acknowledgement"] = '他说"再想想"，路径是 C:\\temp'
        parser = ImpulseJsonStreamParser()

        events = run(parser, split_every(dump(payload), 3))

        merged = deltas_by_key(events)
        self.assertEqual(merged[("acknowledgement", None, None)], payload["acknowledgement"])

    def test_unicode_escape_and_surrogate_pair(self) -> None:
        # ensure_ascii=True 生成 \uXXXX 转义（含代理对），验证逐字符分块下解码正确
        payload = normal_payload()
        payload["acknowledgement"] = "你好😀"
        text = json.dumps(payload, ensure_ascii=True)
        parser = ImpulseJsonStreamParser()

        events = run(parser, list(text))

        merged = deltas_by_key(events)
        self.assertEqual(merged[("acknowledgement", None, None)], "你好😀")

    def test_nested_object_and_array(self) -> None:
        payload = normal_payload()
        parser = ImpulseJsonStreamParser()

        events = run(parser, split_every(dump(payload), 5))

        merged = deltas_by_key(events)
        self.assertEqual(merged[("cooling_period", 0, "during_period")], "整理目标院校信息")
        self.assertEqual(merged[("cooling_period", 1, "during_period")], "记录每天有效学习时长")
        cooling = [
            event
            for event in events
            if event["type"] == "section_complete" and event["section"] == "cooling_period"
        ]
        self.assertEqual(len(cooling), 1)
        self.assertEqual(cooling[0]["data"], payload["cooling_period"])

    def test_field_order_variation(self) -> None:
        payload = normal_payload()
        reversed_payload = {
            "risk_notice": None,
            "clarifying_question": None,
            "needs_clarification": False,
            "cooling_period": payload["cooling_period"],
            "alternatives": payload["alternatives"],
            "unknowns": payload["unknowns"],
            "costs": payload["costs"],
            "motives": payload["motives"],
            "motive_summary": payload["motive_summary"],
            "acknowledgement": payload["acknowledgement"],
        }
        parser = ImpulseJsonStreamParser()

        events = run(parser, split_every(dump(reversed_payload), 4))

        ready = [event for event in events if event["type"] == "analysis_ready"]
        self.assertEqual(len(ready), 1)
        self.assertEqual(ready[0]["data"], reversed_payload)

    def test_json_like_text_inside_string(self) -> None:
        # JSON 形态文本作为字符串值不应被误解析为结构；放在完整合法文档中验证
        payload = normal_payload()
        payload["acknowledgement"] = '他看到的是 {"a": [1, 2]} 这样的片段'
        parser = ImpulseJsonStreamParser()

        events = run(parser, split_every(dump(payload), 2))

        merged = deltas_by_key(events)
        self.assertEqual(merged[("acknowledgement", None, None)], payload["acknowledgement"])

    def test_whitespace_only_chunks_ignored(self) -> None:
        payload = normal_payload()
        parser = ImpulseJsonStreamParser()

        self.assertEqual(parser.feed("   \n\t "), [])
        events = run(parser, [dump(payload), "\n\n  "])

        self.assertTrue(parser.analysis_ready)
        self.assertTrue(any(event["type"] == "analysis_ready" for event in events))


class ImpulseJsonStreamErrorTests(unittest.TestCase):
    def test_empty_document_is_truncated(self) -> None:
        parser = ImpulseJsonStreamParser()

        with self.assertRaises(TruncatedJsonError):
            parser.finish()

    def test_missing_closing_brace_is_truncated(self) -> None:
        text = dump(normal_payload())[:-1]
        parser = ImpulseJsonStreamParser()
        parser.feed(text)

        with self.assertRaises(TruncatedJsonError):
            parser.finish()

    def test_unterminated_string_is_truncated(self) -> None:
        text = '{"acknowledgement":"还没说完'
        parser = ImpulseJsonStreamParser()
        parser.feed(text)

        with self.assertRaises(TruncatedJsonError):
            parser.finish()

    def test_invalid_escape_is_invalid(self) -> None:
        parser = ImpulseJsonStreamParser()

        with self.assertRaises(InvalidJsonError):
            parser.feed('{"acknowledgement":"坏\\q转义","needs_clarification":false}')

    def test_truncated_array_element_has_no_complete(self) -> None:
        text = dump(normal_payload())
        cut = text.index("也许你更在意机会成本") + 5
        parser = ImpulseJsonStreamParser()

        events = parser.feed(text[:cut])

        completed = [event for event in events if event["type"] == "section_complete"]
        self.assertEqual(completed, [])
        with self.assertRaises(TruncatedJsonError):
            parser.finish()

    def test_missing_control_field(self) -> None:
        payload = normal_payload()
        payload.pop("needs_clarification")
        parser = ImpulseJsonStreamParser()

        with self.assertRaises(MissingControlFieldError):
            parser.feed(dump(payload))

    def test_cooling_incomplete_has_no_complete(self) -> None:
        text = dump(normal_payload())
        cut = text.index('"revisit_conditions"') + 10
        parser = ImpulseJsonStreamParser()

        events = parser.feed(text[:cut])

        self.assertFalse(
            any(
                event["type"] == "section_complete" and event["section"] == "cooling_period"
                for event in events
            )
        )
        with self.assertRaises(TruncatedJsonError):
            parser.finish()

    def test_element_validation_error(self) -> None:
        payload = normal_payload()
        payload["costs"] = [
            {
                "key": "time",
                "label": "时间成本",
                "status": "known",
                "detail": "需要投入一年",
                "to_verify": "不应同时出现",
            }
        ]
        parser = ImpulseJsonStreamParser()

        with self.assertRaises(SectionValidationError):
            parser.feed(dump(payload))


class ImpulseJsonStreamControlTests(unittest.TestCase):
    def test_clarification_mode_emits_no_formal_analysis(self) -> None:
        parser = ImpulseJsonStreamParser()

        events = run(parser, split_every(dump(clarification_payload()), 6))

        self.assertTrue(parser.mode)
        self.assertTrue(any(event["type"] == "mode" for event in events))
        self.assertEqual(
            [event["type"] for event in events if event["type"] == "section_complete"], []
        )
        clarification = [event for event in events if event["type"] == "clarification_required"]
        self.assertEqual(len(clarification), 1)
        self.assertEqual(
            clarification[0]["data"]["clarifying_question"],
            clarification_payload()["clarifying_question"],
        )
        self.assertFalse(parser.analysis_ready)

    def test_control_field_first_unlocks_formal_events(self) -> None:
        payload = normal_payload()
        ordered = {"needs_clarification": False}
        ordered.update(payload)
        parser = ImpulseJsonStreamParser()

        events = run(parser, split_every(dump(ordered), 7))

        mode_positions = [i for i, event in enumerate(events) if event["type"] == "mode"]
        self.assertEqual(len(mode_positions), 1)
        later = [event for event in events[mode_positions[0] :] if event["type"] == "section_complete"]
        self.assertTrue(later)
        self.assertTrue(all(event["provisional"] is False for event in later))

    def test_control_field_last_keeps_completions_provisional(self) -> None:
        parser = ImpulseJsonStreamParser()

        events = run(parser, split_every(dump(normal_payload()), 8))

        completions = [event for event in events if event["type"] == "section_complete"]
        self.assertTrue(completions)
        mode_index = next(i for i, event in enumerate(events) if event["type"] == "mode")
        before = [event for event in events[:mode_index] if event["type"] == "section_complete"]
        self.assertEqual(before, [])
        after = [event for event in events[mode_index:] if event["type"] == "section_complete"]
        self.assertTrue(all(event["provisional"] is False for event in after))


class ImpulseJsonStreamGateTests(unittest.TestCase):
    def test_section_complete_only_after_element_closes(self) -> None:
        text = dump(normal_payload())
        cut = text.index("也许你更在意") + 6
        parser = ImpulseJsonStreamParser()

        events = parser.feed(text[:cut])

        indexes = [
            event["index"]
            for event in events
            if event["type"] == "section_complete" and event["section"] == "motives"
        ]
        self.assertEqual(indexes, [])
        events.extend(parser.feed(text[cut:]))
        parser.finish()
        indexes = [
            event["index"]
            for event in events
            if event["type"] == "section_complete" and event["section"] == "motives"
        ]
        self.assertEqual(indexes, [0, 1])

    def test_cooling_complete_waits_for_full_object(self) -> None:
        text = dump(normal_payload())
        cut = text.index('"revisit_conditions"') + 5
        parser = ImpulseJsonStreamParser()

        events = parser.feed(text[:cut])

        self.assertFalse(
            any(
                event["type"] == "section_complete" and event["section"] == "cooling_period"
                for event in events
            )
        )
        events.extend(parser.feed(text[cut:]))
        parser.finish()
        self.assertTrue(
            any(
                event["type"] == "section_complete" and event["section"] == "cooling_period"
                for event in events
            )
        )

    def test_empty_object_root_is_missing_control(self) -> None:
        parser = ImpulseJsonStreamParser()

        with self.assertRaises(MissingControlFieldError):
            parser.feed("{}")

    def test_text_after_root_is_invalid(self) -> None:
        parser = ImpulseJsonStreamParser()
        parser.feed(dump(normal_payload()))

        with self.assertRaises(InvalidJsonError):
            parser.feed(" {}")


class ImpulseJsonStreamBusinessTests(unittest.TestCase):
    """完整 JSON → 解析器 → analysis_ready → 现有严格校验器。"""

    def test_stream_output_passes_existing_business_validation(self) -> None:
        from app.schemas.ai import ImpulseAIResult
        from app.services.ai import _IMPULSE_MOTIVES_NOTE, _parse_impulse

        payload = normal_payload()
        parser = ImpulseJsonStreamParser()

        events = run(parser, split_every(dump(payload), 11))

        ready = [event for event in events if event["type"] == "analysis_ready"]
        self.assertEqual(len(ready), 1)
        self.assertEqual(ready[0]["data"], payload)

        parsed = _parse_impulse(json.dumps(ready[0]["data"], ensure_ascii=False))

        self.assertEqual(parsed["mode"], "impulse")
        self.assertEqual(parsed["result_source"], "ai")
        self.assertEqual(parsed["motives_note"], _IMPULSE_MOTIVES_NOTE)
        self.assertEqual(parsed["acknowledgement"], payload["acknowledgement"])
        self.assertEqual([item["id"] for item in parsed["motives"]], ["m-1", "m-2"])
        self.assertEqual([item["id"] for item in parsed["alternatives"]], ["a-1"])
        self.assertEqual(parsed["cooling_period"], payload["cooling_period"])
        self.assertEqual(
            set(parsed.keys()),
            set(payload.keys()) | {"mode", "motives_note", "result_source"},
        )
        ImpulseAIResult.model_validate(parsed)

    def test_clarification_output_passes_existing_validation(self) -> None:
        from app.services.ai import _parse_impulse

        payload = clarification_payload()
        parser = ImpulseJsonStreamParser()

        events = run(parser, split_every(dump(payload), 9))

        mode = [event for event in events if event["type"] == "mode"]
        self.assertEqual(mode, [{"type": "mode", "needs_clarification": True}])
        clarification = [event for event in events if event["type"] == "clarification_required"]
        self.assertEqual(len(clarification), 1)

        parsed = _parse_impulse(json.dumps(parser.data, ensure_ascii=False))
        self.assertTrue(parsed["needs_clarification"])
        self.assertEqual(parsed["cooling_period"]["suggested_days"], 0)


class ImpulseJsonStreamDuplicateKeyTests(unittest.TestCase):
    def test_duplicate_top_level_key_is_invalid(self) -> None:
        text = '{"acknowledgement":"a","acknowledgement":"b","needs_clarification":false}'
        parser = ImpulseJsonStreamParser()

        with self.assertRaises(InvalidJsonError):
            parser.feed(text)

    def test_duplicate_nested_key_is_invalid(self) -> None:
        text = (
            '{"costs":[{"key":"time","label":"时间","status":"unknown","detail":null,'
            '"detail":"x","to_verify":"y"}],"needs_clarification":false}'
        )
        parser = ImpulseJsonStreamParser()

        with self.assertRaises(InvalidJsonError):
            parser.feed(text)

    def test_duplicate_key_detected_before_json_loads(self) -> None:
        parser = ImpulseJsonStreamParser()
        with self.assertRaises(InvalidJsonError):
            for char in '{"acknowledgement":"a","acknowledgement":"b"':
                parser.feed(char)
        self.assertFalse(parser.root_closed)


class ImpulseJsonStreamBoundaryTests(unittest.TestCase):
    def test_non_object_root_array(self) -> None:
        parser = ImpulseJsonStreamParser()

        with self.assertRaises(InvalidJsonError):
            parser.feed("[1, 2]")

    def test_non_object_root_string(self) -> None:
        parser = ImpulseJsonStreamParser()

        with self.assertRaises(InvalidJsonError):
            parser.feed('"text"')

    def test_non_object_root_number(self) -> None:
        parser = ImpulseJsonStreamParser()

        with self.assertRaises(InvalidJsonError):
            parser.feed("123")

    def test_exponent_number_is_accepted(self) -> None:
        # 指数字面量 1e3 放入完整合法文档的 cooling_period.suggested_days，
        # 验证标量读取器接受指数写法且整单校验通过
        payload = normal_payload()
        text = dump(payload).replace('"suggested_days": 7', '"suggested_days":1e3', 1)
        parser = ImpulseJsonStreamParser()

        events = run(parser, split_every(text, 3))

        ready = [event for event in events if event["type"] == "analysis_ready"]
        self.assertEqual(len(ready), 1)
        self.assertEqual(ready[0]["data"]["cooling_period"]["suggested_days"], 1000.0)

    def test_raw_control_character_is_invalid(self) -> None:
        parser = ImpulseJsonStreamParser()

        with self.assertRaises(InvalidJsonError):
            parser.feed('{"acknowledgement":"坏\x01字符","needs_clarification":false}')

    def test_whitespace_after_root_is_allowed(self) -> None:
        parser = ImpulseJsonStreamParser()
        parser.feed(dump(normal_payload()))

        self.assertEqual(parser.feed("\n\t  "), [])
        self.assertTrue(parser.root_closed)

    def test_multiple_nesting_levels_keep_state(self) -> None:
        text = (
            '{"acknowledgement":"x","extra":{"a":[{"b":[1,[2,3]]},'
            '{"c":{"d":[[4]]}}]},"needs_clarification":false}'
        )
        parser = ImpulseJsonStreamParser()

        events: list[dict[str, object]] = []
        # extra 不是业务字段，整单预校验会在根闭合时拒绝；此前的深层嵌套解析
        # 仍应保持状态正确、不为未知路径产生分节事件
        with self.assertRaises(SectionValidationError):
            for char in text:
                events.extend(parser.feed(char))

        self.assertFalse(
            any(event.get("section") == "extra" for event in events if "section" in event)
        )
        merged = deltas_by_key(events)
        self.assertEqual(merged, {("acknowledgement", None, None): "x"})
        self.assertFalse(any(event["type"] == "analysis_ready" for event in events))


class ImpulseJsonStreamHardeningTests(unittest.TestCase):
    """第三轮审查提出的四项加固：整单预校验、失败锁存、模式范围、资源限制。"""

    def test_whole_doc_validation_failure_emits_no_analysis_ready(self) -> None:
        # 元素级校验通过但跨字段业务规则不满足（motives 为空），
        # 整单预校验应在根闭合时拒绝，且不产生 analysis_ready
        payload = normal_payload()
        payload["motives"] = []
        parser = ImpulseJsonStreamParser()

        with self.assertRaises(SectionValidationError):
            parser.feed(dump(payload))

        self.assertFalse(parser.analysis_ready)
        self.assertTrue(parser.failed)

    def test_feed_failure_blocks_subsequent_feed(self) -> None:
        parser = ImpulseJsonStreamParser()
        with self.assertRaises(InvalidJsonError):
            parser.feed("[1, 2]")  # 非对象根，触发首次异常
        self.assertTrue(parser.failed)

        # 失败后再次 feed 不得继续解析或发射任何事件
        with self.assertRaises(InvalidJsonError):
            parser.feed(dump(normal_payload()))

    def test_finish_failure_blocks_subsequent_finish(self) -> None:
        parser = ImpulseJsonStreamParser()
        parser.feed(dump(normal_payload())[:-1])  # 截断，根未闭合
        with self.assertRaises(TruncatedJsonError):
            parser.finish()
        self.assertTrue(parser.failed)

        with self.assertRaises(InvalidJsonError):
            parser.finish()

    def test_nested_needs_clarification_does_not_trigger_mode(self) -> None:
        # 嵌套对象中的同名字段不得触发模式切换
        text = '{"acknowledgement":"x","extra":{"needs_clarification":false}}'
        parser = ImpulseJsonStreamParser()
        with self.assertRaises(MissingControlFieldError):
            parser.feed(text)
        self.assertIsNone(parser.mode)

    def test_root_needs_clarification_triggers_mode(self) -> None:
        payload = normal_payload()
        parser = ImpulseJsonStreamParser()
        events = run(parser, split_every(dump(payload), 7))
        self.assertIn({"type": "mode", "needs_clarification": False}, events)
        self.assertFalse(parser.mode)

    def test_nesting_depth_over_limit_rejected(self) -> None:
        depth = 65  # MAX_DEPTH = 64
        text = "{" + '"a":{' * (depth - 1) + "1" + "}" * depth
        parser = ImpulseJsonStreamParser()
        with self.assertRaises(ResourceLimitError):
            parser.feed(text)

    def test_string_over_limit_rejected(self) -> None:
        big = "x" * (32 * 1024 + 1)
        text = '{"acknowledgement":"' + big + '","needs_clarification":false}'
        parser = ImpulseJsonStreamParser()
        with self.assertRaises(ResourceLimitError):
            parser.feed(text)

    def test_input_over_limit_rejected(self) -> None:
        parser = ImpulseJsonStreamParser()
        with self.assertRaises(ResourceLimitError):
            parser.feed("{" + "x" * (1024 * 1024 + 1))

    def test_normal_payload_still_passes_parser_and_parse_impulse(self) -> None:
        from app.services.ai import _parse_impulse

        payload = normal_payload()
        parser = ImpulseJsonStreamParser()
        events = run(parser, split_every(dump(payload), 13))
        ready = [event for event in events if event["type"] == "analysis_ready"]
        self.assertEqual(len(ready), 1)

        parsed = _parse_impulse(json.dumps(ready[0]["data"], ensure_ascii=False))
        self.assertEqual(parsed["mode"], "impulse")
        self.assertEqual(parsed["acknowledgement"], payload["acknowledgement"])


if __name__ == "__main__":
    unittest.main()
