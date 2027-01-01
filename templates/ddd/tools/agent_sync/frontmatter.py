"""A tiny, strict parser for the YAML-style frontmatter of skill and rule sources.

Supported (one value per key, no nesting):

    key: plain value            # trailing " #comment" is dropped
    key: "double quoted"        # JSON-style escapes
    key: 'single quoted'        # '' is a literal quote
    key: true | false           # bool (unquoted only)
    key: [a, "b"]               # inline list
    key:                        # block list
      - a
      - b

Anything else (nested mappings, block scalars, continuation lines) is an error, so
the generated files stay predictable for every agent tool that reads them.
"""

import json
import re

FENCE = "---"

FrontmatterValue = str | bool | list[str]

_KEY_LINE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):(?:[ \t]+(.*?))?[ \t]*$")
_LIST_ITEM = re.compile(r"^[ \t]*-(?:[ \t]+(.*?))?[ \t]*$")


class FrontmatterError(ValueError):
    """The frontmatter is missing or uses syntax this parser does not accept."""


def normalize_newlines(text: str) -> str:
    """Return ``text`` with CRLF / CR line endings turned into LF and a leading BOM removed."""
    return text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")


def split_frontmatter(text: str) -> tuple[dict[str, FrontmatterValue], str, str]:
    """Split LF-normalised ``text`` into ``(data, header, body)`` and parse the frontmatter.

    ``header`` is the frontmatter block exactly as written, both fences included and
    ending with a newline; ``body`` is everything after it.
    """
    lines = text.split("\n")
    if lines[0].rstrip() != FENCE:
        raise FrontmatterError("missing frontmatter: the file must start with a '---' line")
    end = _closing_fence(lines)
    if end is None:
        raise FrontmatterError("unterminated frontmatter: no closing '---' line")
    data = _parse_lines(lines[1:end], first_line=2)
    return data, _join(lines[: end + 1]) + "\n", _join(lines[end + 1 :])


def split_header(text: str) -> tuple[str, str]:
    """Split LF-normalised ``text`` into ``(header, body)`` without parsing the header.

    ``header`` is empty when the text does not start with a fenced block.
    """
    lines = text.split("\n")
    end = _closing_fence(lines) if lines[0].rstrip() == FENCE else None
    if end is None:
        return "", text
    return _join(lines[: end + 1]) + "\n", _join(lines[end + 1 :])


def _closing_fence(lines: list[str]) -> int | None:
    return next((i for i in range(1, len(lines)) if lines[i].rstrip() == FENCE), None)


def _join(lines: list[str]) -> str:
    return "\n".join(lines)


def _parse_lines(lines: list[str], first_line: int) -> dict[str, FrontmatterValue]:
    data: dict[str, FrontmatterValue] = {}
    list_key: str | None = None  # key whose block list is being read
    for offset, raw in enumerate(lines):
        lineno = first_line + offset
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        item = _LIST_ITEM.match(raw)
        if item and list_key is not None:
            value = data[list_key]
            assert isinstance(value, list)
            value.append(_parse_list_item(item.group(1) or "", lineno))
            continue
        if raw[:1] in (" ", "\t"):
            raise FrontmatterError(f"line {lineno}: nested or continued values are not supported: {stripped!r}")
        match = _KEY_LINE.match(raw)
        if not match:
            raise FrontmatterError(f"line {lineno}: expected 'key: value', got {stripped!r}")
        key, value_text = match.group(1), match.group(2) or ""
        if key in data:
            raise FrontmatterError(f"line {lineno}: duplicate key {key!r}")
        if value_text == "":
            data[key] = []
            list_key = key
            continue
        list_key = None
        data[key] = _parse_value(value_text, lineno)
    # An empty key with no list items means "no value".
    return {key: ("" if value == [] else value) for key, value in data.items()}


def _parse_value(text: str, lineno: int) -> FrontmatterValue:
    if text[0] in "|>":
        raise FrontmatterError(f"line {lineno}: block scalars ('|', '>') are not supported; use a single line")
    if text[0] == "[":
        if not text.endswith("]"):
            raise FrontmatterError(f"line {lineno}: inline list must end with ']'")
        inner = text[1:-1].strip()
        return [_parse_scalar(part.strip(), lineno) for part in inner.split(",")] if inner else []
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    return _parse_scalar(text, lineno)


def _parse_list_item(text: str, lineno: int) -> str:
    if not text:
        raise FrontmatterError(f"line {lineno}: empty list item")
    return _parse_scalar(text, lineno)


def _parse_scalar(text: str, lineno: int) -> str:
    if not text:
        raise FrontmatterError(f"line {lineno}: empty value")
    if text[0] == '"':
        if len(text) < 2 or not text.endswith('"'):
            raise FrontmatterError(f"line {lineno}: unterminated double-quoted value")
        try:
            value = json.loads(text)
        except json.JSONDecodeError as exc:
            raise FrontmatterError(f"line {lineno}: invalid double-quoted value ({exc.msg})") from None
        return str(value)
    if text[0] == "'":
        if len(text) < 2 or not text.endswith("'"):
            raise FrontmatterError(f"line {lineno}: unterminated single-quoted value")
        return text[1:-1].replace("''", "'")
    comment = text.find(" #")
    return (text[:comment] if comment >= 0 else text).rstrip()
