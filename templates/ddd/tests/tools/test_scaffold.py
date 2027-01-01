"""Tests for tools/scaffold (the code generator).

Every test works on a copy of the project under tmp_path; the real project is never written. The names used
here (zz_sample_*) are unlikely to exist, so the tests also pass in a project that already has contexts.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tools.scaffold import codegen, plan
from tools.scaffold.cli import main
from tools.scaffold.codegen import join_short_blocks, sort_imports
from tools.scaffold.errors import ScaffoldError
from tools.scaffold.names import MAX_NAME_LENGTH

pytestmark = pytest.mark.tooling

TEMPLATE_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ENTRIES = ("app", "main.py", "pyproject.toml", "pytest.ini", ".importlinter", ".env.example", "docs")
CACHES = shutil.ignore_patterns("__pycache__", ".pytest_cache", ".ruff_cache", ".import_linter_cache", ".coverage")

CONTEXT = "zz_sample_order"
CONTEXT_FILES = {
    "__init__.py",
    "dependencies.py",
    "domain/__init__.py",
    f"domain/{CONTEXT}.py",
    "domain/repository.py",
    "domain/errors.py",
    "application/__init__.py",
    "application/dto.py",
    "application/service.py",
    "infrastructure/__init__.py",
    "infrastructure/in_memory_repository.py",
    "presentation/__init__.py",
    "presentation/schemas.py",
    "presentation/router.py",
}
TEST_FILES = {f"test_{CONTEXT}_domain.py", f"test_{CONTEXT}_service.py", f"test_{CONTEXT}_api.py"}

PRISTINE_ROUTER = """from fastapi import APIRouter

from app.api.health import router as health_router

api_router = APIRouter(prefix="/api")

api_router.include_router(health_router)

# fastddd:routers:start
# fastddd:routers:end
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    for name in PROJECT_ENTRIES:
        source = TEMPLATE_ROOT / name
        if source.is_dir():
            shutil.copytree(source, root / name, ignore=CACHES)
        elif source.is_file():
            shutil.copy2(source, root / name)
    # Shared test setup (conftest.py and helpers) only; the project's own test folders are not needed.
    (root / "tests").mkdir()
    for path in (TEMPLATE_ROOT / "tests").glob("*.py"):
        shutil.copy2(path, root / "tests" / path.name)
    return root


def scaffold(project: Path, *args: str) -> int:
    return main([*args, "--root", str(project)])


def snapshot(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def files_under(directory: Path) -> set[str]:
    return {path.relative_to(directory).as_posix() for path in directory.rglob("*") if path.is_file()}


def remove_line(path: Path, prefix: str) -> None:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join(line for line in lines if not line.strip().startswith(prefix)), encoding="utf-8")


