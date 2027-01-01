"""`scaffold context`: a bounded context under app/contexts/, its tests, and its router registration."""

import re

from tools.scaffold import edits
from tools.scaffold.codegen import render
from tools.scaffold.errors import ScaffoldError
from tools.scaffold.names import ContextNames
from tools.scaffold.plan import Plan

ROUTER_PATH = "app/api/router.py"
ROUTERS_START = "# fastddd:routers:start"
ROUTERS_END = "# fastddd:routers:end"

# (path inside app/contexts/<context>/, template); {agg} is the aggregate name.
CONTEXT_FILES = (
    ("__init__.py", "context/__init__.py.tmpl"),
    ("dependencies.py", "context/dependencies.py.tmpl"),
    ("domain/__init__.py", "context/domain/__init__.py.tmpl"),
    ("domain/{agg}.py", "context/domain/aggregate.py.tmpl"),
    ("domain/repository.py", "context/domain/repository.py.tmpl"),
    ("domain/errors.py", "context/domain/errors.py.tmpl"),
    ("application/__init__.py", "context/application/__init__.py.tmpl"),
    ("application/dto.py", "context/application/dto.py.tmpl"),
    ("application/service.py", "context/application/service.py.tmpl"),
    ("infrastructure/__init__.py", "context/infrastructure/__init__.py.tmpl"),
    ("infrastructure/in_memory_repository.py", "context/infrastructure/in_memory_repository.py.tmpl"),
    ("presentation/__init__.py", "context/presentation/__init__.py.tmpl"),
    ("presentation/schemas.py", "context/presentation/schemas.py.tmpl"),
    ("presentation/router.py", "context/presentation/router.py.tmpl"),
)
# (path inside tests/contexts/<context>/, template); no __init__.py, so file names carry the context name.
TEST_FILES = (
    ("test_{ctx}_domain.py", "tests/test_domain.py.tmpl"),
    ("test_{ctx}_service.py", "tests/test_service.py.tmpl"),
    ("test_{ctx}_api.py", "tests/test_api.py.tmpl"),
)

_API_PREFIX = re.compile(r'^api_router\s*=\s*APIRouter\(\s*prefix\s*=\s*"([^"]*)"', re.MULTILINE)


def plan_context(plan: Plan, names: ContextNames) -> str:
    """Add the context to ``plan``; return the URL prefix its routes are served under."""
    ctx = names.context
    context_dir = f"app/contexts/{ctx}"
    if not (plan.root / "app/contexts").is_dir():
        raise ScaffoldError("app/contexts/ not found; is this a FastDDD v2 project?")
    if (plan.root / context_dir).exists():
        raise ScaffoldError(f"context {ctx!r} already exists: {context_dir}/")
    if not (plan.root / ROUTER_PATH).is_file():
        raise ScaffoldError(f"{ROUTER_PATH} not found")
    match = _API_PREFIX.search(plan.read(ROUTER_PATH))
    api_prefix = match.group(1) if match else "/api"
    variables = names.variables(api_prefix)

    for relative, template in CONTEXT_FILES:
        path = f"{context_dir}/{relative.format(agg=names.aggregate)}"
        plan.create(path, render(template, variables, path))
    for relative, template in TEST_FILES:
        path = f"tests/contexts/{ctx}/{relative.format(ctx=ctx)}"
        plan.create(path, render(template, variables, path))
    _register_router(plan, ctx)
    return api_prefix + names.prefix


def _register_router(plan: Plan, ctx: str) -> None:
    """Import the context router and include it between the router markers, both in sorted position."""
    text = plan.read(ROUTER_PATH)
    alias = f"{ctx}_router"
    module, member = f"app.contexts.{ctx}.presentation.router", f"router as {alias}"
    taken = re.search(rf"\bas\s+{alias}\b|^{alias}\s*=", text, re.MULTILINE)
    if taken and not edits.has_import(text, module, member):
        raise ScaffoldError(f"{ROUTER_PATH} already defines {alias}; rename it first")

    text, added_import = edits.add_import(text, module, member, ROUTER_PATH)
    include = f"api_router.include_router({alias})"
    # Any existing include of this router counts, also with extra arguments such as prefix=.
    present = re.compile(rf"\bapi_router\.include_router\(\s*{alias}\s*[,)]")
    text, added_include = edits.add_between_markers(text, ROUTERS_START, ROUTERS_END, include, ROUTER_PATH, present)
    if added_import or added_include:
        plan.update(ROUTER_PATH, text, added_import + added_include)
    if not added_import:
        plan.skipped.append(f"{ROUTER_PATH} already imports {alias}; left as is")
    if not added_include:
        plan.skipped.append(f"{ROUTER_PATH} already includes {alias} between the markers; left as is")
