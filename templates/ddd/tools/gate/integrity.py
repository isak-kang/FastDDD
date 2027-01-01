"""Stage 5: test integrity - tests must not be silenced to make the gate pass.

- AST scan of ``tests/**/*.py`` (and a root ``conftest.py``): skip/xfail without a reason,
  ``pytest.skip()``/``pytest.xfail()``/``pytest.importorskip()`` without a reason, ``unittest``
  skips without a reason, ``raise SkipTest`` without a message (simple aliases such as
  ``_skip = pytest.skip`` are followed); the ``tooling`` marker outside ``tests/tools/``.
- conftest files: ``collect_ignore``; collection hooks (``pytest_collection_modifyitems``,
  ``pytest_ignore_collect``) unless their body carries ``# gate: allow-collection-hook <reason>``.
- pytest configuration: ``addopts`` must not filter or hide tests (``--deselect``, ``--ignore``,
  ``-k``, ``-m``, ``-p``, ``--co`` ...); the effective config keeps ``--cov=app`` and
  ``--cov-fail-under`` at or above ``[tool.fastddd] coverage-floor``; ``testpaths``,
  ``norecursedirs`` and ``python_files/functions/classes`` keep collecting every test; with a
  pytest.ini, pytest settings in pyproject.toml are ignored by pytest and therefore rejected.
- coverage: no ``omit``/``exclude``/``source`` settings in any coverage config, no ``--cov-config``,
  and ``# pragma: no cover|branch`` in ``app/`` only with ``# gate: allow-no-cover <reason>``.
"""

import ast
import configparser
import re
import shlex
import tomllib
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path

from tools.gate.model import FAIL, GateContext, StageResult

ALLOW_HOOK_MARKER = "# gate: allow-collection-hook <reason>"
ALLOW_NO_COVER_MARKER = "# gate: allow-no-cover <reason>"
_ALLOW_HOOK = re.compile(r"#\s*gate:\s*allow-collection-hook[ \t]+(?!<reason>)\S")
_ALLOW_NO_COVER = re.compile(r"#\s*gate:\s*allow-no-cover[ \t]+(?!<reason>)\S")
_PRAGMA = re.compile(r"#\s*pragma[:\s]?\s*no\s*(?:cover|branch)", re.IGNORECASE)
_COLLECTION_HOOKS = frozenset({"pytest_collection_modifyitems", "pytest_ignore_collect"})
TOOLING_MARK = "pytest.mark.tooling"
TOOLING_DIR = "tests/tools/"

# (substrings of a problem, hint): the stage hint lists only what applies.
_HINTS = (
    (
        ("without a reason", "without a message", "cannot parse"),
        "fix the test or give each skip/xfail an explicit reason",
    ),
    (
        ("must not be hidden", "hides test files", "is ignored", "no longer matches", "testpaths", "norecursedirs"),
        "every test must run: no filtering addopts (--deselect, --ignore, -k, -m, -p, --co ...), default discovery"
        " settings, no collect_ignore, pytest settings only in pytest.ini",
    ),
    (("--cov",), "keep --cov=app and --cov-fail-under >= [tool.fastddd] coverage-floor in the pytest config"),
    (
        ("narrows coverage", "pragma"),
        f"measure all of app/: no omit/exclude/source coverage settings, no --cov-config; `# pragma: no cover` needs"
        f" `{ALLOW_NO_COVER_MARKER}`",
    ),
    (("collection hook",), f"a conftest collection hook that never drops tests needs `{ALLOW_HOOK_MARKER}`"),
    (("tooling",), "the tooling marker is only for tests/tools/ (gate --quick skips it); use unit or api"),
)

