"""Every contract in .importlinter catches a violation (PRD success metric).

The template's ``app/`` (without its contexts) and ``.importlinter`` are copied to a temporary
project, two minimal hand-written contexts are added (``order`` and ``billing``; this test does not
depend on the scaffold), ``lint-imports`` must pass, and then one violating import per contract
must break exactly that contract.
"""

import configparser
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.tools.gate_helpers import TEMPLATE_ROOT, write
from tools.gate.proc import find_tool

pytestmark = pytest.mark.tooling

CONTEXT_FILES = {
    "__init__.py": "",
    "dependencies.py": """\
from functools import lru_cache

from app.contexts.{ctx}.application.service import {Ctx}Service
from app.contexts.{ctx}.domain.repository import {Ctx}Repository
from app.contexts.{ctx}.infrastructure.in_memory_repository import InMemory{Ctx}Repository


@lru_cache
def get_{ctx}_repository() -> {Ctx}Repository:
    return InMemory{Ctx}Repository()


def get_{ctx}_service() -> {Ctx}Service:
    return {Ctx}Service(get_{ctx}_repository())
""",
    "domain/__init__.py": "",
    "domain/{ctx}.py": """\
from dataclasses import dataclass


@dataclass
class {Ctx}:
    id: str
    name: str
""",
    "domain/repository.py": """\
from abc import ABC, abstractmethod

from app.contexts.{ctx}.domain.{ctx} import {Ctx}


class {Ctx}Repository(ABC):
    @abstractmethod
    def get(self, item_id: str) -> {Ctx} | None: ...

    @abstractmethod
    def save(self, item: {Ctx}) -> None: ...
""",
    "domain/errors.py": """\
from enum import Enum

from app.shared.exceptions import DomainError


class {Ctx}ErrorCode(Enum):
    NOT_FOUND = (404, "{CTX}_001", "{Ctx} not found.")


class {Ctx}Error(DomainError):
    pass
""",
    "application/__init__.py": "",
    "application/dto.py": """\
from dataclasses import dataclass


@dataclass
class {Ctx}Dto:
    id: str
    name: str
""",
    "application/service.py": """\
from app.contexts.{ctx}.application.dto import {Ctx}Dto
from app.contexts.{ctx}.domain.errors import {Ctx}Error, {Ctx}ErrorCode
from app.contexts.{ctx}.domain.repository import {Ctx}Repository


class {Ctx}Service:
    def __init__(self, repository: {Ctx}Repository) -> None:
        self._repository = repository

    def get(self, item_id: str) -> {Ctx}Dto:
        item = self._repository.get(item_id)
        if item is None:
            raise {Ctx}Error({Ctx}ErrorCode.NOT_FOUND)
        return {Ctx}Dto(id=item.id, name=item.name)
""",
    "infrastructure/__init__.py": "",
    "infrastructure/in_memory_repository.py": """\
from app.contexts.{ctx}.domain.{ctx} import {Ctx}
from app.contexts.{ctx}.domain.repository import {Ctx}Repository


class InMemory{Ctx}Repository({Ctx}Repository):
    def __init__(self) -> None:
        self._items: dict[str, {Ctx}] = {}

    def get(self, item_id: str) -> {Ctx} | None:
        return self._items.get(item_id)

    def save(self, item: {Ctx}) -> None:
        self._items[item.id] = item
""",
    "presentation/__init__.py": "",
    "presentation/schemas.py": """\
from pydantic import BaseModel


class {Ctx}Response(BaseModel):
    id: str
    name: str
""",
    "presentation/router.py": """\
from typing import Annotated

from fastapi import APIRouter, Depends

from app.contexts.{ctx}.application.service import {Ctx}Service
from app.contexts.{ctx}.dependencies import get_{ctx}_service
from app.contexts.{ctx}.presentation.schemas import {Ctx}Response
from app.shared.response.api_response import ApiResponse

router = APIRouter(prefix="/{ctx}s", tags=["{ctx}"])


@router.get("/{item_id}")
def get_{ctx}(item_id: str, service: Annotated[{Ctx}Service, Depends(get_{ctx}_service)]) -> ApiResponse[{Ctx}Response]:
    dto = service.get(item_id)
    return ApiResponse.ok({Ctx}Response(id=dto.id, name=dto.name))
""",
}

