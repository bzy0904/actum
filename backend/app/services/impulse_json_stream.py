"""Impulse 流式响应的增量 JSON 解析器（离线、无网络、无业务接口）。

用途：
- 接收上游模型逐段返回的 JSON 文本增量；
- 增量识别顶层字段与数组元素，产出可作为临时展示的分节事件；
- 控制字段（needs_clarification）解析完成前，所有分节只标记为 provisional；
- 只有数组元素 / cooling_period 完整闭合且通过对应子模型校验后，才产出 section_complete；
- 最终完整结果仍由调用方交给 `_parse_impulse`，本模块不替代最终严格校验。

不依赖 Prompt 字段顺序：任何顺序都能解析；控制字段缺失或位置靠后都不影响结构解析，
只影响“何时允许进入正式分析态”。
"""

from __future__ import annotations

import json
from typing import Any

from app.schemas.ai import (
    ImpulseAlternativeOutput,
    ImpulseCoolingOutput,
    ImpulseCostOutput,
    ImpulseModelOutput,
    ImpulseMotiveOutput,
)

# 需要对外分节展示的分析字段
ANALYSIS_SECTIONS = frozenset(
    {"acknowledgement", "motive_summary", "motives", "costs", "alternatives", "unknowns", "cooling_period"}
)
# 以数组元素为最小完成单位的字段
ELEMENT_SECTIONS = frozenset({"motives", "costs", "alternatives", "unknowns"})
# 控制字段：决定本次是澄清还是正式分析
CONTROL_FIELDS = frozenset({"needs_clarification", "clarifying_question", "risk_notice"})

_ELEMENT_MODELS = {
    "motives": ImpulseMotiveOutput,
    "costs": ImpulseCostOutput,
    "alternatives": ImpulseAlternativeOutput,
}

_ESCAPES = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}

# 资源限制：防止异常 / 恶意输入耗尽资源；集中定义，方便后续调整
MAX_DEPTH = 64  # 对象 / 数组的最大嵌套层数
MAX_STRING_LENGTH = 32 * 1024  # 单个 JSON 字符串原始内容最大长度（字符数）
MAX_INPUT_LENGTH = 1024 * 1024  # 累计输入文本最大长度（字符数）


class ImpulseStreamError(Exception):
    """流式解析失败的基类；stage 用于上层映射业务错误。"""

    stage = "error"


class InvalidJsonError(ImpulseStreamError):
    stage = "invalid"


class TruncatedJsonError(ImpulseStreamError):
    stage = "truncated"


class MissingControlFieldError(ImpulseStreamError):
    stage = "missing_control"


class SectionValidationError(ImpulseStreamError):
    stage = "section_validation"

    def __init__(self, section: str, index: int | None, message: str) -> None:
        super().__init__(f"{section}[{index}]: {message}")
        self.section = section
        self.index = index
        self.message = message


class ResourceLimitError(ImpulseStreamError):
    stage = "resource_limit"


def _decode_partial(raw: str) -> str:
    """把（可能未结束的）JSON 字符串内容解码为文本。

    末尾不完整的转义或代理对会被暂时丢弃，等下一个增量补齐；
    非法转义立即抛 InvalidJsonError，不做修复。
    """
    out: list[str] = []
    index = 0
    size = len(raw)
    while index < size:
        char = raw[index]
        if char != "\\":
            out.append(char)
            index += 1
            continue
        if index + 1 >= size:
            break  # 反斜杠刚好在末尾，等待后续增量
        marker = raw[index + 1]
        if marker == "u":
            if index + 6 > size:
                break  # \uXXXX 未收全
            digits = raw[index + 2 : index + 6]
            try:
                code = int(digits, 16)
            except ValueError as exc:
                raise InvalidJsonError(f"invalid unicode escape: \\u{digits}") from exc
            if 0xD800 <= code <= 0xDBFF:
                if index + 12 > size:
                    break  # 高代理项需要等待低代理项
                if raw[index + 6 : index + 8] != "\\u":
                    break
                try:
                    low = int(raw[index + 8 : index + 12], 16)
                except ValueError as exc:
                    raise InvalidJsonError("invalid low surrogate") from exc
                if not 0xDC00 <= low <= 0xDFFF:
                    raise InvalidJsonError("invalid surrogate pair")
                out.append(chr(0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00)))
                index += 12
                continue
            if 0xDC00 <= code <= 0xDFFF:
                raise InvalidJsonError("lone low surrogate")
            out.append(chr(code))
            index += 6
            continue
        escaped = _ESCAPES.get(marker)
        if escaped is None:
            raise InvalidJsonError(f"invalid escape: \\{marker}")
        out.append(escaped)
        index += 2
    return "".join(out)