# Canonical dotted name -> how a reason may be given.
#   "first"/"second"/"third": that positional argument or reason=   "keyword": reason= only
#   "none": cannot carry a reason
_REASON_RULES = {
    "pytest.mark.skip": "first",
    "pytest.mark.skipif": "keyword",
    "pytest.mark.xfail": "keyword",
    "pytest.skip": "first",
    "pytest.xfail": "first",
    "pytest.importorskip": "third",
    "pytest.skip.Exception": "first",
    "pytest.xfail.Exception": "first",
    "unittest.skip": "first",
    "unittest.skipIf": "second",
    "unittest.skipUnless": "second",
    "unittest.SkipTest": "first",
    "unittest.expectedFailure": "none",
}
_EXCEPTIONS = frozenset({"unittest.SkipTest", "pytest.skip.Exception", "pytest.xfail.Exception"})
# Bare references (no call) that silence a test: marks and unittest decorators.
_BARE_IS_PROBLEM = {name for name in _REASON_RULES if name.startswith(("pytest.mark.", "unittest."))} - _EXCEPTIONS
_REASON_KEYWORDS = ("reason", "msg")
_POSITIONS = {"first": 0, "second": 1, "third": 2}
_COLLECT_IGNORE = frozenset({"collect_ignore", "collect_ignore_glob"})
# `from <module> import <name>` -> canonical dotted name.
_IMPORT_MODULES = {"pytest": "pytest", "unittest": "unittest", "unittest.case": "unittest", "_pytest.mark": "pytest"}
_OUTCOMES = {
    "skip": "pytest.skip",
    "xfail": "pytest.xfail",
    "importorskip": "pytest.importorskip",
    "Skipped": "pytest.skip.Exception",
    "XFailed": "pytest.xfail.Exception",
}

# pytest's own plugins (pytest 9): `-p <one of these>` changes nothing; any other `-p` loads code.
BUILTIN_PLUGINS = frozenset(
    {
        "assertion", "cacheprovider", "capture", "debugging", "doctest", "faulthandler", "fixtures", "helpconfig",
        "junitxml", "legacypath", "logging", "main", "mark", "monkeypatch", "pastebin", "python", "python_path",
        "recwarn", "reports", "runner", "setuponly", "setupplan", "skipping", "stepwise", "subtests", "terminal",
        "threadexception", "tmpdir", "unittest", "unraisableexception", "warnings",
    }
)  # fmt: skip
# Options that select a subset of tests, or make pytest exit without running them.
_HIDING_FLAGS = frozenset(
    {
        "--co", "--collect-only", "--setup-only", "--setup-plan", "--lf", "--last-failed", "--sw", "--stepwise",
        "--noconftest", "--markers", "--fixtures", "--funcargs", "--fixtures-per-test", "--version", "-V",
        "-h", "--help",
    }
)  # fmt: skip
_HIDING_PREFIXES = ("--deselect", "--ignore", "--confcutdir")
_DISCOVERY_DEFAULTS = {
    "python_files": ("test_*.py",),
    "python_functions": ("test_*", "test"),
    "python_classes": ("Test", "Test*"),
}
_NARROWING_KEYS = frozenset(
    {"omit", "include", "source", "source_pkgs", "exclude_lines", "exclude_also", "partial_branches", "partial_also"}
)


def run(ctx: GateContext) -> StageResult:
    problems = scan(ctx.root)
    if not problems:
        return StageResult("test-integrity")
    hints = [hint for needles, hint in _HINTS if any(needle in p for p in problems for needle in needles)]
    return StageResult("test-integrity", status=FAIL, locations=problems, hint="; ".join(hints))


def scan(root: Path) -> list[str]:
    files: list[Path] = []
    if (root / "conftest.py").is_file():
        files.append(root / "conftest.py")
    tests_dir = root / "tests"
    if tests_dir.is_dir():
        files.extend(sorted(path for path in tests_dir.rglob("*.py") if "__pycache__" not in path.parts))

    problems: list[str] = []
    for path in files:
        relative = path.relative_to(root).as_posix()
        problems.extend(scan_source(_read(path), relative))
    problems.extend(scan_pytest_config(root))
    problems.extend(scan_coverage_config(root))
    problems.extend(scan_pragmas(root))
    return problems


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


# --- test sources ------------------------------------------------------------------------------


