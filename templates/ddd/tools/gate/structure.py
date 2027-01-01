"""Stage 1: project structure (pure Python, no subprocess).

- project root: Python code only in ``app/``, ``tests/`` and ``tools/``; root modules only
  ``main.py`` (and ``conftest.py``).
- ``app/``: only the allowed entries; every context in ``app/contexts/`` has the canonical layout,
  a context ``__init__.py`` without imports (no re-exports across layers) and tests under
  ``tests/contexts/<context>/``.
- ``app/api/router.py``: only ``api_router`` is an ``APIRouter`` and only it includes routers;
  every context router is imported and included exactly once between the fastddd markers.
- ``main.py``: wires ``api_router`` only; no context imports, no other routers, no routes.
"""

import ast
import keyword
import os
import re
from pathlib import Path

from tools.gate.model import FAIL, GateContext, StageResult

ALLOWED_APP_ENTRIES = frozenset({"__init__.py", "api", "config", "contexts", "platform", "shared", "__pycache__"})
CONTEXT_REQUIRED = (
    "__init__.py",
    "dependencies.py",
    "domain/__init__.py",
    "application/__init__.py",
    "infrastructure/__init__.py",
    "presentation/__init__.py",
    "presentation/router.py",
)
CONTEXT_ALLOWED = frozenset(
    {"__init__.py", "dependencies.py", "domain", "application", "infrastructure", "presentation", "__pycache__"}
)
RESERVED_NAMES = frozenset({"shared", "platform", "api", "config", "contexts", "test", "tests"})
NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")

ROOT_PACKAGES = frozenset({"app", "tests", "tools"})
ROOT_MODULES = frozenset({"main.py", "conftest.py"})
_IGNORED_ROOT_DIRS = frozenset({"__pycache__", "node_modules", "venv", "build", "dist"})

ROUTER_FILE = "app/api/router.py"
START_MARKER = "# fastddd:routers:start"
END_MARKER = "# fastddd:routers:end"
API_ROUTER = "api_router"

MAIN_FILE = "main.py"
_ROUTE_DECORATORS = frozenset(
    {"get", "post", "put", "patch", "delete", "head", "options", "trace", "api_route", "route", "websocket"}
)
_ROUTE_METHODS = frozenset({"add_api_route", "add_api_websocket_route", "add_route", "add_websocket_route"})

HINT = (
    "create contexts with `uv run python -m tools.scaffold context <name>` and keep the canonical layout "
    "(agent/rules/architecture.md)"
)


def run(ctx: GateContext) -> StageResult:
    problems = check_structure(ctx.root)
    if not problems:
        return StageResult("structure")
    return StageResult("structure", status=FAIL, locations=problems, hint=HINT)


def context_name_problem(name: str) -> str | None:
    """Why ``name`` cannot be a context name, or None when it is valid."""
    if not NAME_PATTERN.match(name):
        return "must be snake_case (^[a-z][a-z0-9_]*$)"
    if keyword.iskeyword(name):
        return "is a Python keyword"
    if name in RESERVED_NAMES:
        return "is reserved (" + ", ".join(sorted(RESERVED_NAMES)) + ")"
    return None


def check_structure(root: Path) -> list[str]:
    problems = check_root(root)
    app = root / "app"
    if not app.is_dir():
        return [*problems, "app/: missing (run the gate from the project root)"]

    for entry in _entries(app):
        if entry.name not in ALLOWED_APP_ENTRIES:
            problems.append(
                f"app/{entry.name}: not allowed directly under app/ (allowed: api, config, contexts, platform, shared;"
                " feature code goes in app/contexts/<name>/)"
            )

    contexts_dir = app / "contexts"
    if not contexts_dir.is_dir():
        problems.append("app/contexts/: missing")
        return problems
    if not (contexts_dir / "__init__.py").is_file():
        problems.append("app/contexts/__init__.py: missing")

    contexts: list[str] = []
    for entry in _entries(contexts_dir):
        if entry.name in {"__init__.py", "__pycache__"}:
            continue
        if not entry.is_dir():
            problems.append(f"app/contexts/{entry.name}: only context packages belong in app/contexts/")
            continue
        contexts.append(entry.name)
        problems.extend(_check_context(root, entry))

    problems.extend(check_router(root, contexts))
    problems.extend(check_main(root))
    return problems


