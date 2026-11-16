import json
from collections.abc import Iterator
from dataclasses import dataclass


@dataclass
class _Frame:
    kind: str
    path: tuple[str | int, ...]
    key: str = ""
    index: int = 0
    expecting_key: bool = True


def _string(source: str, start: int) -> tuple[str, int]:
    index = start + 1
    escaped = False
    while index < len(source):
        char = source[index]
        if char == '"' and not escaped:
            try:
                return _decode(json.loads(source[start : index + 1])), index + 1
            except ValueError:
                return "", index + 1
        escaped = char == "\\" and not escaped
        index += 1
    raw = source[start:]
    for trim in range(7):
        try:
            return _decode(json.loads(raw[: len(raw) - trim] + '"')), index
        except ValueError:
            continue
    return "", index


def _decode(text: object) -> str:
    if not isinstance(text, str):
        return ""
    return "".join(char for char in text if not 0xD800 <= ord(char) <= 0xDFFF)


def _tokens(source: str) -> Iterator[tuple[str, str]]:
    index = 0
    while index < len(source):
        char = source[index]
        if char == '"':
            value, index = _string(source, index)
            yield "string", value
        else:
            index += 1
            if char in "{}[]:,":
                yield char, char


def _child_path(frame: _Frame) -> tuple[str | int, ...]:
    return frame.path + ((frame.key,) if frame.kind == "{" else (frame.index,))


def extract_statement_texts(partial_json: str) -> list[str]:
    stack: list[_Frame] = []
    texts: list[str] = []
    for kind, value in _tokens(partial_json):
        if kind in ("{", "["):
            path = _child_path(stack[-1]) if stack else ()
            stack.append(_Frame(kind, path))
        elif kind in ("}", "]"):
            if stack:
                stack.pop()
        elif stack:
            frame = stack[-1]
            if kind == ",":
                frame.expecting_key = True
                frame.index += 1
            elif kind == ":":
                frame.expecting_key = False
            elif kind == "string" and frame.kind == "{":
                if frame.expecting_key:
                    frame.key = value
                elif (
                    frame.key == "text"
                    and len(frame.path) == 2
                    and frame.path[0] == "statements"
                    and isinstance(frame.path[1], int)
                ):
                    texts.append(value)
    return texts


@dataclass
class DraftBuffer:
    text: str = ""
    last: str = ""
    last_at: float | None = None
    last_length: int = 0

    def push(self, delta: str, now: float) -> str | None:
        self.text += delta
        if (
            self.last_at is not None
            and now - self.last_at < 0.2
            and len(self.text) - self.last_length < 400
        ):
            return None
        draft = self.flush()
        if draft is not None:
            self.last_at = now
            self.last_length = len(self.text)
        return draft

    def flush(self) -> str | None:
        draft = "\n\n".join(extract_statement_texts(self.text))
        if not draft or draft == self.last:
            return None
        self.last = draft
        return draft
