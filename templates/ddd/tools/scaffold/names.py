"""Name rules, and the identifiers the templates derive from a snake_case name."""

import keyword
import re
from dataclasses import dataclass
from typing import Self

from tools.scaffold.errors import ScaffoldError

# Single letters give ambiguous names (l, O, I: ruff E741/E742) and keyword plurals (a -> as, i -> is).
MIN_NAME_LENGTH = 2
# Longer names would push generated lines past the 120-column limit.
MAX_NAME_LENGTH = 30

_SNAKE_CASE = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*")
_PREFIX = re.compile(r"(?:/[A-Za-z0-9._~-]+)+")
# Soft keywords of every supported Python version ("type" is one from 3.12).
_SOFT_KEYWORDS = frozenset(keyword.softkwlist) | {"_", "case", "match", "type"}

# Top-level names under app/ and test folders: a context with one of these names would be confusing.
RESERVED_CONTEXT_NAMES = frozenset({"shared", "platform", "api", "config", "contexts", "test", "tests"})
# Module names inside domain/, and identifiers the generated code uses next to the aggregate name.
RESERVED_AGGREGATE_NAMES = frozenset({"errors", "repository", "self", "cls", "pytest", "deepcopy"})
# base.py holds BaseConfig; pydantic reserves the model_ prefix for its own attributes.
RESERVED_CONFIG_NAMES = frozenset({"base"})


def check_name(name: str, kind: str, derived: tuple[str, ...] = ()) -> None:
    """Raise ScaffoldError unless ``name`` is a usable snake_case identifier.

    ``derived`` are the other identifiers the templates build from it (PascalCase, plural); none of
    them may be a keyword either (``none`` -> ``class None``).
    """
    if not _SNAKE_CASE.fullmatch(name):
        raise ScaffoldError(
            f"{kind} name {name!r} must be snake_case: lowercase letters and digits, single underscores "
            "between words, starting with a letter (e.g. order, user_profile)"
        )
    if not MIN_NAME_LENGTH <= len(name) <= MAX_NAME_LENGTH:
        raise ScaffoldError(f"{kind} name {name!r} must be {MIN_NAME_LENGTH} to {MAX_NAME_LENGTH} characters long")
    for identifier in (name, pascal(name), *derived):
        if keyword.iskeyword(identifier) or identifier in _SOFT_KEYWORDS:
            what = "keyword" if keyword.iskeyword(identifier) else "soft keyword"
            problem = f"is a Python {what}" if identifier == name else f"would generate the {what} {identifier!r}"
            raise ScaffoldError(f"{kind} name {name!r} {problem}; pick another name")


def pascal(name: str) -> str:
    return "".join(part.capitalize() for part in name.split("_"))


def words(name: str) -> str:
    return name.replace("_", " ")


def kebab(name: str) -> str:
    return name.replace("_", "-")


def plural(name: str) -> str:
    """English plural of the last word: order_item -> order_items, category -> categories."""
    head, _, last = name.rpartition("_")
    if last.endswith(("s", "x", "z", "ch", "sh")):
        last += "es"
    elif last.endswith("y") and len(last) > 1 and last[-2] not in "aeiou":
        last = last[:-1] + "ies"
    else:
        last += "s"
    return f"{head}_{last}" if head else last


@dataclass(frozen=True)
class ContextNames:
    context: str
    aggregate: str
    prefix: str

    @classmethod
    def parse(cls, context: str, aggregate: str | None, prefix: str | None) -> Self:
        check_name(context, "context")
        if context in RESERVED_CONTEXT_NAMES:
            raise ScaffoldError(f"context name {context!r} is reserved ({', '.join(sorted(RESERVED_CONTEXT_NAMES))})")
        aggregate = aggregate or context
        check_name(aggregate, "aggregate", derived=(plural(aggregate),))
        if aggregate in RESERVED_AGGREGATE_NAMES:
            raise ScaffoldError(
                f"aggregate name {aggregate!r} clashes with generated code; reserved: "
                f"{', '.join(sorted(RESERVED_AGGREGATE_NAMES))}"
            )
        prefix = prefix if prefix is not None else "/" + kebab(context)
        if not _PREFIX.fullmatch(prefix):
            raise ScaffoldError(
                f"prefix {prefix!r} must start with '/', not end with '/', and use only letters, digits and ._~- "
                "(e.g. /orders or /v1/orders)"
            )
        names = cls(context, aggregate, prefix)
        classes = names.class_names()
        if len(set(classes)) != len(classes):
            raise ScaffoldError(
                f"aggregate {aggregate!r} and context {context!r} would generate two classes with the same name; "
                "pick another aggregate name"
            )
        return names

    def class_names(self) -> list[str]:
        ctx, agg = pascal(self.context), pascal(self.aggregate)
        return [
            agg,
            f"{agg}DTO",
            f"{agg}Repository",
            f"InMemory{agg}Repository",
            f"Create{agg}Request",
            f"{agg}Response",
            f"{ctx}Error",
            f"{ctx}ErrorCode",
            f"{ctx}Service",
            f"{ctx}ServiceDep",
        ]

    def variables(self, api_prefix: str) -> dict[str, str]:
        """Placeholders for the context templates (``${Ctx}``, ``${agg}``, ...)."""
        ctx, agg = self.context, self.aggregate
        return {
            "ctx": ctx,
            "Ctx": pascal(ctx),
            "CTX": ctx.upper(),
            "ctx_words": words(ctx),
            "Ctx_words": words(ctx).capitalize(),
            "agg": agg,
            "Agg": pascal(agg),
            "aggs": plural(agg),
            "agg_words": words(agg),
            "Agg_words": words(agg).capitalize(),
            "prefix": self.prefix,
            "api_prefix": api_prefix,
        }


def check_config_name(name: str) -> None:
    check_name(name, "config")
    if name in RESERVED_CONFIG_NAMES or name.startswith("model_"):
        raise ScaffoldError(f"config name {name!r} is reserved (base, model_*)")


def config_variables(name: str) -> dict[str, str]:
    """Placeholders for the config component template."""
    return {
        "name": name,
        "Name": pascal(name),
        "NAME": name.upper(),
        "Name_words": words(name).capitalize(),
    }