def _entries(directory: Path) -> list[Path]:
    # Hidden entries (.DS_Store, .venv, ...) cannot be Python packages; ignore them.
    return sorted(entry for entry in directory.iterdir() if not entry.name.startswith("."))


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def check_root(root: Path) -> list[str]:
    """Python code at the project root lives only in app/, tests/, tools/ and main.py."""
    if not root.is_dir():
        return []
    problems: list[str] = []
    for entry in _entries(root):
        if entry.is_dir():
            if entry.name not in ROOT_PACKAGES and entry.name not in _IGNORED_ROOT_DIRS and _has_python(entry):
                problems.append(
                    f"{entry.name}/: Python code outside app/, tests/ and tools/ (application code belongs in app/)"
                )
        elif entry.suffix == ".py" and entry.name not in ROOT_MODULES:
            problems.append(f"{entry.name}: only main.py belongs at the project root (put code in app/)")
    return problems


def _has_python(directory: Path) -> bool:
    for current, dirnames, filenames in os.walk(directory):
        if (Path(current) / "pyvenv.cfg").is_file():  # a virtualenv
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d != "__pycache__"]
        if any(name.endswith(".py") for name in filenames):
            return True
    return False


def _check_context(root: Path, context_dir: Path) -> list[str]:
    name = context_dir.name
    base = f"app/contexts/{name}"
    problems: list[str] = []

    reason = context_name_problem(name)
    if reason:
        problems.append(f"{base}/: context name '{name}' {reason}")

    for required in CONTEXT_REQUIRED:
        if not (context_dir / required).is_file():
            problems.append(f"{base}/{required}: missing")

    for entry in _entries(context_dir):
        if entry.name not in CONTEXT_ALLOWED:
            problems.append(
                f"{base}/{entry.name}: not part of the context layout (put it inside domain/, application/,"
                " infrastructure/ or presentation/)"
            )

    init = context_dir / "__init__.py"
    if init.is_file():
        problems.extend(_init_imports(init, f"{base}/__init__.py"))

    tests_dir = root / "tests" / "contexts" / name
    if not tests_dir.is_dir() or not any(tests_dir.rglob("test_*.py")):
        problems.append(f"tests/contexts/{name}/: no test_*.py (every context needs its own tests)")
    return problems


def _init_imports(path: Path, relative: str) -> list[str]:
    """A context ``__init__.py`` holds a docstring only: an import there re-exports across layers."""
    try:
        tree = ast.parse(_read(path), filename=relative)
    except SyntaxError as exc:
        return [f"{relative}:{exc.lineno or 0}: syntax error: {exc.msg}"]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) or (isinstance(node, ast.ImportFrom) and node.module != "__future__"):
            return [
                f"{relative}:{node.lineno}: imports in a context __init__.py (no re-exports; import from the layer"
                " modules, wire implementations in dependencies.py)"
            ]
    return []