CONTEXTS = ("order", "billing")

# contract id -> (file to change, violating import). Shared/platform samples go into new modules so that
# no context reaches them indirectly (which would also, and correctly, break context independence).
VIOLATIONS = {
    "context-layers": ("app/contexts/order/domain/order.py", "from app.contexts.order.application import service"),
    # A new module: in service.py the presentation router would reach infrastructure through it as well.
    "application-no-infrastructure": (
        "app/contexts/order/application/extra.py",
        "from app.contexts.order.infrastructure import in_memory_repository",
    ),
    "presentation-no-infrastructure": (
        "app/contexts/order/presentation/router.py",
        "from app.contexts.order.infrastructure import in_memory_repository",
    ),
    "domain-framework-free": ("app/contexts/order/domain/order.py", "import fastapi"),
    "infrastructure-not-upward": (
        "app/contexts/order/infrastructure/in_memory_repository.py",
        "from app.contexts.order.presentation import schemas",
    ),
    "contexts-independent": ("app/contexts/order/domain/order.py", "from app.contexts.billing.domain import billing"),
    "shared-no-contexts": ("app/shared/leak.py", "from app.contexts.order.domain import order"),
    "platform-no-contexts": ("app/platform/persistence/leak.py", "from app.contexts.order.domain import order"),
}

# More forbidden targets of the same contracts (wildcards, app.platform, app.config). New modules again, so
# that nothing else imports them and only the named contract can break.
EXTRA_VIOLATIONS = {
    "application imports presentation": (
        "context-layers",
        "app/contexts/order/application/extra.py",
        "from app.contexts.order.presentation import schemas",
    ),
    "domain imports its infrastructure": (
        "domain-framework-free",
        "app/contexts/order/domain/extra.py",
        "from app.contexts.order.infrastructure import in_memory_repository",
    ),
    "domain imports config": (
        "domain-framework-free",
        "app/contexts/order/domain/extra.py",
        "from app.config import settings",
    ),
    "application imports platform": (
        "application-no-infrastructure",
        "app/contexts/order/application/extra.py",
        "from app.platform import persistence",
    ),
    "presentation imports platform": (
        "presentation-no-infrastructure",
        "app/contexts/order/presentation/extra.py",
        "from app.platform import persistence",
    ),
    "shared imports api": ("shared-no-contexts", "app/shared/leak.py", "from app.api import health"),
}

# Indirect routes: presentation may reach infrastructure only through dependencies.py, never through a
# helper module elsewhere or a re-export in the context package. label -> (contract, [(file, import), ...])
CHAINED_VIOLATIONS = {
    "presentation reaches infrastructure through a config helper": (
        "presentation-no-infrastructure",
        [
            ("app/config/order_wiring.py", "from app.contexts.order.infrastructure import in_memory_repository"),
            ("app/contexts/order/presentation/extra.py", "from app.config import order_wiring"),
        ],
    ),
    "presentation reaches infrastructure through an api helper": (
        "presentation-no-infrastructure",
        [
            ("app/api/order_wiring.py", "from app.contexts.order.infrastructure import in_memory_repository"),
            ("app/contexts/order/presentation/extra.py", "from app.api import order_wiring"),
        ],
    ),
    "presentation reaches infrastructure through a context re-export": (
        "presentation-no-infrastructure",
        [
            ("app/contexts/order/__init__.py", "from app.contexts.order.infrastructure import in_memory_repository"),
            ("app/contexts/order/presentation/extra.py", "from app.contexts.order import in_memory_repository"),
        ],
    ),
}

SAMPLES = [
    *(pytest.param(contract, [(path, line)], id=contract) for contract, (path, line) in sorted(VIOLATIONS.items())),
    *(pytest.param(contract, [(path, line)], id=label) for label, (contract, path, line) in EXTRA_VIOLATIONS.items()),
    *(pytest.param(contract, injections, id=label) for label, (contract, injections) in CHAINED_VIOLATIONS.items()),
]