# --- names -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "Order",
        "1order",
        "order-item",
        "order__item",
        "order_",
        "class",
        "match",  # soft keyword
        "none",  # PascalCase would be the keyword None
        "o",  # single letters: ruff E741/E742
        "shared",
        "tests",
        "a" * (MAX_NAME_LENGTH + 1),
    ],
)
def test_invalid_context_name_exits_2_and_writes_nothing(
    project: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    before = snapshot(project)

    assert scaffold(project, "context", name) == 2

    assert snapshot(project) == before
    assert capsys.readouterr().err.startswith("error: ")


@pytest.mark.parametrize(
    "extra",
    [
        ["--aggregate", "OrderLine"],
        ["--aggregate", "a"],  # plural "as" is a keyword
        ["--aggregate", "i"],  # plural "is" is a keyword
        ["--aggregate", "l"],
        ["--aggregate", "true"],  # class True
        ["--aggregate", "false"],
        ["--aggregate", "type"],  # soft keyword from Python 3.12
        ["--aggregate", "repository"],  # would clash with domain/repository.py
        ["--aggregate", f"{CONTEXT}_service"],  # one class name for both the aggregate and the service
        ["--prefix", "orders"],
        ["--prefix", "/orders/"],
        ["--prefix", "/orders/{id}"],
    ],
)
def test_invalid_aggregate_or_prefix_exits_2(project: Path, extra: list[str]) -> None:
    before = snapshot(project)

    assert scaffold(project, "context", CONTEXT, *extra) == 2

    assert snapshot(project) == before


def test_longest_allowed_names_are_accepted(project: Path) -> None:
    assert scaffold(project, "context", "a" * MAX_NAME_LENGTH, "--aggregate", "b" * MAX_NAME_LENGTH) == 0


def test_shortest_allowed_names_are_accepted(project: Path) -> None:
    assert scaffold(project, "context", "zz", "--aggregate", "ab") == 0


def test_rendered_code_that_does_not_compile_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Safety net behind the name rules: a template plus a name that yields invalid Python.
    (tmp_path / "broken.py.tmpl").write_text("class ${Agg}:\n    pass\n", encoding="utf-8")
    monkeypatch.setattr(codegen, "TEMPLATE_DIR", tmp_path)

    with pytest.raises(ScaffoldError, match="would not be valid Python"):
        codegen.render("broken.py.tmpl", {"Agg": "None"}, "app/broken.py")


# --- context -----------------------------------------------------------------------------------------------------


def test_dry_run_writes_nothing(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = snapshot(project)

    assert scaffold(project, "context", CONTEXT, "--dry-run") == 0

    assert snapshot(project) == before
    out = capsys.readouterr().out
    assert "nothing was written" in out
    assert f"app/contexts/{CONTEXT}/presentation/router.py" in out
    assert f"+ api_router.include_router({CONTEXT}_router)" in out


def test_context_generates_the_canonical_layout(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert scaffold(project, "context", CONTEXT) == 0

    assert files_under(project / "app/contexts" / CONTEXT) == CONTEXT_FILES
    assert files_under(project / "tests/contexts" / CONTEXT) == TEST_FILES
    assert "uv run python -m tools.gate" in capsys.readouterr().out.splitlines()[-1]


def test_aggregate_and_prefix_options(project: Path) -> None:
    assert scaffold(project, "context", "zz_sample_people", "--aggregate", "person", "--prefix", "/v1/people") == 0

    context = project / "app/contexts/zz_sample_people"
    assert (context / "domain/person.py").is_file()
    router = (context / "presentation/router.py").read_text(encoding="utf-8")
    assert 'router = APIRouter(prefix="/v1/people", tags=["zz_sample_people"])' in router
    assert "async def list_persons(" in router
    api_test = (project / "tests/contexts/zz_sample_people/test_zz_sample_people_api.py").read_text(encoding="utf-8")
    assert '/v1/people"' in api_test


def test_router_registration_is_sorted_between_markers(project: Path) -> None:
    router = project / "app/api/router.py"
    router.write_text(PRISTINE_ROUTER, encoding="utf-8")

    assert scaffold(project, "context", "zz_sample_order") == 0
    assert scaffold(project, "context", "zz_sample_billing") == 0

    assert router.read_text(encoding="utf-8") == (
        "from fastapi import APIRouter\n"
        "\n"
        "from app.api.health import router as health_router\n"
        "from app.contexts.zz_sample_billing.presentation.router import router as zz_sample_billing_router\n"
        "from app.contexts.zz_sample_order.presentation.router import router as zz_sample_order_router\n"
        "\n"
        'api_router = APIRouter(prefix="/api")\n'
        "\n"
        "api_router.include_router(health_router)\n"
        "\n"
        "# fastddd:routers:start\n"
        "api_router.include_router(zz_sample_billing_router)\n"
        "api_router.include_router(zz_sample_order_router)\n"
        "# fastddd:routers:end\n"
    )


def test_existing_context_is_refused(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert scaffold(project, "context", CONTEXT) == 0
    before = snapshot(project)

    assert scaffold(project, "context", CONTEXT) == 2

    assert snapshot(project) == before
    assert "already exists" in capsys.readouterr().err


def test_existing_test_file_is_never_overwritten(project: Path) -> None:
    existing = project / "tests/contexts" / CONTEXT / f"test_{CONTEXT}_api.py"
    existing.parent.mkdir(parents=True)
    existing.write_text("# mine\n", encoding="utf-8")
    before = snapshot(project)

    assert scaffold(project, "context", CONTEXT) == 2

    assert snapshot(project) == before


@pytest.mark.parametrize("marker", ["# fastddd:routers:start", "# fastddd:routers:end"])
def test_missing_router_marker_exits_2_and_writes_nothing(
    project: Path, marker: str, capsys: pytest.CaptureFixture[str]
) -> None:
    remove_line(project / "app/api/router.py", marker)
    before = snapshot(project)

    assert scaffold(project, "context", CONTEXT) == 2

    assert snapshot(project) == before
    assert marker in capsys.readouterr().err


def test_failed_write_is_rolled_back(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = snapshot(project)
    real_write_text = Path.write_text
    calls: list[Path] = []

    def fail_once_on_router(self: Path, *args: object, **kwargs: object) -> int:
        if self.name == "router.py" and self.parent.name == "api" and not calls:
            calls.append(self)
            raise OSError("disk full")
        return real_write_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_once_on_router)

    assert scaffold(project, "context", CONTEXT) == 1

    assert calls
    assert snapshot(project) == before
    assert not (project / "app/contexts" / CONTEXT).exists()
    assert not (project / "tests/contexts" / CONTEXT).exists()


def test_read_only_file_is_refused_before_anything_is_written(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real_access = plan.os.access

    def router_is_read_only(path: object, mode: int) -> bool:
        return Path(str(path)).name != "router.py" and real_access(path, mode)

    monkeypatch.setattr(plan.os, "access", router_is_read_only)
    before = snapshot(project)

    assert scaffold(project, "context", CONTEXT) == 2

    assert snapshot(project) == before
    assert not (project / "app/contexts" / CONTEXT).exists()
    assert "app/api/router.py is not writable" in capsys.readouterr().err


def test_undo_continues_past_a_step_that_fails(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Writing router.py always fails and one created file cannot be removed: everything else is undone."""
    real_unlink = Path.unlink
    stuck = project / "app/contexts" / CONTEXT / "dependencies.py"

    def write_fails(self: Path, *args: object, **kwargs: object) -> int:
        raise PermissionError(13, "Permission denied", str(self))

    def unlink_except_stuck(self: Path, missing_ok: bool = False) -> None:
        if self == stuck:
            raise PermissionError(13, "Permission denied", str(self))
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "write_text", write_fails)
    monkeypatch.setattr(Path, "unlink", unlink_except_stuck)
    before = snapshot(project)

    assert scaffold(project, "context", CONTEXT) == 1

    after = snapshot(project)
    assert set(after) - set(before) == {f"app/contexts/{CONTEXT}/dependencies.py"}
    assert {path: after[path] for path in before} == before  # router.py untouched, nothing else left
    assert not (project / "tests/contexts" / CONTEXT).exists()
    err = capsys.readouterr().err
    assert "could not be undone" in err
    assert f"app/contexts/{CONTEXT}/dependencies.py (created; could not remove it" in err
    assert f"app/contexts/{CONTEXT}/ (created" not in err  # its directory is not reported twice
    assert "app/api/router.py" not in err.split("could not be undone", 1)[1]  # the failed write changed nothing


def test_utf8_bom_is_accepted_and_kept(project: Path) -> None:
    bom = b"\xef\xbb\xbf"
    for path in ("app/api/router.py", "app/config/settings.py"):
        target = project / path
        target.write_bytes(bom + target.read_bytes())

    assert scaffold(project, "context", CONTEXT) == 0
    assert scaffold(project, "config", "zz_sample_cache") == 0

    router = (project / "app/api/router.py").read_bytes()
    settings = (project / "app/config/settings.py").read_bytes()
    assert router.startswith(bom) and not router.startswith(bom * 2)
    assert f"api_router.include_router({CONTEXT}_router)".encode() in router
    assert settings.startswith(bom) and b"zz_sample_cache=ZzSampleCacheConfig()," in settings


@pytest.mark.parametrize(
    "existing",
    [
        f'api_router.include_router({CONTEXT}_router, prefix="/legacy")',
        f"api_router.include_router(\n    {CONTEXT}_router,\n    tags=['legacy'],\n)",
    ],
)
def test_include_with_extra_arguments_is_not_added_twice(
    project: Path, existing: str, capsys: pytest.CaptureFixture[str]
) -> None:
    router = project / "app/api/router.py"
    text = router.read_text(encoding="utf-8")
    text = text.replace(
        "from app.api.health import router as health_router\n",
        "from app.api.health import router as health_router\n"
        f"from app.contexts.{CONTEXT}.presentation.router import router as {CONTEXT}_router\n",
    ).replace("# fastddd:routers:start\n", f"# fastddd:routers:start\n{existing}\n")
    router.write_text(text, encoding="utf-8")

    assert scaffold(project, "context", CONTEXT) == 0

    assert router.read_text(encoding="utf-8") == text
    assert f"already includes {CONTEXT}_router" in capsys.readouterr().out


def test_root_is_found_from_a_subdirectory(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(project / "app" / "api")

    assert main(["context", CONTEXT, "--dry-run"]) == 0


def test_root_without_project_files_exits_2(tmp_path: Path) -> None:
    assert main(["context", CONTEXT, "--root", str(tmp_path)]) == 2


# --- config ------------------------------------------------------------------------------------------------------


def test_config_component_is_wired_everywhere(project: Path) -> None:
    assert scaffold(project, "config", "zz_sample_cache") == 0

    component = (project / "app/config/components/zz_sample_cache.py").read_text(encoding="utf-8")
    assert "class ZzSampleCacheConfig(BaseConfig):" in component
    assert '    zz_sample_cache_url: str = ""' in component
    assert ".env.example" in component and "docs/environment.md" in component

    settings = (project / "app/config/settings.py").read_text(encoding="utf-8").splitlines()
    component_imports = [line for line in settings if line.startswith("from app.config.components.")]
    assert component_imports == sorted(component_imports)
    assert "from app.config.components.zz_sample_cache import ZzSampleCacheConfig" in component_imports
    fields = next(i for i, line in enumerate(settings) if "# fastddd:settings-fields" in line)
    init = next(i for i, line in enumerate(settings) if "# fastddd:settings-init" in line)
    assert settings[fields - 1] == "    zz_sample_cache: ZzSampleCacheConfig"
    assert settings[init - 1] == "        zz_sample_cache=ZzSampleCacheConfig(),"

    assert (project / ".env.example").read_text(encoding="utf-8").endswith("\nZZ_SAMPLE_CACHE_URL=\n")
    doc = (project / "docs/environment.md").read_text(encoding="utf-8").splitlines()
    row = next(i for i, line in enumerate(doc) if line.startswith("| `ZZ_SAMPLE_CACHE_URL` |"))
    assert doc[row - 1].startswith("|")  # appended to the existing table


def test_config_dry_run_writes_nothing(project: Path) -> None:
    before = snapshot(project)

    assert scaffold(project, "config", "zz_sample_cache", "--dry-run") == 0

    assert snapshot(project) == before


@pytest.mark.parametrize("name", ["app", "base", "model_cache", "ZzSampleCache"])
def test_existing_or_invalid_config_is_refused(project: Path, name: str) -> None:
    before = snapshot(project)

    assert scaffold(project, "config", name) == 2

    assert snapshot(project) == before


def test_second_config_with_the_same_name_is_refused(project: Path) -> None:
    assert scaffold(project, "config", "zz_sample_cache") == 0

    assert scaffold(project, "config", "zz_sample_cache") == 2


def test_missing_settings_marker_exits_2_and_writes_nothing(project: Path) -> None:
    remove_line(project / "app/config/settings.py", "# fastddd:settings-init")
    before = snapshot(project)

    assert scaffold(project, "config", "zz_sample_cache") == 2

    assert snapshot(project) == before


# --- rendering ---------------------------------------------------------------------------------------------------


def test_imports_are_sorted_like_ruff_and_wrapped_when_long() -> None:
    long_name = "VeryLong" * 14
    source = "\n".join(
        [
            "from app.contexts.order_item.x import B",
            "from app.contexts.item10.x import C",
            f"from app.contexts.order.x import {long_name}, A",
            "from app.contexts.item2.x import D",
        ]
    )

    assert sort_imports(source).split("\n") == [
        "from app.contexts.item2.x import D",
        "from app.contexts.item10.x import C",
        "from app.contexts.order.x import (",
        "    A,",
        f"    {long_name},",
        ")",
        "from app.contexts.order_item.x import B",
    ]


def test_exploded_blocks_are_joined_only_when_they_fit() -> None:
    short = "def f(\n    a: int,\n    b: int,\n) -> int:"
    long = f"def f(\n    {'a' * 100}: int,\n    b: int,\n) -> int:"

    assert join_short_blocks(short) == "def f(a: int, b: int) -> int:"
    assert join_short_blocks(long) == long


# --- end to end --------------------------------------------------------------------------------------------------


def _tool(name: str) -> str:
    """A tool installed next to the running interpreter (the project's virtualenv)."""
    found = shutil.which(name, path=str(Path(sys.executable).parent))
    assert found, f"{name} not found next to {sys.executable}; run `uv sync --extra dev`"
    return found


def _run(command: list[str], cwd: Path) -> None:
    # Coverage/pytest variables of this run must not leak into the nested pytest run.
    env = {key: value for key, value in os.environ.items() if not key.startswith(("COV_CORE_", "PYTEST_"))}
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, f"{' '.join(command)} failed:\n{result.stdout}\n{result.stderr}"


def test_generated_code_passes_lint_import_contracts_and_its_tests(project: Path) -> None:
    longest = "s" * MAX_NAME_LENGTH
    contexts = [CONTEXT, longest, "zz_sample_catalog"]
    # Through `python -m` once, so the package entry point is covered too.
    _run([sys.executable, "-m", "tools.scaffold", "context", CONTEXT, "--root", str(project)], cwd=TEMPLATE_ROOT)
    # The longest name wraps its router import; the next registration must still land in sorted order.
    assert scaffold(project, "context", longest, "--aggregate", "t" * MAX_NAME_LENGTH) == 0
    assert scaffold(project, "context", "zz_sample_catalog", "--aggregate", "category") == 0
    assert scaffold(project, "config", "zz_sample_cache") == 0

    generated = [
        "app/api/router.py",
        "app/config/settings.py",
        "app/config/components/zz_sample_cache.py",
        *(f"app/contexts/{name}" for name in contexts),
        *(f"tests/contexts/{name}" for name in contexts),
    ]
    _run([_tool("ruff"), "check", *generated], cwd=project)
    _run([_tool("ruff"), "format", "--check", *generated], cwd=project)
    _run([_tool("lint-imports")], cwd=project)
    # Only the generated tests run here, with coverage measured on the generated contexts.
    coverage = [f"--cov=app.contexts.{name}" for name in contexts]
    tests = [f"tests/contexts/{name}" for name in contexts]
    pytest_options = ["-q", "-p", "no:cacheprovider", "-o", "addopts=", "--strict-markers", "--cov-fail-under=90"]
    _run([_tool("pytest"), *pytest_options, *coverage, *tests], cwd=project)
    _run([sys.executable, "-c", "import main"], cwd=project)
