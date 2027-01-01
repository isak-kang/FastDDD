"""Small, exact edits to existing files: add an import, add a line between or above marker comments.

Every function takes and returns the whole text and raises ScaffoldError instead of guessing.
"""

import re
from dataclasses import dataclass

from tools.scaffold.codegen import Import
from tools.scaffold.errors import ScaffoldError

FIRST_PARTY = frozenset({"app", "tools", "tests", "main"})


@dataclass(frozen=True)
class _Statement:
    first: int  # index of the statement's first line
    last: int  # index of its last line (imports wrapped in parentheses span several)
    parsed: Import


def _top_imports(lines: list[str]) -> list[_Statement]:
    """Import statements at the top of a module, before the first other statement."""
    statements: list[_Statement] = []
    index = _after_docstring(lines)
    while index < len(lines):
        line = lines[index]
        if not line.strip() or line.startswith("#"):
            index += 1
            continue
        if not (line.startswith("import ") or line.startswith("from ")):
            break
        last = index
        if "(" in line and ")" not in line:
            while last < len(lines) and ")" not in lines[last]:
                last += 1
        statement = " ".join(part.split("#", 1)[0] for part in lines[index : last + 1])
        statements.append(_Statement(index, last, Import.parse(statement)))
        index = last + 1
    return statements


def _after_docstring(lines: list[str]) -> int:
    """Index of the first line after a module docstring (0 when there is none)."""
    first = lines[0].strip() if lines else ""
    quote = first[:3]
    if quote not in ('"""', "'''"):
        return 0
    if len(first) > 3 and first.endswith(quote):
        return 1
    closing = next((i for i in range(1, len(lines)) if quote in lines[i]), len(lines) - 1)
    return closing + 1


def _blocks(lines: list[str], statements: list[_Statement]) -> list[list[_Statement]]:
    """Group statements into sections: a blank line starts a new one."""
    blocks: list[list[_Statement]] = []
    for statement in statements:
        previous = blocks[-1][-1] if blocks else None
        if previous and all(lines[i].strip() for i in range(previous.last + 1, statement.first)):
            blocks[-1].append(statement)
        else:
            blocks.append([statement])
    return blocks


def has_import(text: str, module: str, name: str) -> bool:
    return any(s.parsed.module == module and name in s.parsed.names for s in _top_imports(text.split("\n")))


def add_import(text: str, module: str, name: str, path: str) -> tuple[str, list[str]]:
    """Add ``from module import name`` to the first-party import section, in ruff's sort order.

    Returns the new text and the added lines (empty when the import is already there).
    """
    if has_import(text, module, name):
        return text, []
    lines = text.split("\n")
    statements = _top_imports(lines)
    if not statements:
        raise ScaffoldError(f"{path}: no import statements found at the top of the file")
    new = Import(module, (name,))
    new_lines = new.lines()
    blocks = _blocks(lines, statements)
    section = next((b for b in blocks if any(s.parsed.module.split(".")[0] in FIRST_PARTY for s in b)), None)
    if section is None:
        # No first-party section yet: start one after the last import.
        at = statements[-1].last + 1
        lines[at:at] = ["", *new_lines]
        return "\n".join(lines), new_lines
    key = new.sort_key()
    after = next((s for s in section if s.parsed.sort_key() > key), None)
    at = after.first if after else section[-1].last + 1
    lines[at:at] = new_lines
    return "\n".join(lines), new_lines


def _marker_index(lines: list[str], marker: str, path: str, *, exact: bool) -> int:
    """Index of the one line that is ``marker`` (``exact``) or starts with it."""
    hits = [i for i, line in enumerate(lines) if (line.strip() == marker if exact else line.strip().startswith(marker))]
    if len(hits) != 1:
        found = "missing" if not hits else f"found {len(hits)} times"
        raise ScaffoldError(
            f"{path}: marker comment '{marker}' is {found}; it must appear exactly once. "
            "Restore it (see the FastDDD template) and run again"
        )
    return hits[0]


def add_between_markers(
    text: str, start: str, end: str, line: str, path: str, present: re.Pattern[str] | None = None
) -> tuple[str, list[str]]:
    """Add ``line`` between the two marker lines (each exactly the marker text), keeping the lines there sorted.

    Nothing is added when ``line`` is already there, or when ``present`` matches the text between the
    markers (the same entry written another way, e.g. with extra arguments or over several lines).
    """
    lines = text.split("\n")
    first, last = _marker_index(lines, start, path, exact=True), _marker_index(lines, end, path, exact=True)
    if first > last:
        raise ScaffoldError(f"{path}: '{start}' must come before '{end}'")
    between = lines[first + 1 : last]
    if line in (existing.strip() for existing in between):
        return text, []
    if present is not None and present.search("\n".join(between)):
        return text, []
    indent = lines[first][: len(lines[first]) - len(lines[first].lstrip())]
    at = next(
        (first + 1 + i for i, existing in enumerate(between) if existing.strip() and existing.strip() > line),
        last,
    )
    lines.insert(at, indent + line)
    return "\n".join(lines), [line]


def add_above_marker(text: str, marker: str, line: str, path: str) -> tuple[str, list[str]]:
    """Add ``line`` right above the line starting with the marker comment, with the marker's indentation."""
    lines = text.split("\n")
    at = _marker_index(lines, marker, path, exact=False)
    indent = lines[at][: len(lines[at]) - len(lines[at].lstrip())]
    lines.insert(at, indent + line)
    return "\n".join(lines), [line]