# "Name KEPT", "Name BROKEN", with "(2 ignored imports)" appended for contracts with ignored_imports.
_STATUS = re.compile(r"^(?P<name>\S.*?) (?P<status>KEPT|BROKEN)(?: \(.*\))?$")


def read_contracts() -> dict[str, str]:
    """Contract id -> contract name, from the template's .importlinter."""
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(TEMPLATE_ROOT / ".importlinter", encoding="utf-8")
    prefix = "importlinter:contract:"
    return {
        section[len(prefix) :]: parser.get(section, "name")
        for section in parser.sections()
        if section.startswith(prefix)
    }


def lint_imports(root: Path) -> tuple[int, dict[str, str], str]:
    """Run lint-imports in ``root``: exit code, contract name -> KEPT/BROKEN, full output."""
    tool = find_tool("lint-imports")
    if tool is None:
        pytest.fail("lint-imports not found; run `uv sync --extra dev`")
    env = os.environ | {"NO_COLOR": "1", "COLUMNS": "250", "TERM": "dumb"}
    result = subprocess.run(
        [tool, "--no-logo", "--no-cache", ".importlinter"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    output = result.stdout + result.stderr
    statuses = {
        match["name"]: match["status"] for line in output.splitlines() if (match := _STATUS.match(line.strip()))
    }
    return result.returncode, statuses, output


def add_context(root: Path, ctx: str) -> None:
    names = {"{ctx}": ctx, "{Ctx}": ctx.capitalize(), "{CTX}": ctx.upper()}
    for relative, source in CONTEXT_FILES.items():
        for placeholder, value in names.items():
            relative, source = relative.replace(placeholder, value), source.replace(placeholder, value)
        write(root / "app/contexts" / ctx / relative, source)


def register_routers(root: Path, contexts: tuple[str, ...]) -> None:
    router = root / "app/api/router.py"
    text = router.read_text(encoding="utf-8")
    imports = "".join(f"from app.contexts.{c}.presentation.router import router as {c}_router\n" for c in contexts)
    includes = "".join(f"api_router.include_router({c}_router)\n" for c in contexts)
    text = text.replace(
        "from app.api.health import router as health_router\n",
        f"from app.api.health import router as health_router\n{imports}",
    )
    text = text.replace("# fastddd:routers:start\n", f"# fastddd:routers:start\n{includes}")
    router.write_text(text, encoding="utf-8")


def _ignore_existing_contexts(directory: str, names: list[str]) -> set[str]:
    ignored = {"__pycache__"}
    if Path(directory).as_posix().endswith("app/contexts"):
        ignored |= {name for name in names if name != "__init__.py"}
    return ignored


@pytest.fixture(scope="module")
def valid_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("contracts") / "project"
    shutil.copytree(TEMPLATE_ROOT / "app", root / "app", ignore=_ignore_existing_contexts)
    shutil.copy(TEMPLATE_ROOT / ".importlinter", root / ".importlinter")
    for ctx in CONTEXTS:
        add_context(root, ctx)
    register_routers(root, CONTEXTS)
    return root


def test_every_contract_has_a_violation_sample() -> None:
    assert sorted(VIOLATIONS) == sorted(read_contracts())


def test_valid_project_keeps_every_contract(valid_project: Path) -> None:
    code, statuses, output = lint_imports(valid_project)

    assert code == 0, output
    assert statuses == {name: "KEPT" for name in read_contracts().values()}, output


@pytest.mark.parametrize(("contract", "injections"), SAMPLES)
def test_violation_breaks_exactly_its_contract(
    valid_project: Path, tmp_path: Path, contract: str, injections: list[tuple[str, str]]
) -> None:
    root = tmp_path / "project"
    shutil.copytree(valid_project, root)
    for relative, violation in injections:
        target = root / relative
        original = target.read_text(encoding="utf-8") if target.exists() else ""
        target.write_text(f"{violation}  # injected violation\n{original}", encoding="utf-8")

    code, statuses, output = lint_imports(root)

    name = read_contracts()[contract]
    assert code != 0, output
    assert statuses.get(name) == "BROKEN", output
    assert [broken for broken, status in statuses.items() if status == "BROKEN"] == [name], output
