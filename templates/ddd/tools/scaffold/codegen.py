"""Render templates into source that already passes `ruff check` and `ruff format --check`.

Templates are written in ruff's style. Three steps keep the output clean whatever the names are:
import groups are sorted the way ruff's isort sorts them (and wrapped when too long), exploded
``(...)``/``[...]`` blocks are joined onto one line when they fit, and no line may exceed LINE_LENGTH.
Every rendered module must also compile.
"""

import re
import warnings
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from string import Template
from typing import Self

from tools.scaffold.errors import ScaffoldError

LINE_LENGTH = 120  # [tool.ruff] line-length in pyproject.toml
TEMPLATE_DIR = Path(__file__).parent / "templates"

_CHUNK = re.compile(r"\d+|\D")
_CLOSING = {"(": ")", "[": "]"}


def render(template: str, variables: Mapping[str, str], path: str) -> str:
    """Fill ``templates/<template>`` and return clean source for ``path`` (used in error messages)."""
    raw = (TEMPLATE_DIR / template).read_text(encoding="utf-8")
    text = join_short_blocks(sort_imports(Template(raw).substitute(variables)))
    check_line_length(path, text)
    if path.endswith(".py"):
        check_python(path, text)
    return text


def check_python(path: str, text: str) -> None:
    """Safety net behind the name rules: refuse to write Python that does not compile."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            compile(text, path, "exec", dont_inherit=True)
    except (SyntaxError, ValueError, Warning) as error:
        where = f":{error.lineno}" if isinstance(error, SyntaxError) and error.lineno else ""
        raise ScaffoldError(
            f"{path}{where} would not be valid Python ({error}); nothing was written. Try another name"
        ) from None


def check_line_length(path: str, text: str) -> None:
    for number, line in enumerate(text.splitlines(), start=1):
        if len(line) > LINE_LENGTH:
            raise ScaffoldError(
                f"{path}:{number} would be {len(line)} characters (limit {LINE_LENGTH}); use a shorter name or prefix"
            )


def natural_key(text: str) -> tuple[tuple[int, int], ...]:
    """Natural sort order, as ruff's isort uses: item2 < item10, order < order_item."""
    return tuple((48, int(chunk)) if chunk.isdigit() else (ord(chunk), 0) for chunk in _CHUNK.findall(text.lower()))


@dataclass(frozen=True)
class Import:
    """One import statement: ``import module`` (no names) or ``from module import a, b as c``."""

    module: str
    names: tuple[str, ...] = ()

    @classmethod
    def parse(cls, statement: str) -> Self:
        statement = " ".join(statement.replace("(", " ").replace(")", " ").split())
        if statement.startswith("import "):
            return cls(statement.removeprefix("import ").strip())
        module, _, names = statement.removeprefix("from ").partition(" import ")
        return cls(module.strip(), tuple(name.strip() for name in names.split(",") if name.strip()))

    @property
    def is_from(self) -> bool:
        return bool(self.names)

    def sort_key(self) -> tuple[bool, tuple[tuple[int, int], ...], str]:
        # Within a section ruff puts `import x` before `from x import y`, each sorted by module.
        return (self.is_from, natural_key(self.module), self.module)

    def lines(self) -> list[str]:
        if not self.names:
            return [f"import {self.module}"]
        names = sorted(self.names, key=_member_key)
        line = f"from {self.module} import {', '.join(names)}"
        if len(line) <= LINE_LENGTH:
            return [line]
        return [f"from {self.module} import (", *(f"    {name}," for name in names), ")"]


def _member_key(name: str) -> tuple[int, tuple[tuple[int, int], ...], str]:
    # ruff's order-by-type: CONSTANTS, then Classes, then everything else.
    bare = name.split(" as ")[0]
    kind = 0 if len(bare) > 1 and bare.isupper() else 1 if bare[:1].isupper() else 2
    return (kind, natural_key(bare), name)


def _is_import(line: str) -> bool:
    return line.startswith("import ") or (line.startswith("from ") and " import " in line)


def sort_imports(source: str) -> str:
    """Sort every run of single-line top-level imports (one run per section, separated by blank lines)."""
    lines = source.split("\n")
    result: list[str] = []
    index = 0
    while index < len(lines):
        if not _is_import(lines[index]):
            result.append(lines[index])
            index += 1
            continue
        end = index
        while end < len(lines) and _is_import(lines[end]):
            end += 1
        for statement in sorted((Import.parse(line) for line in lines[index:end]), key=Import.sort_key):
            result.extend(statement.lines())
        index = end
    return "\n".join(result)


def join_short_blocks(source: str) -> str:
    """Join an exploded ``(...)`` or ``[...]`` block onto one line when it fits.

    Templates write anything that may grow long (signatures, decorators, ``Annotated[...]``) one item
    per line with a trailing comma, a layout ruff format keeps. When the names are short enough, the
    one-line form is what ruff format would produce. Nested blocks are joined from the inside out.
    Dict literals (``{...}``) are left as written.
    """
    while True:
        lines = source.split("\n")
        result: list[str] = []
        index = 0
        while index < len(lines):
            joined, next_index = _try_join(lines, index)
            result.append(joined if joined is not None else lines[index])
            index = next_index if joined is not None else index + 1
        if len(result) == len(lines):
            return source
        source = "\n".join(result)


def _try_join(lines: list[str], index: int) -> tuple[str | None, int]:
    line = lines[index]
    indent = line[: len(line) - len(line.lstrip())]
    if not line.strip() or line[-1] not in _CLOSING:
        return None, index
    closing = _CLOSING[line[-1]]
    item_indent = indent + "    "
    items: list[str] = []
    cursor = index + 1
    while cursor < len(lines):
        candidate = lines[cursor]
        is_item = candidate.startswith(item_indent) and not candidate.startswith(item_indent + " ")
        if not (is_item and candidate.endswith(",")):
            break
        items.append(candidate.strip().removesuffix(","))
        cursor += 1
    if not items or cursor >= len(lines) or not lines[cursor].startswith(indent + closing):
        return None, index
    joined = line + ", ".join(items) + lines[cursor][len(indent) :]
    if len(joined) > LINE_LENGTH:
        return None, index
    return joined, cursor + 1