def scan_source(source: str, relative: str) -> list[str]:
    try:
        tree = ast.parse(source, filename=relative)
    except SyntaxError as exc:
        return [f"{relative}:{exc.lineno or 0}: cannot parse: {exc.msg}"]

    aliases = _aliases(tree)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    tooling_allowed = relative.startswith(TOOLING_DIR)
    problems: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute | ast.Name):
            parent = parents.get(node)
            # Only the outermost name of a dotted chain (pytest.mark.skip, not pytest.mark).
            if isinstance(parent, ast.Attribute) and parent.value is node:
                continue
            full = _resolve(node, aliases)
            if full == TOOLING_MARK and not tooling_allowed:
                problems.append(
                    f"{relative}:{node.lineno}: {TOOLING_MARK} outside {TOOLING_DIR} (gate --quick skips tooling tests)"
                )
            if full not in _REASON_RULES:
                continue
            if isinstance(parent, ast.Call) and parent.func is node:
                if not _has_reason(parent, _REASON_RULES[full]):
                    problems.append(f"{relative}:{node.lineno}: {full}(...) without a reason")
            elif full in _BARE_IS_PROBLEM:
                problems.append(f"{relative}:{node.lineno}: {full} without a reason")
            elif full in _EXCEPTIONS and isinstance(parent, ast.Raise) and parent.exc is node:
                problems.append(f"{relative}:{node.lineno}: raise {full} without a message")
        elif isinstance(node, ast.Call) and _is_skip_test_call(node) and not _has_reason(node, "first"):
            problems.append(f"{relative}:{node.lineno}: skipTest(...) without a reason")

    if relative.rsplit("/", 1)[-1] == "conftest.py":
        problems.extend(_conftest_problems(tree, relative, source.splitlines()))
    return sorted(set(problems), key=_line_key)


def _line_key(problem: str) -> tuple[str, int, str]:
    path, _, rest = problem.partition(":")
    number, _, text = rest.partition(":")
    return path, int(number) if number.isdigit() else 0, text