def check_router(root: Path, contexts: list[str]) -> list[str]:
    """Every context is imported and included once between the markers; only api_router includes routers."""
    path = root / ROUTER_FILE
    if not path.is_file():
        return [f"{ROUTER_FILE}: missing"]
    text = _read(path)
    lines = text.splitlines()
    starts = [number for number, line in enumerate(lines, 1) if line.strip() == START_MARKER]
    ends = [number for number, line in enumerate(lines, 1) if line.strip() == END_MARKER]
    if len(starts) != 1 or len(ends) != 1 or starts[0] > ends[0]:
        return [f"{ROUTER_FILE}: needs exactly one `{START_MARKER}` line followed by one `{END_MARKER}` line"]
    try:
        tree = ast.parse(text, filename=ROUTER_FILE)
    except SyntaxError as exc:
        return [f"{ROUTER_FILE}:{exc.lineno or 0}: syntax error: {exc.msg}"]
    start, end = starts[0], ends[0]
    existing = set(contexts)
    problems: list[str] = []

    # alias -> context, for `from app.contexts.<ctx>.presentation.router import router as <alias>`
    imported: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            modules = [node.module]
        elif isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        else:
            continue
        for module in modules:
            parts = module.split(".")
            if parts[:2] != ["app", "contexts"] or len(parts) < 3:
                continue
            if parts[2] not in existing:
                problems.append(f"{ROUTER_FILE}:{node.lineno}: imports context '{parts[2]}', which does not exist")
                continue
            if isinstance(node, ast.ImportFrom) and parts[3:] == ["presentation", "router"]:
                for alias in node.names:
                    if alias.name == "router":
                        imported[alias.asname or alias.name] = parts[2]

    api_router_calls = {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign | ast.AnnAssign)
        and isinstance(node.value, ast.Call)
        and [target.id for target in _targets(node) if isinstance(target, ast.Name)] == [API_ROUTER]
    }
    calls = sorted((node for node in ast.walk(tree) if isinstance(node, ast.Call)), key=lambda call: call.lineno)
    included: set[str] = set()
    included_contexts: set[str] = set()
    for node in calls:
        if _is_api_router_constructor(node):
            if id(node) not in api_router_calls:
                problems.append(
                    f"{ROUTER_FILE}:{node.lineno}: only `{API_ROUTER}` may be an APIRouter here (no nested routers;"
                    " each context owns its router)"
                )
            continue
        if not (isinstance(node.func, ast.Attribute) and node.func.attr == "include_router"):
            continue
        if not (isinstance(node.func.value, ast.Name) and node.func.value.id == API_ROUTER):
            problems.append(f"{ROUTER_FILE}:{node.lineno}: include_router must be called on {API_ROUTER}")
            continue
        argument = node.args[0] if node.args else None
        name = argument.id if isinstance(argument, ast.Name) else None
        inside = start < node.lineno < end
        if name is not None and name in imported:
            if not inside:
                problems.append(
                    f"{ROUTER_FILE}:{node.lineno}: include_router({name}) must sit between the fastddd:routers markers"
                )
            elif imported[name] in included_contexts:
                problems.append(f"{ROUTER_FILE}:{node.lineno}: context '{imported[name]}' is included more than once")
            else:
                included.add(name)
                included_contexts.add(imported[name])
        elif inside and name is not None:
            problems.append(
                f"{ROUTER_FILE}:{node.lineno}: include line between the markers uses {name}, which is not imported"
                " from an existing app.contexts.<name>.presentation.router"
            )
        elif inside:
            problems.append(
                f"{ROUTER_FILE}:{node.lineno}: include line between the markers does not use a router imported from"
                " an existing app.contexts.<name>.presentation.router"
            )

    for context in contexts:
        aliases = sorted(alias for alias, owner in imported.items() if owner == context)
        if not aliases:
            problems.append(
                f"{ROUTER_FILE}: context '{context}' is not registered (import"
                f" `from app.contexts.{context}.presentation.router import router as {context}_router`)"
            )
        elif not included.intersection(aliases):
            problems.append(
                f"{ROUTER_FILE}: context '{context}' is imported but not included"
                f" (add `{API_ROUTER}.include_router({aliases[0]})` between the markers)"
            )
    return problems


def _targets(node: ast.Assign | ast.AnnAssign) -> list[ast.expr]:
    return node.targets if isinstance(node, ast.Assign) else [node.target]


def _is_api_router_constructor(node: ast.Call) -> bool:
    func = node.func
    return (isinstance(func, ast.Name) and func.id == "APIRouter") or (
        isinstance(func, ast.Attribute) and func.attr == "APIRouter"
    )


def check_main(root: Path) -> list[str]:
    """``main.py`` builds the app and includes ``api_router``; routes and context wiring live elsewhere."""
    path = root / MAIN_FILE
    if not path.is_file():
        return []
    try:
        tree = ast.parse(_read(path), filename=MAIN_FILE)
    except SyntaxError as exc:
        return [f"{MAIN_FILE}:{exc.lineno or 0}: syntax error: {exc.msg}"]
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            for module in _imported_modules(node):
                if module == "app.contexts" or module.startswith("app.contexts."):
                    found.append(
                        (
                            node.lineno,
                            f"imports {module} (main.py includes {API_ROUTER} only; register context routers in"
                            f" {ROUTER_FILE})",
                        )
                    )
                    break
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "include_router":
                argument = node.args[0] if node.args else None
                if not (isinstance(argument, ast.Name) and argument.id == API_ROUTER):
                    found.append(
                        (
                            node.lineno,
                            f"include_router with something other than {API_ROUTER} (register routers in"
                            f" {ROUTER_FILE})",
                        )
                    )
            elif node.func.attr in _ROUTE_METHODS:
                found.append((node.lineno, f"{node.func.attr}() defines a route in main.py"))
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            for decorator in node.decorator_list:
                target = decorator.func if isinstance(decorator, ast.Call) else decorator
                if isinstance(target, ast.Attribute) and target.attr in _ROUTE_DECORATORS:
                    found.append(
                        (
                            decorator.lineno,
                            f"@...{target.attr} defines a route in main.py (endpoints belong in"
                            " app/contexts/<name>/presentation/router.py)",
                        )
                    )
    return [f"{MAIN_FILE}:{line}: {text}" for line, text in sorted(found)]


def _imported_modules(node: ast.Import | ast.ImportFrom) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if node.module is None or node.level:
        return []
    # `from app import contexts` imports app.contexts too.
    return [node.module] + [f"{node.module}.{alias.name}" for alias in node.names]