class ImpulseJsonStreamParser:
    """增量 JSON 解析 + Impulse 分节门禁。

    典型用法：
        parser = ImpulseJsonStreamParser()
        for chunk in chunks:
            for event in parser.feed(chunk):
                ...
        parser.finish()          # 未闭合 / 缺控制字段时抛错
        final = parser.data      # 仅在 root 闭合后可用，仍需 _parse_impulse 终校
    """

    def __init__(self) -> None:
        self._text = ""
        self._pos = 0
        self._frames: list[dict[str, Any]] = []
        self._in_string = False
        self._is_key = False
        self._escape_next = False
        self._string_start = 0
        self._string_meta: tuple[str, int | None, str | None] | None = None
        self._string_emitted = 0
        self._root_started = False
        self._root_closed = False
        self._mode: bool | None = None
        self._clarifying_question: str | None = None
        self._risk_notice: str | None = None
        self._queued: list[dict[str, Any]] = []
        self._data: dict[str, Any] | None = None
        self._analysis_ready = False
        self._failed = False

    # ---- 只读状态 ----
    @property
    def data(self) -> dict[str, Any] | None:
        return self._data

    @property
    def mode(self) -> bool | None:
        return self._mode

    @property
    def root_closed(self) -> bool:
        return self._root_closed

    @property
    def analysis_ready(self) -> bool:
        return self._analysis_ready

    @property
    def failed(self) -> bool:
        return self._failed

    # ---- 主入口 ----
    def feed(self, chunk: str) -> list[dict[str, Any]]:
        if self._failed:
            raise InvalidJsonError("stream parser already failed; cannot continue")
        if self._root_closed:
            if chunk.strip():
                raise InvalidJsonError("unexpected content after root object")
            return []
        try:
            self._text += chunk
            if len(self._text) > MAX_INPUT_LENGTH:
                raise ResourceLimitError("input exceeds maximum length")
            events: list[dict[str, Any]] = []
            size = len(self._text)

            while self._pos < size:
                char = self._text[self._pos]

                if self._in_string:
                    if self._escape_next:
                        self._escape_next = False
                        self._pos += 1
                        continue
                    if char == "\\":
                        self._escape_next = True
                        self._pos += 1
                        continue
                    if char == '"':
                        self._pos += 1
                        self._close_string(events)
                        continue
                    if char < " ":
                        raise InvalidJsonError("unescaped control character in string")
                    self._check_string_limit(self._pos - self._string_start + 1)
                    self._pos += 1
                    continue

                if char in " \t\r\n":
                    self._pos += 1
                    continue

                if not self._root_started and char != "{":
                    raise InvalidJsonError("root must be an object")

                if char == '"':
                    self._string_start = self._pos + 1
                    self._string_emitted = 0
                    self._begin_string(events)
                    self._in_string = True
                    self._pos += 1
                    continue
                if char == "{":
                    self._pos += 1
                    self._open_object(events)
                    continue
                if char == "[":
                    self._pos += 1
                    self._open_array(events)
                    continue
                if char == "}":
                    self._pos += 1
                    self._close_object(events)
                    continue
                if char == "]":
                    self._pos += 1
                    self._close_array(events)
                    continue
                if char == ",":
                    self._pos += 1
                    self._comma()
                    continue
                if char == ":":
                    self._pos += 1
                    self._colon()
                    continue
                before = self._pos
                self._read_scalar(events)
                if self._pos == before:
                    break

            if self._in_string and not self._is_key and self._string_meta is not None:
                self._emit_string_delta(events)
            return events
        except Exception:
            self._failed = True
            raise

    def finish(self) -> list[dict[str, Any]]:
        if self._failed:
            raise InvalidJsonError("stream parser already failed; cannot continue")
        try:
            if not self._root_started:
                raise TruncatedJsonError("empty document")
            if self._in_string:
                raise TruncatedJsonError("unterminated string")
            if not self._root_closed:
                raise TruncatedJsonError("document not closed")
            return []
        except Exception:
            self._failed = True
            raise

    # ---- 字符串 ----
    @staticmethod
    def _check_string_limit(raw_len: int) -> None:
        if raw_len > MAX_STRING_LENGTH:
            raise ResourceLimitError("string exceeds maximum length")

    def _begin_string(self, events: list[dict[str, Any]]) -> None:
        frame = self._frames[-1] if self._frames else None
        if frame is not None and frame["type"] == "object" and frame["state"] == "expect_key":
            self._is_key = True
            self._string_meta = None
            return
        self._is_key = False
        new_element = (
            frame is not None and frame["type"] == "array" and frame.get("elem_start") is None
        )
        section, index, field = self._locate()
        self._string_meta = (section, index, field)
        if section in ANALYSIS_SECTIONS and index is None and field is None:
            self._emit({"type": "section_start", "section": section, "index": None}, events)
        if section in ELEMENT_SECTIONS and index is not None and new_element:
            self._emit({"type": "section_start", "section": section, "index": index}, events)
        self._mark_element_start_at(self._pos)

    def _emit_string_delta(self, events: list[dict[str, Any]], closed: bool = False) -> None:
        assert self._string_meta is not None
        end = self._pos - 1 if closed else self._pos
        raw = self._text[self._string_start : end]
        self._check_string_limit(len(raw))
        decoded = _decode_partial(raw)
        if len(decoded) <= self._string_emitted:
            return
        delta = decoded[self._string_emitted :]
        self._string_emitted = len(decoded)
        section, index, field = self._string_meta
        if section in ANALYSIS_SECTIONS:
            self._emit(
                {
                    "type": "section_delta",
                    "section": section,
                    "index": index,
                    "field": field,
                    "delta": delta,
                    "provisional": self._mode is None,
                },
                events,
            )

    def _close_string(self, events: list[dict[str, Any]]) -> None:
        raw = self._text[self._string_start : self._pos - 1]
        self._check_string_limit(len(raw))
        try:
            value = json.loads(f'"{raw}"')
        except json.JSONDecodeError as exc:
            raise InvalidJsonError("invalid string content") from exc

        self._in_string = False
        self._escape_next = False

        if self._is_key:
            frame = self._frames[-1]
            if value in frame["keys"]:
                raise InvalidJsonError(f'duplicate key "{value}"')
            frame["keys"].add(value)
            frame["key"] = value
            frame["state"] = "expect_value"
            return

        assert self._string_meta is not None
        section, index, field = self._string_meta
        if section in ANALYSIS_SECTIONS:
            self._emit_string_delta(events, closed=True)
        self._string_meta = None

        frame = self._frames[-1] if self._frames else None
        if frame is not None and frame["type"] == "array":
            frame["elem_start"] = None
        elif frame is not None and frame["type"] == "object":
            frame["state"] = "expect_comma"

        if section == "clarifying_question" and index is None and field is None:
            self._clarifying_question = value
            return
        if section == "risk_notice" and index is None and field is None:
            self._risk_notice = value
            return

        if section in {"acknowledgement", "motive_summary"} and index is None and field is None:
            self._emit_complete(
                {"type": "section_complete", "section": section, "index": None, "data": value},
                events,
            )
            return
        if section == "unknowns" and index is not None:
            self._emit_complete(
                {"type": "section_complete", "section": section, "index": index, "data": value},
                events,
            )

    # ---- 容器 ----
    def _open_object(self, events: list[dict[str, Any]]) -> None:
        start = self._pos - 1
        if not self._frames:
            if self._root_started:
                raise InvalidJsonError("multiple root values")
            self._root_started = True
        elif self._frames[-1]["type"] == "array":
            self._mark_element_start_at(start)
        if len(self._frames) >= MAX_DEPTH:
            raise ResourceLimitError("nesting exceeds maximum depth")
        self._frames.append(
            {"type": "object", "key": None, "keys": set(), "state": "expect_key", "start": start}
        )

        section, index, field = self._locate_container()
        if section == "cooling_period" and index is None:
            self._emit({"type": "section_start", "section": "cooling_period", "index": None}, events)
        if section in ELEMENT_SECTIONS and index is not None:
            self._emit({"type": "section_start", "section": section, "index": index}, events)

    def _open_array(self, events: list[dict[str, Any]]) -> None:
        start = self._pos - 1
        if not self._frames:
            raise InvalidJsonError("root must be an object")
        if self._frames[-1]["type"] == "array":
            self._mark_element_start_at(start)
        section = self._frames[-1].get("key") if self._frames[-1]["type"] == "object" else None
        if section in ELEMENT_SECTIONS:
            self._emit({"type": "section_start", "section": section, "index": None}, events)
        if len(self._frames) >= MAX_DEPTH:
            raise ResourceLimitError("nesting exceeds maximum depth")
        self._frames.append(
            {"type": "array", "key": section, "index": 0, "start": start, "elem_start": None}
        )

    def _close_object(self, events: list[dict[str, Any]]) -> None:
        if not self._frames or self._frames[-1]["type"] != "object":
            raise InvalidJsonError("unexpected '}'")
        frame = self._frames.pop()
        if frame["state"] == "expect_value":
            raise InvalidJsonError("object closed while expecting value")
        end = self._pos

        if not self._frames:
            self._finalize_root(events)
            return

        parent = self._frames[-1]
        if parent["type"] == "array" and parent.get("elem_start") is not None:
            self._complete_element(parent, parent["elem_start"], end, events)
            parent["elem_start"] = None
            return

        if parent["type"] == "object":
            parent["state"] = "expect_comma"

        section, index, _ = self._locate_closed(frame)
        if section == "cooling_period" and index is None:
            self._complete_cooling(frame["start"], end, events)

    def _close_array(self, events: list[dict[str, Any]]) -> None:
        if not self._frames or self._frames[-1]["type"] != "array":
            raise InvalidJsonError("unexpected ']'")
        frame = self._frames.pop()
        if frame.get("elem_start") is not None:
            raise InvalidJsonError("array closed while element open")
        if not self._frames:
            raise InvalidJsonError("root must be an object")
        parent = self._frames[-1]
        if parent["type"] == "object":
            parent["state"] = "expect_comma"
        elif parent.get("elem_start") is not None:
            parent["elem_start"] = None

    def _comma(self) -> None:
        frame = self._frames[-1]
        if frame["type"] == "object":
            if frame["state"] != "expect_comma":
                raise InvalidJsonError("unexpected ',' in object")
            frame["state"] = "expect_key"
        else:
            frame["index"] += 1
            frame["elem_start"] = None

    def _colon(self) -> None:
        frame = self._frames[-1]
        if frame["type"] != "object" or frame["state"] != "expect_value":
            raise InvalidJsonError("unexpected ':'")

    def _read_scalar(self, events: list[dict[str, Any]]) -> None:
        start = self._pos
        size = len(self._text)
        while self._pos < size and self._text[self._pos] not in ",]} \t\r\n":
            self._pos += 1
        if self._pos >= size:
            # 字面量可能被网络分块截断，等待下一次增量再判定，不提前报错
            self._pos = start
            return
        raw = self._text[start : self._pos].strip()
        if not raw:
            raise InvalidJsonError("empty value")
        frame = self._frames[-1] if self._frames else None
        if frame is not None and frame["type"] == "array":
            self._mark_element_start_at(start)

        if frame is not None and frame["type"] == "object":
            # 仅根对象的 needs_clarification 能切换模式；嵌套同名字段按普通布尔值处理
            if len(self._frames) == 1 and frame.get("key") == "needs_clarification":
                if raw not in {"true", "false"}:
                    raise InvalidJsonError("needs_clarification must be boolean")
                self._set_mode(raw == "true", events)
            elif raw not in {"true", "false", "null"}:
                try:
                    float(raw)
                except ValueError as exc:
                    raise InvalidJsonError(f"invalid literal: {raw[:16]}") from exc
            frame["state"] = "expect_comma"
        elif frame is not None and frame["type"] == "array":
            frame["elem_start"] = None

    # ---- 位置与分节 ----
    def _locate(self) -> tuple[str | None, int | None, str | None]:
        if not self._frames:
            return None, None, None
        top = self._frames[-1]
        if top["type"] == "object":
            if len(self._frames) >= 3 and self._frames[-2]["type"] == "array":
                parent_array = self._frames[-2]
                return self._normalize(
                    self._frames[-3].get("key"), parent_array["index"], top.get("key")
                )
            return self._normalize(top.get("key"), None, None)
        parent = self._frames[-2] if len(self._frames) >= 2 else None
        if parent is not None and parent["type"] == "object":
            return self._normalize(parent.get("key"), top["index"], None)
        return None, top["index"], None

    def _locate_container(self) -> tuple[str | None, int | None, str | None]:
        return self._locate()

    def _locate_closed(self, frame: dict[str, Any]) -> tuple[str | None, int | None, str | None]:
        parent = self._frames[-1] if self._frames else None
        if parent is None:
            return None, None, None
        if parent["type"] == "object":
            return self._normalize(parent.get("key"), None, None)
        if len(self._frames) >= 2 and self._frames[-2]["type"] == "object":
            return self._normalize(self._frames[-2].get("key"), parent["index"], None)
        return None, None, None

    @staticmethod
    def _normalize(
        section: str | None, index: int | None, field: str | None
    ) -> tuple[str | None, int | None, str | None]:
        """把 cooling_period 内部的键归一到 cooling_period 分节。"""
        if section in {"rationale", "during_period", "revisit_conditions", "suggested_days"}:
            return "cooling_period", index, section
        return section, index, field

    def _mark_element_start(self) -> None:
        self._mark_element_start_at(self._pos - 1)

    def _mark_element_start_at(self, start: int) -> None:
        if not self._frames:
            return
        frame = self._frames[-1]
        if frame["type"] == "array" and frame.get("elem_start") is None:
            frame["elem_start"] = start

    # ---- 完成与门禁 ----
    def _complete_element(
        self, array_frame: dict[str, Any], start: int, end: int, events: list[dict[str, Any]]
    ) -> None:
        section = array_frame.get("key")
        index = array_frame["index"]
        if section not in ELEMENT_SECTIONS:
            return
        try:
            data = json.loads(self._text[start:end])
        except json.JSONDecodeError as exc:
            raise InvalidJsonError("element is not valid json") from exc
        if section == "unknowns":
            if not isinstance(data, str):
                raise SectionValidationError(section, index, "expect string")
        else:
            model = _ELEMENT_MODELS[section]
            try:
                data = model.model_validate(data).model_dump()
            except Exception as exc:  # noqa: BLE001 - pydantic ValidationError
                raise SectionValidationError(section, index, str(exc).splitlines()[0]) from exc
        self._emit_complete(
            {"type": "section_complete", "section": section, "index": index, "data": data},
            events,
        )

    def _complete_cooling(self, start: int, end: int, events: list[dict[str, Any]]) -> None:
        try:
            data = json.loads(self._text[start:end])
            data = ImpulseCoolingOutput.model_validate(data).model_dump()
        except Exception as exc:  # noqa: BLE001
            raise SectionValidationError("cooling_period", None, str(exc).splitlines()[0]) from exc
        self._emit_complete(
            {"type": "section_complete", "section": "cooling_period", "index": None, "data": data},
            events,
        )

    def _emit_complete(self, event: dict[str, Any], events: list[dict[str, Any]]) -> None:
        if self._mode is True:
            return
        event["provisional"] = self._mode is None
        if self._mode is None:
            self._queued.append(event)
            return
        events.append(event)

    def _set_mode(self, flag: bool, events: list[dict[str, Any]]) -> None:
        if self._mode is not None:
            if self._mode != flag:
                raise InvalidJsonError("conflicting needs_clarification")
            return
        self._mode = flag
        events.append({"type": "mode", "needs_clarification": flag})
        if flag is False:
            for event in self._queued:
                event["provisional"] = False
                events.append(event)
        self._queued.clear()

    def _emit(self, event: dict[str, Any], events: list[dict[str, Any]] | None = None) -> None:
        if self._mode is True:
            return
        if events is None:
            return
        events.append(event)

    def _finalize_root(self, events: list[dict[str, Any]]) -> None:
        try:
            data = json.loads(self._text)
        except json.JSONDecodeError as exc:
            raise InvalidJsonError("root is not valid json") from exc
        if not isinstance(data, dict):
            raise InvalidJsonError("root must be an object")

        flag = data.get("needs_clarification")
        if not isinstance(flag, bool):
            raise MissingControlFieldError("needs_clarification missing or not boolean")
        if self._mode is None:
            self._set_mode(flag, events)
        elif self._mode != flag:
            raise InvalidJsonError("conflicting needs_clarification")

        # 整单业务预校验：在发射 analysis_ready 前确认数据满足 ImpulseModelOutput，
        # 避免前端在最终 _parse_impulse 失败前已收到不应展示的正式结果。
        # 最终权威校验仍由调用方的 _parse_impulse 负责，此处不替代其职责。
        try:
            ImpulseModelOutput.model_validate(data)
        except Exception as exc:  # noqa: BLE001 - pydantic ValidationError
            raise SectionValidationError("root", None, str(exc).splitlines()[0]) from exc

        self._root_closed = True
        self._data = data

        if flag:
            events.append(
                {
                    "type": "clarification_required",
                    "data": {
                        "needs_clarification": True,
                        "clarifying_question": data.get("clarifying_question"),
                        "risk_notice": data.get("risk_notice"),
                    },
                }
            )
            return

        self._analysis_ready = True
        events.append({"type": "analysis_ready", "data": data})
