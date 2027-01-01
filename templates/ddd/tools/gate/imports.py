"""Stage 3: import contracts with ``lint-imports`` (config: ``.importlinter``).

import-linter only sees ``import`` statements, so the stage also fails on dynamic imports of the
project's own modules (``importlib.import_module("app...")``, ``__import__("app...")``) in app/
and main.py: they would hide a dependency from the contracts.
"""

import ast
import re
from pathlib import Path

from tools.gate.model import FAIL, CannotRun, GateContext, StageResult, clip, tail_lines
from tools.gate.proc import is_crash, require_tool, run_tool

TIMEOUT = 180
CONFIG = ".importlinter"
HINT = (
    "move the dependency behind a port in domain/ and wire it in dependencies.py"
    " (contexts must not import each other); do not edit .importlinter"
)
DYNAMIC_HINT = "import app modules with a plain `import`/`from ... import` so the contracts can check them"
_DYNAMIC_FUNCTIONS = frozenset({"import_module", "__import__"})

# "Name BROKEN" or, for a contract with ignored_imports, "Name BROKEN (2 ignored imports)"
_BROKEN = re.compile(r"^(?P<name>\S.*?) BROKEN(?: \(.*\))?$")
# "- app.contexts.order.domain.order -> fastapi (l.3)" (first line of a chain starts with "-")
_IMPORT = re.compile(r"^\s*-?\s*(?P<importer>[\w.]+) -> (?P<imported>[\w.]+) \(l\.(?P<line>\d+)")


def run(ctx: GateContext) -> StageResult:
    dynamic = dynamic_imports(ctx.root)
    dynamic_hint = [DYNAMIC_HINT] if dynamic else []
    if not (ctx.root / CONFIG).is_file():
        missing = [f"{CONFIG}: missing (the import contracts are part of the project)"]
        return StageResult("imports", status=FAIL, locations=dynamic + missing, hint="; ".join(dynamic_hint))
    tool = require_tool("lint-imports")
    result = run_tool([tool, "--no-logo", CONFIG], ctx.root, TIMEOUT, "lint-imports")
    if result.returncode == 0:
        if dynamic:
            return StageResult("imports", status=FAIL, locations=dynamic, hint=DYNAMIC_HINT)
        return StageResult("imports")
    if is_crash(result.output):
        raise CannotRun(f"lint-imports crashed (exit {result.returncode})", tail_lines(result.output))
    # No BROKEN contract but a non-zero exit: a configuration/graph problem it reported in plain words,
    # e.g. "Missing layer in container 'app.contexts.order'".
    locations = parse_broken(result.output, ctx.root) or tail_lines(result.output)
    return StageResult("imports", status=FAIL, locations=dynamic + locations, hint="; ".join([*dynamic_hint, HINT]))


def dynamic_imports(root: Path) -> list[str]:
    """``importlib.import_module("app...")`` / ``__import__("app...")`` calls in app/ and main.py."""
    app = root / "app"
    files = sorted(path for path in app.rglob("*.py") if "__pycache__" not in path.parts) if app.is_dir() else []
    if (root / "main.py").is_file():
        files.append(root / "main.py")
    problems: list[str] = []
    for path in files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig", errors="replace"))
        except SyntaxError:
            continue  # the lint stage reports it
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
            target = node.args[0]
            if (
                name in _DYNAMIC_FUNCTIONS
                and isinstance(target, ast.Constant)
                and isinstance(target.value, str)
                and (target.value == "app" or target.value.startswith("app."))
            ):
                relative = path.relative_to(root).as_posix()
                problems.append(
                    f"{relative}:{node.lineno}: {name}({target.value!r}) hides an import from the contracts"
                )
    return problems


def parse_broken(output: str, root: Path) -> list[str]:
    """``path:line: imports X (contract)`` per offending import, plus contracts without parsed imports."""
    lines = output.splitlines()
    broken = [match.group("name").strip() for line in lines if (match := _BROKEN.match(line.strip()))]
    if not broken:
        return []

    locations: list[str] = []
    reported: set[str] = set()
    current: str | None = None
    for index, line in enumerate(lines):
        stripped = line.strip()
        underline = lines[index + 1].strip() if index + 1 < len(lines) else ""
        if stripped in broken and underline and set(underline) == {"-"}:
            current = stripped
            continue
        match = _IMPORT.match(line)
        if current and match:
            path = module_path(root, match.group("importer"))
            entry = clip(f"{path}:{match.group('line')}: imports {match.group('imported')} ({current})")
            if entry not in locations:
                locations.append(entry)
            reported.add(current)

    for name in broken:
        if name not in reported:
            locations.append(f"contract broken: {name}")
    return locations


def module_path(root: Path, module: str) -> str:
    relative = Path(*module.split("."))
    for candidate in (relative.with_suffix(".py"), relative / "__init__.py"):
        if (root / candidate).is_file():
            return candidate.as_posix()
    return module