def _aliases(tree: ast.Module) -> dict[str, str]:
    """Local name -> canonical dotted prefix: imports of pytest/unittest and simple assignments of them."""
    aliases = {"pytest": "pytest", "unittest": "unittest"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in {"pytest", "unittest"}:
                    aliases[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module in _IMPORT_MODULES:
            module = _IMPORT_MODULES[node.module]
            for alias in node.names:
                aliases[alias.asname or alias.name] = f"{module}.{alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.module == "_pytest.outcomes":
            for alias in node.names:
                if alias.name in _OUTCOMES:
                    aliases[alias.asname or alias.name] = _OUTCOMES[alias.name]
    # `_skip = pytest.skip`, `_mark = pytest.mark`: follow simple name assignments (twice, for chains).
    assignments = [
        (node.targets[0].id, node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, ast.Name | ast.Attribute)
    ]
    for _ in range(2):
        for name, value in assignments:
            resolved = _resolve(value, aliases)
            if resolved is not None and name not in {"pytest", "unittest"}:
                aliases[name] = resolved
    return aliases


def _dotted(node: ast.expr) -> str | None:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _resolve(node: ast.expr, aliases: dict[str, str]) -> str | None:
    """The canonical dotted name of ``node`` when it starts at a pytest/unittest alias."""
    dotted = _dotted(node)
    if dotted is None:
        return None
    head, _, rest = dotted.partition(".")
    if head not in aliases:
        return None
    return aliases[head] + (f".{rest}" if rest else "")


def _is_skip_test_call(node: ast.Call) -> bool:
    return isinstance(node.func, ast.Attribute) and node.func.attr == "skipTest"


def _has_reason(call: ast.Call, rule: str) -> bool:
    if rule == "none":
        return False
    for keyword in call.keywords:
        if keyword.arg in _REASON_KEYWORDS:
            return _meaningful(keyword.value)
    position = _POSITIONS.get(rule)
    if position is not None and len(call.args) > position:
        return _meaningful(call.args[position])
    return False


def _meaningful(value: ast.expr) -> bool:
    if isinstance(value, ast.Constant):
        return isinstance(value.value, str) and bool(value.value.strip())
    return True  # a variable or f-string: assume it carries a reason (the tests stage checks at run time)


def _conftest_problems(tree: ast.Module, relative: str, lines: list[str]) -> list[str]:
    problems: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in _COLLECT_IGNORE:
            problems.append(f"{relative}:{node.lineno}: {node.id} hides test files from collection")
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name in _COLLECTION_HOOKS:
            # The def line, docstring and body; comments are not in the AST, so look at the source text.
            body = "\n".join(lines[node.lineno - 1 : node.end_lineno or node.lineno])
            if not _ALLOW_HOOK.search(body):
                problems.append(
                    f"{relative}:{node.lineno}: {node.name} is a collection hook (it can drop tests)"
                    f" without `{ALLOW_HOOK_MARKER}`"
                )
    return problems


# --- pytest configuration ------------------------------------------------------------------------


@dataclass
class _PytestConfig:
    file: str  # "pytest.ini" or "pyproject.toml"
    label: str  # "" or " [tool.pytest.ini_options]"
    options: dict[str, object]
    lines: dict[str, int] = field(default_factory=dict)

    def where(self, key: str) -> str:
        """Prefix for problem lines, e.g. ``pytest.ini:7:`` or ``pyproject.toml: [tool.pytest.ini_options]``."""
        line = self.lines.get(key)
        return f"{self.file}:{line}:" if line else f"{self.file}:{self.label}"

    def values(self, key: str) -> list[str]:
        value = self.options.get(key, "")
        if isinstance(value, list):
            return [str(item) for item in value]
        return _tokens(value) if isinstance(value, str) else []

    @property
    def addopts(self) -> str:
        return shlex.join(self.values("addopts"))


def _tokens(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def addopts_problems(addopts: str) -> list[str]:
    """Options in ``addopts`` that deselect, ignore or filter tests, load plugins or skip running tests."""
    tokens = _tokens(addopts)
    found: list[str] = []
    for index, token in enumerate(tokens):
        following = tokens[index + 1] if index + 1 < len(tokens) else ""
        option = token.split("=", 1)[0]
        if option in _HIDING_FLAGS:
            found.append(option)
        elif token.startswith(_HIDING_PREFIXES):
            found.append(option)
        elif token.startswith("--"):
            continue
        elif token in ("-k", "-m") or token.startswith(("-k", "-m")):
            found.append(token[:2])
        elif token == "-p" or token.startswith("-p"):
            plugin = following if token == "-p" else token[2:].lstrip("=")
            if plugin.startswith("no:"):
                found.append("-p no:")
            elif plugin not in BUILTIN_PLUGINS:
                found.append(f"-p {plugin}")
    return list(dict.fromkeys(found))


def coverage_problems(addopts: str, floor: float | None) -> list[str]:
    """Coverage must be measured for ``app`` and enforced at ``floor`` or above (any floor when None)."""
    tokens = _tokens(addopts)
    targets: list[str] = []
    fail_under: str | None = None
    no_cov = cov_config = False
    index = 0
    while index < len(tokens):
        token = tokens[index]
        following = tokens[index + 1] if index + 1 < len(tokens) else None
        if token == "--cov":
            # `--cov` takes an optional value; a bare `--cov` measures everything.
            if following is not None and not following.startswith("-"):
                targets.append(following)
                index += 1
            else:
                targets.append("")
        elif token.startswith("--cov="):
            targets.append(token.split("=", 1)[1])
        elif token == "--cov-fail-under" and following is not None:
            fail_under = following
            index += 1
        elif token.startswith("--cov-fail-under="):
            fail_under = token.split("=", 1)[1]
        elif token == "--no-cov":
            no_cov = True
        elif token.split("=", 1)[0] == "--cov-config":
            cov_config = True
        index += 1

    problems: list[str] = []
    if no_cov:
        problems.append("addopts uses --no-cov (coverage must be measured with --cov=app)")
    if cov_config:
        problems.append("addopts uses --cov-config, which narrows coverage (use the default coverage settings)")
    if not targets:
        problems.append("addopts has no --cov=app (coverage must be measured)")
    elif not any(target.strip("./") in ("", "app") for target in targets):
        problems.append("addopts --cov targets do not include app (use --cov=app)")
    floor_text = f"[tool.fastddd] coverage-floor = {floor:g}" if floor is not None else "required"
    if fail_under is None:
        problems.append(f"addopts has no --cov-fail-under ({floor_text})")
    else:
        try:
            value = float(fail_under)
        except ValueError:
            problems.append(f"addopts --cov-fail-under={fail_under} is not a number")
        else:
            if floor is not None and value < floor:
                problems.append(f"addopts --cov-fail-under={fail_under} is below the floor ({floor_text})")
    return problems


def discovery_problems(config: _PytestConfig, root: Path) -> list[str]:
    """``testpaths``, ``norecursedirs`` and ``python_*`` must keep collecting every test under tests/."""
    problems: list[str] = []
    if "testpaths" in config.options:
        paths = [path.strip().removeprefix("./").rstrip("/") for path in config.values("testpaths")]
        if "tests" not in paths:
            problems.append(f"{config.where('testpaths')} testpaths does not include tests (every test must run)")
    for pattern in config.values("norecursedirs"):
        skipped = _skipped_test_dir(root, pattern)
        if skipped:
            problems.append(f"{config.where('norecursedirs')} norecursedirs pattern {pattern!r} skips {skipped}/")
    for key, defaults in _DISCOVERY_DEFAULTS.items():
        if key in config.options and not set(config.values(key)) & set(defaults):
            problems.append(
                f"{config.where(key)} {key} = {' '.join(config.values(key))} no longer matches {defaults[0]}"
                " (tests would not be collected)"
            )
    return problems


def _skipped_test_dir(root: Path, pattern: str) -> str | None:
    """The first directory under tests/ (or tests/ itself) that ``pattern`` keeps pytest from entering."""
    candidates = ["tests", "tests/contexts"]
    tests_dir = root / "tests"
    if tests_dir.is_dir():
        candidates += sorted(
            path.relative_to(root).as_posix()
            for path in tests_dir.rglob("*")
            if path.is_dir() and "__pycache__" not in path.parts and not path.name.startswith(".")
        )
    for relative in dict.fromkeys(candidates):
        name = relative.rsplit("/", 1)[-1]
        if fnmatch(name, pattern) if "/" not in pattern else fnmatch(f"/{relative}", f"*/{pattern.strip('/')}"):
            return relative
    return None


def read_coverage_floor(root: Path) -> tuple[float | None, list[str]]:
    """``[tool.fastddd] coverage-floor`` (None when not configured) and a problem when it is invalid."""
    data = _pyproject(root)
    value = data.get("tool", {}).get("fastddd", {}).get("coverage-floor")
    if value is None:
        return None, []
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 100:
        return None, [
            f"pyproject.toml: [tool.fastddd] coverage-floor must be 0-100 (the --cov-fail-under floor), got {value!r}"
        ]
    return float(value), []


def _pyproject(root: Path) -> dict:
    path = root / "pyproject.toml"
    if not path.is_file():
        return {}
    try:
        return tomllib.loads(_read(path))
    except tomllib.TOMLDecodeError:
        return {}  # reported by the lint/agent stages


def _ini_config(root: Path) -> tuple[_PytestConfig | None, list[str]]:
    path = root / "pytest.ini"
    if not path.is_file():
        return None, []
    text = _read(path)
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(text)
    except configparser.Error as exc:
        return None, [f"pytest.ini: cannot parse: {exc}"]
    options: dict[str, object] = dict(parser.items("pytest")) if parser.has_section("pytest") else {}
    lines: dict[str, int] = {}
    for number, row in enumerate(text.splitlines(), 1):
        match = re.match(r"\s*([\w-]+)\s*[=:]", row)
        if match and match.group(1) in options and match.group(1) not in lines:
            lines[match.group(1)] = number
    return _PytestConfig("pytest.ini", "", options, lines), []


def _pyproject_configs(root: Path) -> list[_PytestConfig]:
    pytest_table = _pyproject(root).get("tool", {}).get("pytest", {})
    if not isinstance(pytest_table, dict):
        return []
    tables = [(" [tool.pytest.ini_options]", pytest_table.get("ini_options"))]
    native = {key: value for key, value in pytest_table.items() if key != "ini_options"}
    if native:  # pytest 9 native TOML configuration
        tables.append((" [tool.pytest]", native))
    return [_PytestConfig("pyproject.toml", label, table) for label, table in tables if isinstance(table, dict)]


def scan_pytest_config(root: Path) -> list[str]:
    """addopts problems in every pytest config; coverage and discovery problems in the one pytest uses."""
    floor, problems = read_coverage_floor(root)
    ini, ini_problems = _ini_config(root)
    from_pyproject = _pyproject_configs(root)
    problems.extend(ini_problems)

    for source in ([ini] if ini else []) + from_pyproject:
        problems.extend(
            f"{source.where('addopts')} addopts uses {option} (tests must not be hidden from the gate)"
            for option in addopts_problems(source.addopts)
        )
    if (root / "pytest.ini").is_file():
        # pytest reads only pytest.ini then; settings in pyproject.toml would silently do nothing.
        problems.extend(
            f"pyproject.toml:{source.label} is ignored by pytest because pytest.ini exists (put it in pytest.ini)"
            for source in from_pyproject
        )

    if ini_problems:
        return problems  # pytest.ini wins but cannot be read: nothing more to check
    effective = ini or (from_pyproject[0] if from_pyproject else None)
    if effective is None:
        problems.append("pytest.ini: missing (a pytest configuration with --cov=app and --cov-fail-under is required)")
        return problems
    problems.extend(f"{effective.where('addopts')} {p}" for p in coverage_problems(effective.addopts, floor))
    problems.extend(discovery_problems(effective, root))
    return problems


# --- coverage configuration and pragmas ----------------------------------------------------------


def scan_coverage_config(root: Path) -> list[str]:
    """Coverage settings that may leave parts of app/ unmeasured (coverage.py reads all of these files)."""
    problems: list[str] = []
    coverage = _pyproject(root).get("tool", {}).get("coverage", {})
    if isinstance(coverage, dict):
        for section, table in coverage.items():
            if isinstance(table, dict) and section != "paths":
                problems.extend(
                    f"pyproject.toml: [tool.coverage.{section}] {key} narrows coverage"
                    for key in table
                    if key in _NARROWING_KEYS
                )
    for name, prefix in ((".coveragerc", ""), ("setup.cfg", "coverage:"), ("tox.ini", "coverage:")):
        path = root / name
        if not path.is_file():
            continue
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read_string(_read(path))
        except configparser.Error as exc:
            problems.append(f"{name}: cannot parse: {exc}")
            continue
        for section in parser.sections():
            # [paths] maps source locations (its "source" key is a list of paths, not a filter).
            if (prefix and not section.startswith(prefix)) or section.removeprefix(prefix) == "paths":
                continue
            problems.extend(
                f"{name}: [{section}] {key} narrows coverage" for key in parser[section] if key in _NARROWING_KEYS
            )
    return problems


def scan_pragmas(root: Path) -> list[str]:
    """``# pragma: no cover`` / ``no branch`` in app/ without ``# gate: allow-no-cover <reason>``."""
    app = root / "app"
    if not app.is_dir():
        return []
    problems: list[str] = []
    for path in sorted(app.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        lines = _read(path).splitlines()
        for index, line in enumerate(lines):
            if not _PRAGMA.search(line):
                continue
            above = lines[index - 1] if index else ""
            if not (_ALLOW_NO_COVER.search(line) or _ALLOW_NO_COVER.search(above)):
                problems.append(
                    f"{path.relative_to(root).as_posix()}:{index + 1}: pragma excludes code from coverage"
                    f" without `{ALLOW_NO_COVER_MARKER}`"
                )
    return problems
