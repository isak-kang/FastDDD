"""Helpers for the gate and hook tests: tiny fake project trees (no scaffold dependency)."""

from collections.abc import Iterable
from pathlib import Path

from tools.gate.structure import CONTEXT_REQUIRED, END_MARKER, START_MARKER

TEMPLATE_ROOT = Path(__file__).resolve().parents[2]

APP_PACKAGES = ("app", "app/api", "app/config", "app/contexts", "app/platform", "app/shared")
PYTEST_INI = "[pytest]\ntestpaths = tests\naddopts = --cov=app --cov-fail-under=60 --strict-markers\n"


def write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def router_source(contexts: Iterable[str]) -> str:
    """``app/api/router.py`` with ``contexts`` registered the way the scaffold does it."""
    names = sorted(contexts)
    imports = "".join(
        f"from app.contexts.{name}.presentation.router import router as {name}_router\n" for name in names
    )
    includes = "".join(f"api_router.include_router({name}_router)\n" for name in names)
    return (
        "from fastapi import APIRouter\n\n"
        "from app.api.health import router as health_router\n"
        f"{imports}\n"
        'api_router = APIRouter(prefix="/api")\n\n'
        "api_router.include_router(health_router)\n\n"
        f"{START_MARKER}\n{includes}{END_MARKER}\n"
    )


def make_project(root: Path, contexts: Iterable[str] = (), register: bool = True) -> Path:
    """A project skeleton that passes the structure check, with ``contexts`` in the canonical layout."""
    contexts = list(contexts)
    write(root / "pytest.ini", PYTEST_INI)
    for package in APP_PACKAGES:
        write(root / package / "__init__.py")
    write(root / "app/api/router.py", router_source(contexts if register else []))
    for name in contexts:
        for relative in CONTEXT_REQUIRED:
            write(root / "app/contexts" / name / relative)
        write(root / "tests/contexts" / name / f"test_{name}_api.py", "def test_ok() -> None:\n    assert True\n")
    return root
