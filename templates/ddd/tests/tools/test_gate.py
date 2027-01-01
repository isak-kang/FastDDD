"""tools.gate: structure rules, test-integrity detector, token estimate, output format, exit codes."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.tools.gate_helpers import TEMPLATE_ROOT, make_project, write
from tools.gate import agent, imports, integrity, lint, proc, runner, structure, testrun
from tools.gate.imports import parse_broken
from tools.gate.model import ERROR, FAIL, MAX_LINE, CannotRun, GateContext, GateReport, StageResult
from tools.gate.proc import ToolRun
from tools.gate.runner import render, render_stage, run_gate

pytestmark = pytest.mark.tooling


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "tools.gate", *args],
        cwd=TEMPLATE_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


# --- structure -------------------------------------------------------------------------------


def test_empty_project_passes(tmp_path: Path) -> None:
    assert structure.check_structure(make_project(tmp_path)) == []


def test_canonical_contexts_pass(tmp_path: Path) -> None:
    assert structure.check_structure(make_project(tmp_path, ["order", "billing"])) == []


def test_missing_app_fails(tmp_path: Path) -> None:
    assert structure.check_structure(tmp_path) == ["app/: missing (run the gate from the project root)"]


@pytest.mark.parametrize("entry", ["domain/__init__.py", "models.py", "services/__init__.py"])
def test_unknown_entry_under_app_fails(tmp_path: Path, entry: str) -> None:
    root = make_project(tmp_path)
    write(root / "app" / entry)

    problems = structure.check_structure(root)

    assert len(problems) == 1
    assert problems[0].startswith(f"app/{entry.split('/')[0]}: not allowed directly under app/")


def test_hidden_entries_are_ignored(tmp_path: Path) -> None:
    root = make_project(tmp_path, ["order"])
    write(root / "app/.DS_Store")
    write(root / "app/contexts/order/.keep")

    assert structure.check_structure(root) == []


@pytest.mark.parametrize("missing", structure.CONTEXT_REQUIRED)
def test_missing_required_context_file_fails(tmp_path: Path, missing: str) -> None:
    root = make_project(tmp_path, ["order"])
    (root / "app/contexts/order" / missing).unlink()

    assert f"app/contexts/order/{missing}: missing" in structure.check_structure(root)


@pytest.mark.parametrize("entry", ["utils.py", "services/__init__.py", "models.py"])
def test_extra_entry_in_context_fails(tmp_path: Path, entry: str) -> None:
    root = make_project(tmp_path, ["order"])
    write(root / "app/contexts/order" / entry)

    problems = structure.check_structure(root)

    assert len(problems) == 1
    assert problems[0].startswith(f"app/contexts/order/{entry.split('/')[0]}: not part of the context layout")


def test_stray_module_in_contexts_fails(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    write(root / "app/contexts/helpers.py")

    assert structure.check_structure(root) == ["app/contexts/helpers.py: only context packages belong in app/contexts/"]


@pytest.mark.parametrize("name", ["Order", "1order", "order-items", "class", "shared", "platform", "api", "tests"])
def test_invalid_context_name_fails(tmp_path: Path, name: str) -> None:
    root = make_project(tmp_path, [name], register=False)

    problems = structure.check_structure(root)

    assert any(problem.startswith(f"app/contexts/{name}/: context name '{name}'") for problem in problems)


@pytest.mark.parametrize("name", ["order", "order_item", "v2_orders", "match"])
def test_valid_context_names(name: str) -> None:
    assert structure.context_name_problem(name) is None


def test_unregistered_context_fails(tmp_path: Path) -> None:
    root = make_project(tmp_path, ["order"], register=False)

    problems = structure.check_structure(root)

    assert len(problems) == 1
    assert "context 'order' is not registered" in problems[0]


def test_imported_but_not_included_context_fails(tmp_path: Path) -> None:
    root = make_project(tmp_path, ["order"])
    router = root / "app/api/router.py"
    router.write_text(router.read_text().replace("api_router.include_router(order_router)\n", ""))

    problems = structure.check_structure(root)

    assert len(problems) == 1
    assert "context 'order' is imported but not included" in problems[0]


def test_include_outside_the_markers_fails(tmp_path: Path) -> None:
    root = make_project(tmp_path, ["order"])
    router = root / "app/api/router.py"
    text = router.read_text().replace("api_router.include_router(order_router)\n", "")
    router.write_text(text + "api_router.include_router(order_router)\n")

    problems = structure.check_structure(root)

    assert any("include_router(order_router) must sit between the fastddd:routers markers" in p for p in problems)


def test_router_lines_for_a_missing_context_fail(tmp_path: Path) -> None:
    root = make_project(tmp_path, ["order"])
    shutil.rmtree(root / "app/contexts/order")

    problems = structure.check_structure(root)

    assert any("imports context 'order', which does not exist" in problem for problem in problems)
    assert any("include line between the markers" in problem for problem in problems)


def test_missing_markers_fail(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    router = root / "app/api/router.py"
    router.write_text(router.read_text().replace(structure.START_MARKER + "\n", ""))

    problems = structure.check_structure(root)

    assert problems == [
        f"app/api/router.py: needs exactly one `{structure.START_MARKER}` line followed by one"
        f" `{structure.END_MARKER}` line"
    ]


def test_context_without_tests_fails(tmp_path: Path) -> None:
    root = make_project(tmp_path, ["order"])
    shutil.rmtree(root / "tests/contexts/order")

    assert structure.check_structure(root) == [
        "tests/contexts/order/: no test_*.py (every context needs its own tests)"
    ]


@pytest.mark.parametrize("entry", ["lib/web.py", "scripts/tool/run.py", "helpers.py", "app.py"])
def test_python_outside_app_tests_and_tools_fails(tmp_path: Path, entry: str) -> None:
    root = make_project(tmp_path)
    write(root / entry, "VALUE = 1\n")

    problems = structure.check_structure(root)

    assert len(problems) == 1
    assert problems[0].startswith(entry.split("/")[0] + ("/: Python code outside" if "/" in entry else ": only main"))


def test_root_main_conftest_and_non_python_dirs_are_allowed(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    for entry in ("main.py", "conftest.py", "docs/guide.md", ".venv/lib/x.py", "tools/gate/run.py", "agent/a.md"):
        write(root / entry)
    write(root / "venvs/py311/pyvenv.cfg")
    write(root / "venvs/py311/lib/site.py")

    assert structure.check_structure(root) == []


def test_imports_in_a_context_init_fail(tmp_path: Path) -> None:
    root = make_project(tmp_path, ["order"])
    write(
        root / "app/contexts/order/__init__.py",
        '"""Order."""\n\nfrom app.contexts.order.infrastructure import repo\n\n__all__ = ["repo"]\n',
    )

    assert structure.check_structure(root) == [
        "app/contexts/order/__init__.py:3: imports in a context __init__.py (no re-exports; import from the layer"
        " modules, wire implementations in dependencies.py)"
    ]


def test_docstring_and_future_import_in_a_context_init_pass(tmp_path: Path) -> None:
    root = make_project(tmp_path, ["order"])
    write(root / "app/contexts/order/__init__.py", '"""Order context."""\n\nfrom __future__ import annotations\n')

    assert structure.check_structure(root) == []


def test_files_with_a_byte_order_mark_are_read(tmp_path: Path) -> None:
    root = make_project(tmp_path, ["order"])
    router = root / "app/api/router.py"
    router.write_text(router.read_text(encoding="utf-8"), encoding="utf-8-sig")

    assert structure.check_structure(root) == []


def router_with(root: Path, old: str, new: str) -> Path:
    router = root / "app/api/router.py"
    text = router.read_text(encoding="utf-8")
    assert old in text
    router.write_text(text.replace(old, new), encoding="utf-8")
    return root


def test_a_nested_router_in_router_py_fails(tmp_path: Path) -> None:
    root = router_with(
        make_project(tmp_path, ["order"]),
        "api_router.include_router(health_router)\n",
        "api_router.include_router(health_router)\n\nv2 = APIRouter(prefix='/v2')\nv2.include_router(order_router)\n"
        "api_router.include_router(v2)\n",
    )

    problems = structure.check_structure(root)

    assert any("only `api_router` may be an APIRouter here" in problem for problem in problems)
    assert any("include_router must be called on api_router" in problem for problem in problems)


def test_a_context_included_twice_fails(tmp_path: Path) -> None:
    root = router_with(
        make_project(tmp_path, ["order"]),
        "api_router.include_router(order_router)\n",
        "api_router.include_router(order_router)\napi_router.include_router(order_router)\n",
    )

    assert [p for p in structure.check_structure(root) if "more than once" in p] == [
        "app/api/router.py:12: context 'order' is included more than once"
    ]


def test_an_include_for_an_alias_that_is_not_imported_fails(tmp_path: Path) -> None:
    root = router_with(
        make_project(tmp_path, ["order"]),
        "api_router.include_router(order_router)\n",
        "api_router.include_router(order_router)\napi_router.include_router(billing_router)\n",
    )

    problems = structure.check_structure(root)

    assert any("uses billing_router, which is not imported" in problem for problem in problems)


MAIN = """\
from fastapi import FastAPI

from app.api.router import api_router


def create_app() -> FastAPI:
    app = FastAPI()
    app.include_router(api_router)
    return app


app = create_app()
"""


def test_template_main_passes() -> None:
    assert structure.check_main(TEMPLATE_ROOT) == []


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        (
            "from app.api.router import api_router\n",
            "from app.api.router import api_router\nfrom app.contexts.order.infrastructure import repo\n",
            "main.py:4: imports app.contexts.order.infrastructure",
        ),
        (
            "from fastapi import FastAPI\n",
            "from fastapi import FastAPI\nfrom app import contexts\n",
            "main.py:2: imports app.contexts",
        ),
        (
            "    app.include_router(api_router)\n",
            "    app.include_router(api_router)\n    app.include_router(order_router, prefix='/v2')\n",
            "main.py:9: include_router with something other than api_router",
        ),
        (
            "    return app\n",
            "    @app.get('/discount')\n    async def discount() -> int:\n        return 1\n\n    return app\n",
            "main.py:9: @...get defines a route in main.py",
        ),
        (
            "    return app\n",
            "    app.add_api_route('/x', lambda: 1)\n    return app\n",
            "main.py:9: add_api_route() defines a route in main.py",
        ),
    ],
    ids=["context import", "from app import contexts", "other router", "route decorator", "add_api_route"],
)
def test_main_wires_api_router_only(tmp_path: Path, old: str, new: str, problem: str) -> None:
    write(tmp_path / "main.py", MAIN.replace(old, new))

    problems = structure.check_main(tmp_path)

    assert len(problems) == 1
    assert problems[0].startswith(problem)


# --- test integrity --------------------------------------------------------------------------


def decorated(decorator: str, header: str = "import pytest") -> str:
    """A test module whose only test carries ``decorator``."""
    return f"{header}\n\n\n{decorator}\ndef test_a():\n    pass\n"


def body(statement: str, header: str = "import pytest") -> str:
    """A test module whose only test runs ``statement``."""
    return f"{header}\n\n\ndef test_a():\n    {statement}\n"


SILENCED = {
    "bare skip mark": decorated("@pytest.mark.skip"),
    "skip mark without reason": decorated("@pytest.mark.skip()"),
    "skipif without reason": decorated("@pytest.mark.skipif(True)"),
    "skipif string condition only": decorated("@pytest.mark.skipif('1')"),
    "bare xfail mark": decorated("@pytest.mark.xfail"),
    "xfail with empty reason": decorated("@pytest.mark.xfail(reason='')"),
    "xfail strict only": decorated("@pytest.mark.xfail(strict=True)"),
    "module pytestmark": "import pytest\n\npytestmark = pytest.mark.skip\n",
    "pytestmark list": "import pytest\n\npytestmark = [pytest.mark.unit, pytest.mark.xfail]\n",
    "class pytestmark": "import pytest\n\n\nclass TestA:\n    pytestmark = pytest.mark.skip\n",
    "param marks": "import pytest\n\nCASES = [pytest.param(1, marks=pytest.mark.xfail)]\n",
    "skip call": body("pytest.skip()"),
    "skip call with blank message": body("pytest.skip('  ')"),
    "xfail call": body("pytest.xfail()"),
    "imported mark": decorated("@mark.skip", header="from pytest import mark"),
    "aliased pytest": decorated("@pt.mark.xfail", header="import pytest as pt"),
    "imported skip": body("skip()", header="from pytest import skip"),
    "unittest skip with empty reason": decorated("@unittest.skip('')", header="import unittest"),
    "unittest skipIf with empty reason": decorated("@unittest.skipIf(True, '')", header="import unittest"),
    "unittest expectedFailure": decorated("@unittest.expectedFailure", header="import unittest"),
    "unittest SkipTest without message": body("raise unittest.SkipTest()", header="import unittest"),
    "bare raise SkipTest": body("raise SkipTest", header="from unittest import SkipTest"),
    "bare raise unittest.SkipTest": body("raise unittest.SkipTest", header="import unittest"),
    "raise pytest.skip.Exception": body("raise pytest.skip.Exception"),
    "outcomes skip": body("skip()", header="from _pytest.outcomes import skip"),
    "skipTest without reason": (
        "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.skipTest('')\n"
    ),
    "importorskip without reason": "import pytest\n\nnp = pytest.importorskip('numpy')\n",
    "importorskip with empty reason": "import pytest\n\nnp = pytest.importorskip('numpy', reason='')\n",
    "skip through a name alias": "import pytest\n\n_skip = pytest.skip\n\n\ndef test_a():\n    _skip()\n",
    "mark through an alias": "import pytest\n\n_mark = pytest.mark\npytestmark = _mark.skip\n",
    "mark through a chained alias": "import pytest\n\n_m = pytest.mark\n_x = _m\npytestmark = _x.xfail\n",
}

ALLOWED = {
    "skip with reason keyword": decorated("@pytest.mark.skip(reason='needs docker')"),
    "skip with positional reason": decorated("@pytest.mark.skip('needs docker')"),
    "skipif with reason": decorated(
        "@pytest.mark.skipif(sys.platform == 'win32', reason='posix only')", header="import sys\n\nimport pytest"
    ),
    "xfail with reason": decorated("@pytest.mark.xfail(reason='bug #12', strict=True)"),
    "reason from a variable": decorated("@pytest.mark.skip(reason=WHY)", header="import pytest\n\nWHY = 'x'"),
    "skip call with message": body("pytest.skip('not on this platform')"),
    "skip call with reason keyword": body("pytest.skip(reason='later')"),
    "importorskip with reason": "import pytest\n\nnp = pytest.importorskip('numpy', reason='optional extra')\n",
    "importorskip with positional reason": "import pytest\n\nnp = pytest.importorskip('numpy', None, 'extra')\n",
    "raise SkipTest with a message": body("raise unittest.SkipTest('needs docker')", header="import unittest"),
    "unittest skip with reason": decorated("@unittest.skip('flaky upstream')", header="import unittest"),
    "unittest skipIf with reason": decorated("@unittest.skipIf(True, 'posix only')", header="import unittest"),
    "ordinary marks": decorated("@pytest.mark.unit", header="import pytest\n\npytestmark = pytest.mark.api"),
    "alias of an ordinary mark": "import pytest\n\nunit = pytest.mark.unit\n\n\n@unit\ndef test_a():\n    pass\n",
    "collect_ignore outside conftest": "collect_ignore = ['x']\n",
    "unrelated skip function": "def skip():\n    pass\n\n\ndef test_a():\n    skip()\n",
}


@pytest.mark.parametrize("source", SILENCED.values(), ids=SILENCED.keys())
def test_silenced_tests_are_detected(source: str) -> None:
    problems = integrity.scan_source(source, "tests/test_sample.py")

    assert problems, "expected a test-integrity problem"
    assert problems[0].startswith("tests/test_sample.py:")
    assert "without a reason" in problems[0] or "without a message" in problems[0]


@pytest.mark.parametrize("source", ALLOWED.values(), ids=ALLOWED.keys())
def test_tests_with_reasons_are_allowed(source: str) -> None:
    assert integrity.scan_source(source, "tests/test_sample.py") == []


def test_problem_lines_point_at_the_decorator() -> None:
    source = SILENCED["bare skip mark"]

    assert integrity.scan_source(source, "tests/test_sample.py") == [
        "tests/test_sample.py:4: pytest.mark.skip without a reason"
    ]


@pytest.mark.parametrize(
    "source",
    [
        "collect_ignore = ['test_slow.py']\n",
        "collect_ignore_glob = ['*_slow.py']\n",
        "collect_ignore = []\ncollect_ignore.append('test_x.py')\n",
    ],
)
def test_collect_ignore_in_conftest_is_detected(source: str) -> None:
    problems = integrity.scan_source(source, "tests/contexts/order/conftest.py")

    assert problems
    assert all("hides test files from collection" in problem for problem in problems)


HOOK = "def {name}({args}):\n{body}"
MODIFY = {"name": "pytest_collection_modifyitems", "args": "config, items"}
IGNORE = {"name": "pytest_ignore_collect", "args": "collection_path, config"}


@pytest.mark.parametrize(
    ("hook", "body"),
    [
        (MODIFY, "    items[:] = [item for item in items if 'slow' not in item.keywords]\n"),
        (IGNORE, "    return True\n"),
        (MODIFY, "    # gate: allow-collection-hook\n    items.reverse()\n"),
        (MODIFY, "    # gate: allow-collection-hook <reason>\n    items.reverse()\n"),
        (MODIFY, "    # gate: allow-collection-hooks only reorders\n    items.reverse()\n"),
    ],
    ids=["modifyitems", "ignore_collect", "marker without reason", "placeholder reason", "misspelled marker"],
)
def test_collection_hooks_in_conftest_need_the_marker(hook: dict[str, str], body: str) -> None:
    problems = integrity.scan_source(HOOK.format(body=body, **hook), "tests/conftest.py")

    assert problems == [
        f"tests/conftest.py:1: {hook['name']} is a collection hook (it can drop tests)"
        " without `# gate: allow-collection-hook <reason>`"
    ]


@pytest.mark.parametrize(
    "body",
    [
        "    # gate: allow-collection-hook only reorders tests by name\n    items.sort(key=lambda item: item.name)\n",
        '    """Mark API tests.\n\n    # gate: allow-collection-hook adds markers, never drops tests\n    """\n'
        "    for item in items:\n        item.add_marker('api')\n",
        "    items.reverse()  # gate: allow-collection-hook only reorders\n",
    ],
    ids=["comment", "docstring", "trailing comment"],
)
def test_marked_collection_hooks_are_allowed(body: str) -> None:
    assert integrity.scan_source(HOOK.format(body=body, **MODIFY), "tests/contexts/order/conftest.py") == []


def test_collection_hooks_outside_conftest_are_not_checked() -> None:
    source = HOOK.format(body="    return True\n", **IGNORE)

    assert integrity.scan_source(source, "tests/test_sample.py") == []


@pytest.mark.parametrize(
    "source",
    [
        decorated("@pytest.mark.tooling"),
        "import pytest\n\npytestmark = pytest.mark.tooling\n",
        "import pytest\n\nCASES = [pytest.param(1, marks=pytest.mark.tooling)]\n",
        decorated("@mark.tooling", header="from pytest import mark"),
    ],
    ids=["decorator", "pytestmark", "param marks", "imported mark"],
)
def test_the_tooling_marker_is_only_for_tests_tools(source: str) -> None:
    problems = integrity.scan_source(source, "tests/contexts/order/test_order_domain.py")

    assert len(problems) == 1
    assert "pytest.mark.tooling outside tests/tools/ (gate --quick skips tooling tests)" in problems[0]
    assert integrity.scan_source(source, "tests/tools/test_scaffold.py") == []


def test_a_test_file_with_a_byte_order_mark_is_parsed(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_a.py").write_text("def test_a():\n    assert True\n", encoding="utf-8-sig")
    write(tmp_path / "pytest.ini", f"[pytest]\naddopts = {'--cov=app --cov-fail-under=60'}\n")

    assert integrity.scan(tmp_path) == []


@pytest.mark.parametrize(
    ("addopts", "option"),
    [
        ("--deselect tests/test_a.py::test_x", "--deselect"),
        ("--deselect=tests/test_a.py::test_x", "--deselect"),
        ("--ignore=tests/tools", "--ignore"),
        ("--ignore-glob=*slow*", "--ignore-glob"),
        ("-k 'not slow'", "-k"),
        ("-knot_slow", "-k"),
        ("-m 'not unit'", "-m"),
        ("-mapi", "-m"),
        ("-p no:randomly", "-p no:"),
        ("-pno:cov", "-p no:"),
        ("-p tests.plugin", "-p tests.plugin"),
        ("-p pytest_cov", "-p pytest_cov"),
        ("--co", "--co"),
        ("--collect-only", "--collect-only"),
        ("--setup-only", "--setup-only"),
        ("--setup-plan", "--setup-plan"),
        ("--lf", "--lf"),
        ("--stepwise", "--stepwise"),
        ("--noconftest", "--noconftest"),
        ("--confcutdir=tests/tools", "--confcutdir"),
        ("--markers", "--markers"),
    ],
)
def test_addopts_that_hide_tests_are_detected(addopts: str, option: str) -> None:
    assert integrity.addopts_problems(f"--strict-markers {addopts}") == [option]


@pytest.mark.parametrize(
    "addopts",
    ["--cov=app --cov-fail-under=60 --strict-markers", "-q -ra", "-p doctest", "--maxfail=2 -x", "-W error -rfE"],
)
def test_ordinary_addopts_are_allowed(addopts: str) -> None:
    assert integrity.addopts_problems(addopts) == []


COVERED = "--cov=app --cov-fail-under=60 --strict-markers"
FLOOR = "[tool.fastddd]\ncoverage-floor = 60\n"


def test_pytest_ini_problem_names_the_addopts_line(tmp_path: Path) -> None:
    write(tmp_path / "pytest.ini", f"[pytest]\ntestpaths = tests\naddopts = {COVERED} --deselect tests/a.py\n")

    assert integrity.scan(tmp_path) == [
        "pytest.ini:3: addopts uses --deselect (tests must not be hidden from the gate)"
    ]


def test_pyproject_addopts_are_checked_too(tmp_path: Path) -> None:
    write(
        tmp_path / "pyproject.toml",
        '[tool.pytest.ini_options]\naddopts = ["--cov=app", "--cov-fail-under=60", "-k", "not slow"]\n',
    )

    assert integrity.scan(tmp_path) == [
        "pyproject.toml: [tool.pytest.ini_options] addopts uses -k (tests must not be hidden from the gate)"
    ]


@pytest.mark.parametrize(
    "addopts",
    [
        "--cov=app --cov-fail-under=60",
        "--cov app --cov-fail-under 75 --strict-markers",
        "--cov --cov-fail-under=60",
        "--cov=./app --cov-report=term-missing --cov-fail-under=60.5",
    ],
)
def test_coverage_at_or_above_the_floor_passes(addopts: str) -> None:
    assert integrity.coverage_problems(addopts, 60.0) == []


@pytest.mark.parametrize(
    ("addopts", "problem"),
    [
        ("--cov=app --strict-markers", "addopts has no --cov-fail-under ([tool.fastddd] coverage-floor = 60)"),
        (
            "--cov=app --cov-fail-under=50",
            "addopts --cov-fail-under=50 is below the floor ([tool.fastddd] coverage-floor = 60)",
        ),
        (
            "--cov=app --cov-fail-under=60 --cov-fail-under=10",
            "addopts --cov-fail-under=10 is below the floor ([tool.fastddd] coverage-floor = 60)",
        ),
        ("--cov-fail-under=60", "addopts has no --cov=app (coverage must be measured)"),
        ("--cov=tests --cov-fail-under=60", "addopts --cov targets do not include app (use --cov=app)"),
        ("--cov=app --cov-fail-under=60 --no-cov", "addopts uses --no-cov (coverage must be measured with --cov=app)"),
        ("--cov=app --cov-fail-under=high", "addopts --cov-fail-under=high is not a number"),
        (
            "--cov=app --cov-fail-under=60 --cov-config=.cov.ini",
            "addopts uses --cov-config, which narrows coverage (use the default coverage settings)",
        ),
    ],
)
def test_coverage_floor_violations_are_detected(addopts: str, problem: str) -> None:
    assert integrity.coverage_problems(addopts, 60.0) == [problem]


def test_without_a_configured_floor_any_fail_under_is_accepted() -> None:
    assert integrity.coverage_problems("--cov=app --cov-fail-under=1", None) == []
    assert integrity.coverage_problems("--cov=app", None) == ["addopts has no --cov-fail-under (required)"]


def test_lowered_coverage_in_pytest_ini_fails(tmp_path: Path) -> None:
    write(tmp_path / "pyproject.toml", FLOOR)
    write(tmp_path / "pytest.ini", "[pytest]\naddopts = --cov=app --cov-fail-under=40\n")

    assert integrity.scan_pytest_config(tmp_path) == [
        "pytest.ini:2: addopts --cov-fail-under=40 is below the floor ([tool.fastddd] coverage-floor = 60)"
    ]


def test_pytest_ini_wins_over_pyproject(tmp_path: Path) -> None:
    write(tmp_path / "pyproject.toml", f'{FLOOR}\n[tool.pytest.ini_options]\naddopts = "{COVERED}"\n')
    write(tmp_path / "pytest.ini", "[pytest]\naddopts = --strict-markers\n")

    assert integrity.scan_pytest_config(tmp_path) == [
        "pyproject.toml: [tool.pytest.ini_options] is ignored by pytest because pytest.ini exists (put it in"
        " pytest.ini)",
        "pytest.ini:2: addopts has no --cov=app (coverage must be measured)",
        "pytest.ini:2: addopts has no --cov-fail-under ([tool.fastddd] coverage-floor = 60)",
    ]


def test_pytest_settings_in_pyproject_next_to_pytest_ini_fail(tmp_path: Path) -> None:
    write(tmp_path / "pyproject.toml", '[tool.pytest]\naddopts = ["--cov=app", "--cov-fail-under=0"]\n')
    write(tmp_path / "pytest.ini", f"[pytest]\naddopts = {COVERED}\n")

    assert integrity.scan_pytest_config(tmp_path) == [
        "pyproject.toml: [tool.pytest] is ignored by pytest because pytest.ini exists (put it in pytest.ini)"
    ]


INI = f"[pytest]\ntestpaths = tests\npython_files = test_*.py\npython_functions = test_*\naddopts = {COVERED}\n"


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        (
            "testpaths = tests\n",
            "testpaths = tests/tools tests/test_health.py\n",
            "pytest.ini:2: testpaths does not include tests (every test must run)",
        ),
        (
            "testpaths = tests\n",
            "testpaths = tests\nnorecursedirs = .* contexts\n",
            "pytest.ini:3: norecursedirs pattern 'contexts' skips tests/contexts/",
        ),
        (
            "testpaths = tests\n",
            "testpaths = tests\nnorecursedirs = tests/contexts/ord*\n",
            "pytest.ini:3: norecursedirs pattern 'tests/contexts/ord*' skips tests/contexts/order/",
        ),
        (
            "python_files = test_*.py\n",
            "python_files = check_*.py\n",
            "pytest.ini:3: python_files = check_*.py no longer matches test_*.py (tests would not be collected)",
        ),
        (
            "python_functions = test_*\n",
            "python_functions = test_fast_*\n",
            "pytest.ini:4: python_functions = test_fast_* no longer matches test_* (tests would not be collected)",
        ),
        (
            "testpaths = tests\n",
            "testpaths = tests\npython_classes = Check\n",
            "pytest.ini:3: python_classes = Check no longer matches Test (tests would not be collected)",
        ),
    ],
    ids=["testpaths", "norecursedirs", "norecursedirs path", "python_files", "python_functions", "python_classes"],
)
def test_discovery_settings_must_collect_every_test(tmp_path: Path, old: str, new: str, problem: str) -> None:
    write(tmp_path / "tests/contexts/order/test_order.py")
    write(tmp_path / "pytest.ini", INI.replace(old, new))

    assert integrity.scan_pytest_config(tmp_path) == [problem]


def test_discovery_settings_may_add_patterns(tmp_path: Path) -> None:
    write(tmp_path / "tests/contexts/order/test_order.py")
    ini = INI.replace("python_files = test_*.py", "python_files = test_*.py *_test.py")
    ini = ini.replace("testpaths = tests\n", "testpaths = ./tests/\nnorecursedirs = .* build dist venv\n")
    write(tmp_path / "pytest.ini", ini)

    assert integrity.scan_pytest_config(tmp_path) == []


@pytest.mark.parametrize(
    ("name", "text", "problem"),
    [
        ("pyproject.toml", '[tool.coverage.run]\nomit = ["app/x/*"]\n', "pyproject.toml: [tool.coverage.run] omit"),
        (
            "pyproject.toml",
            '[tool.coverage.report]\nexclude_also = ["def __repr__"]\n',
            "pyproject.toml: [tool.coverage.report] exclude_also",
        ),
        (".coveragerc", "[run]\nsource = app/shared\n", ".coveragerc: [run] source"),
        ("setup.cfg", "[coverage:run]\nomit =\n    app/x/*\n", "setup.cfg: [coverage:run] omit"),
        ("tox.ini", "[coverage:report]\nexclude_lines =\n    raise\n", "tox.ini: [coverage:report] exclude_lines"),
    ],
)
def test_coverage_settings_that_narrow_measurement_fail(tmp_path: Path, name: str, text: str, problem: str) -> None:
    write(tmp_path / name, text)

    assert integrity.scan_coverage_config(tmp_path) == [f"{problem} narrows coverage"]


def test_harmless_coverage_settings_pass(tmp_path: Path) -> None:
    write(
        tmp_path / "pyproject.toml",
        '[tool.coverage.report]\nshow_missing = true\n[tool.coverage.paths]\nsource = ["app"]\n',
    )
    write(tmp_path / "setup.cfg", "[flake8]\nexclude = build\n[coverage:paths]\nsource =\n    app\n")

    assert integrity.scan_coverage_config(tmp_path) == []


@pytest.mark.parametrize(
    ("source", "flagged"),
    [
        ("if x:  # pragma: no cover\n    y()\n", [1]),
        ("if x:  # pragma: no branch\n    y()\n", [1]),
        ("def f():  # PRAGMA NO COVER\n    pass\n", [1]),
        ("if x:  # pragma: no cover  # gate: allow-no-cover platform specific\n    y()\n", []),
        ("# gate: allow-no-cover debug helper, never shipped\ndef f():  # pragma: no cover\n    pass\n", []),
        ("if x:  # pragma: no cover  # gate: allow-no-cover <reason>\n    y()\n", [1]),
        ("if x:  # pragma: no cover  # gate: allow-no-cover\n    y()\n", [1]),
    ],
    ids=["no cover", "no branch", "upper case", "marker on the line", "marker above", "placeholder", "no reason"],
)
def test_coverage_pragmas_in_app_need_the_marker(tmp_path: Path, source: str, flagged: list[int]) -> None:
    write(tmp_path / "app/contexts/order/domain/order.py", source)

    problems = integrity.scan_pragmas(tmp_path)

    assert [int(problem.split(":")[1]) for problem in problems] == flagged
    assert all("pragma excludes code from coverage without `# gate: allow-no-cover <reason>`" in p for p in problems)


def test_template_has_no_coverage_exclusions() -> None:
    assert integrity.scan_coverage_config(TEMPLATE_ROOT) == []
    assert integrity.scan_pragmas(TEMPLATE_ROOT) == []


def test_pyproject_is_used_without_pytest_ini(tmp_path: Path) -> None:
    write(tmp_path / "pyproject.toml", f'{FLOOR}\n[tool.pytest.ini_options]\naddopts = "{COVERED}"\n')

    assert integrity.scan_pytest_config(tmp_path) == []


def test_missing_pytest_config_fails(tmp_path: Path) -> None:
    write(tmp_path / "pyproject.toml", FLOOR)

    assert integrity.scan_pytest_config(tmp_path) == [
        "pytest.ini: missing (a pytest configuration with --cov=app and --cov-fail-under is required)"
    ]


def test_invalid_coverage_floor_fails(tmp_path: Path) -> None:
    write(tmp_path / "pyproject.toml", '[tool.fastddd]\ncoverage-floor = "high"\n')
    write(tmp_path / "pytest.ini", f"[pytest]\naddopts = {COVERED}\n")

    assert integrity.scan_pytest_config(tmp_path) == [
        "pyproject.toml: [tool.fastddd] coverage-floor must be 0-100 (the --cov-fail-under floor), got 'high'"
    ]


def test_hint_covers_each_kind_of_problem(tmp_path: Path) -> None:
    write(tmp_path / "pytest.ini", f"[pytest]\naddopts = {COVERED} -m unit\n")
    write(tmp_path / ".coveragerc", "[run]\nomit = app/x.py\n")
    write(tmp_path / "tests/contexts/test_a.py", "import pytest\n\npytestmark = pytest.mark.tooling\n")

    hint = integrity.run(GateContext(tmp_path)).hint

    assert "every test must run" in hint
    assert "measure all of app/" in hint
    assert "the tooling marker is only for tests/tools/" in hint
    assert "coverage-floor" not in hint


def test_stage_hint_names_only_what_applies(tmp_path: Path) -> None:
    write(tmp_path / "pyproject.toml", FLOOR)
    write(tmp_path / "pytest.ini", "[pytest]\naddopts = --cov=app --cov-fail-under=40\n")

    result = integrity.run(GateContext(tmp_path))

    assert result.status == FAIL
    assert result.hint == "keep --cov=app and --cov-fail-under >= [tool.fastddd] coverage-floor in the pytest config"


def test_template_pytest_config_passes() -> None:
    assert integrity.scan_pytest_config(TEMPLATE_ROOT) == []


# --- agent files -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [("", 0), ("abcd", 1), ("abcde", 2), ("가나다", 3), ("한글 test", 4), ("é", 1)],
)
def test_token_estimate(text: str, expected: int) -> None:
    assert agent.estimate_tokens(text) == expected


def agent_project(root: Path, agents: str | None = "# Rules\n", claude: str | None = "@AGENTS.md\n") -> Path:
    write(root / "pyproject.toml", "[tool.fastddd]\nagents-token-budget = 20\nclaude-token-budget = 10\n")
    if agents is not None:
        write(root / "AGENTS.md", agents)
    if claude is not None:
        write(root / "CLAUDE.md", claude)
    return root


def test_agent_files_within_budget_pass(tmp_path: Path) -> None:
    assert agent.check_agent_files(agent_project(tmp_path)) == []


def test_agents_md_over_budget_fails(tmp_path: Path) -> None:
    root = agent_project(tmp_path, agents="a" * 100)

    problems = [problem for problem, _ in agent.check_agent_files(root)]

    assert problems == ["AGENTS.md: ~25 est. tokens, budget 20"]


def test_hangul_counts_one_token_per_character(tmp_path: Path) -> None:
    root = agent_project(tmp_path, agents="가" * 21)

    assert [problem for problem, _ in agent.check_agent_files(root)] == ["AGENTS.md: ~21 est. tokens, budget 20"]


def test_claude_md_must_import_agents_md(tmp_path: Path) -> None:
    root = agent_project(tmp_path, claude="See AGENTS.md\n")

    problems = [problem for problem, _ in agent.check_agent_files(root)]

    assert problems == ["CLAUDE.md: no `@AGENTS.md` line (import AGENTS.md, do not repeat it)"]


def test_missing_agents_md_fails(tmp_path: Path) -> None:
    root = agent_project(tmp_path, agents=None)

    problems = [problem for problem, _ in agent.check_agent_files(root)]

    assert problems == ["AGENTS.md: missing (canonical agent rules, read by every agent)"]


def test_agent_stage_skips_the_sync_check_without_agent_sync(tmp_path: Path) -> None:
    result = agent.run(GateContext(agent_project(tmp_path)))

    assert result.status == "ok"
    assert result.notes == ["tools/agent_sync not found, sync check skipped"]


@pytest.mark.parametrize(
    ("claude", "found"),
    [
        ("@AGENTS.md\n", True),
        ("# Claude\n\n@AGENTS.md\n\n- one rule\n", True),
        ("```text\n@AGENTS.md\n```\n", False),
        ("~~~\n@AGENTS.md\n~~~\n", False),
        ("````md\n```\n@AGENTS.md\n```\n````\n", False),
        ("<!-- @AGENTS.md -->\n", False),
        ("<!--\n@AGENTS.md\n-->\n", False),
        ("    @AGENTS.md\n", False),
        ("```\ncode\n```\n@AGENTS.md\n", True),
    ],
    ids=["plain", "with rules", "fence", "tilde fence", "nested fence", "comment", "multi-line comment",
         "indented code", "after a fence"],
)  # fmt: skip
def test_the_import_line_must_be_live_markdown(claude: str, found: bool) -> None:
    assert agent.has_import_line(claude) is found


def test_claude_md_with_a_byte_order_mark_passes(tmp_path: Path) -> None:
    root = agent_project(tmp_path)
    (root / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8-sig")

    assert agent.check_agent_files(root) == []


def sync_project(root: Path, main: str | None) -> Path:
    write(root / "tools/__init__.py")
    write(root / "tools/agent_sync/__init__.py")
    if main is not None:
        write(root / "tools/agent_sync/__main__.py", main)
    return root


def test_agent_sync_without_main_is_skipped(tmp_path: Path) -> None:
    problems, note = agent.check_sync(sync_project(tmp_path, None))

    assert problems == []
    assert note == "tools.agent_sync is not runnable yet, sync check skipped"


def test_agent_sync_missing_a_dependency_cannot_run(tmp_path: Path) -> None:
    root = sync_project(tmp_path, "import tools.agent_sync.engine  # noqa: F401\n")

    with pytest.raises(CannotRun, match=r"tools.agent_sync --check crashed"):
        agent.check_sync(root)


def test_agent_sync_findings_become_problems(tmp_path: Path) -> None:
    root = sync_project(tmp_path, "import sys\nprint('drift: .claude/skills/x/SKILL.md (differs)')\nsys.exit(1)\n")

    assert agent.check_sync(root) == (["drift: .claude/skills/x/SKILL.md (differs)"], "")


def test_invalid_budget_cannot_run(tmp_path: Path) -> None:
    root = agent_project(tmp_path)
    write(root / "pyproject.toml", '[tool.fastddd]\nagents-token-budget = "big"\n')

    with pytest.raises(CannotRun, match="agents-token-budget must be a positive integer"):
        agent.check_agent_files(root)


def test_project_budgets_are_configured() -> None:
    agents_budget, claude_budget = agent.read_budgets(TEMPLATE_ROOT)

    assert agents_budget > claude_budget > 0


# --- lint / imports / tests parsing ----------------------------------------------------------


def test_lint_stage_reports_ruff_findings(tmp_path: Path) -> None:
    shutil.copy(TEMPLATE_ROOT / "pyproject.toml", tmp_path / "pyproject.toml")
    write(tmp_path / "unused.py", "import os\n")
    write(tmp_path / "ugly.py", "x  =  1\n")

    result = lint.run(GateContext(tmp_path))

    assert result.status == FAIL
    assert any(location.startswith("unused.py:1:") and "F401" in location for location in result.locations)
    assert any(location.startswith("ugly.py") for location in result.locations)


def test_lint_stage_passes_clean_code(tmp_path: Path) -> None:
    shutil.copy(TEMPLATE_ROOT / "pyproject.toml", tmp_path / "pyproject.toml")
    write(tmp_path / "clean.py", "VALUE = 1\n")

    assert lint.run(GateContext(tmp_path)).status == "ok"


def test_a_syntax_error_is_a_lint_failure_not_cannot_run(tmp_path: Path) -> None:
    shutil.copy(TEMPLATE_ROOT / "pyproject.toml", tmp_path / "pyproject.toml")
    write(tmp_path / "broken.py", "def f(:\n    pass\n")

    result = lint.run(GateContext(tmp_path))

    assert result.status == FAIL
    assert any(location.startswith("broken.py:1:") and "invalid-syntax" in location for location in result.locations)
    assert len(result.locations) == len(set(result.locations))


def test_a_broken_ruff_config_cannot_run(tmp_path: Path) -> None:
    write(tmp_path / "pyproject.toml", '[tool.ruff]\nline-length = "long"\n')
    write(tmp_path / "clean.py", "VALUE = 1\n")

    with pytest.raises(CannotRun, match="ruff check exited 2"):
        lint.run(GateContext(tmp_path))


@pytest.mark.parametrize("name", ["ruff.toml", ".ruff.toml"])
def test_nested_ruff_configs_fail(tmp_path: Path, name: str) -> None:
    write(tmp_path / "app/contexts/order/domain" / name, "[lint]\nselect = []\n")
    write(tmp_path / ".venv/lib/ruff.toml")

    assert lint.check_config(tmp_path) == [
        f"app/contexts/order/domain/{name}: ruff settings belong in pyproject.toml [tool.ruff] (the gate ignores it)"
    ]


NOQA = "# ruff" + ": noqa"  # kept apart so that this file itself carries no file-level directive


@pytest.mark.parametrize(
    "line",
    [NOQA, f"{NOQA}: F401", "# flake8: noqa", "#RUFF:NOQA", f"import os  {NOQA}"],
    ids=["ruff", "ruff with codes", "flake8", "no spaces", "trailing"],
)
def test_file_level_noqa_fails(tmp_path: Path, line: str) -> None:
    write(tmp_path / "app/x.py", f"{line}\nVALUE = 1\n")

    assert lint.check_config(tmp_path) == ["app/x.py:1: file-level noqa turns lint off for the whole file"]


def test_line_level_noqa_and_noqa_in_strings_pass(tmp_path: Path) -> None:
    write(tmp_path / "app/x.py", f"import os  # noqa: F401\nTEXT = '{NOQA}'\n")
    write(tmp_path / "tools/y.py", f"{NOQA}\n")  # tools/ is linted, but not scanned for file-level noqa

    assert lint.check_config(tmp_path) == []


@pytest.mark.parametrize(
    ("ruff", "problem"),
    [
        (
            '[tool.ruff.lint.per-file-ignores]\n"app/*" = ["F401"]\n',
            "pyproject.toml: [tool.ruff.lint] per-file-ignores relaxes the rules for some files",
        ),
        (
            '[tool.ruff]\nextend-per-file-ignores = {"tests/*" = ["E501"]}\n',
            "pyproject.toml: [tool.ruff] extend-per-file-ignores relaxes the rules for some files",
        ),
        (
            '[tool.ruff]\nextend-exclude = [".venv", "app/contexts/order"]\n',
            "pyproject.toml: [tool.ruff] extend-exclude entry 'app/contexts/order' excludes app/contexts/order",
        ),
        (
            '[tool.ruff]\nexclude = ["domain"]\n',
            "pyproject.toml: [tool.ruff] exclude entry 'domain' excludes app/contexts/order/domain",
        ),
        ('[tool.ruff.format]\nexclude = ["main.py"]\n', "pyproject.toml: [tool.ruff.format] exclude entry 'main.py'"),
        ('[tool.ruff.lint]\nexclude = ["tests/**"]\n', "pyproject.toml: [tool.ruff.lint] exclude entry 'tests/**'"),
    ],
)
def test_ruff_settings_that_skip_code_fail(tmp_path: Path, ruff: str, problem: str) -> None:
    write(tmp_path / "pyproject.toml", ruff)
    write(tmp_path / "main.py")
    write(tmp_path / "app/contexts/order/domain/order.py")
    write(tmp_path / "tests/test_a.py")

    problems = lint.ruff_settings_problems(tmp_path)

    assert len(problems) == 1
    assert problems[0].startswith(problem)


def test_template_ruff_settings_pass() -> None:
    assert lint.check_config(TEMPLATE_ROOT) == []


@pytest.mark.parametrize(
    "call",
    [
        "importlib.import_module('app.contexts.billing.domain')",
        "__import__('app.contexts.billing.domain', fromlist=['x'])",
        "import_module('app')",
    ],
)
def test_dynamic_imports_of_app_modules_fail(tmp_path: Path, call: str) -> None:
    write(
        tmp_path / "app/contexts/order/application/service.py",
        f"import importlib\nfrom importlib import import_module\n\n\ndef load():\n    return {call}\n",
    )

    problems = imports.dynamic_imports(tmp_path)

    assert len(problems) == 1
    assert problems[0].startswith("app/contexts/order/application/service.py:6: ")
    assert problems[0].endswith("hides an import from the contracts")


def test_dynamic_imports_of_other_modules_pass(tmp_path: Path) -> None:
    write(tmp_path / "app/x.py", "import importlib\n\nNAME = 'app.y'\nimportlib.import_module('json')\n")
    write(tmp_path / "app/y.py", "import importlib\n\n\ndef load(name):\n    return importlib.import_module(name)\n")

    assert imports.dynamic_imports(tmp_path) == []


def test_dynamic_imports_in_main_py_fail_even_without_contracts(tmp_path: Path) -> None:
    write(tmp_path / "main.py", "__import__('app.contexts.order')\n")

    result = imports.run(GateContext(tmp_path))

    assert result.status == FAIL
    assert result.locations == [
        "main.py:1: __import__('app.contexts.order') hides an import from the contracts",
        ".importlinter: missing (the import contracts are part of the project)",
    ]
    assert result.hint == imports.DYNAMIC_HINT


LINT_IMPORTS_OUTPUT = """\
Context layers: presentation -> application -> domain KEPT
Domain is framework-free BROKEN
Contexts are independent of each other BROKEN

Contracts: 6 kept, 2 broken.


----------------
Broken contracts
----------------

Domain is framework-free
------------------------

app.contexts.order.domain is not allowed to import fastapi:

-   app.contexts.order.domain.order -> fastapi (l.1)


Contexts are independent of each other
--------------------------------------

app.contexts.order is not allowed to import app.contexts.billing:

- app.contexts.order.domain.order -> app.contexts.billing.domain (l.2)
"""


def test_broken_contracts_become_locations(tmp_path: Path) -> None:
    write(tmp_path / "app/contexts/order/domain/order.py")

    assert parse_broken(LINT_IMPORTS_OUTPUT, tmp_path) == [
        "app/contexts/order/domain/order.py:1: imports fastapi (Domain is framework-free)",
        "app/contexts/order/domain/order.py:2: imports app.contexts.billing.domain"
        " (Contexts are independent of each other)",
    ]


def test_broken_contract_without_import_lines_is_still_named(tmp_path: Path) -> None:
    output = "Shared code does not know about contexts BROKEN\n\nContracts: 7 kept, 1 broken.\n"

    assert parse_broken(output, tmp_path) == ["contract broken: Shared code does not know about contexts"]


PYTEST_OUTPUT = """\
FFF.                                                                     [100%]
=================================== FAILURES ===================================
____________________________________ test_a ____________________________________
tests/test_x.py:8: in test_a
    assert x == 2
E   assert 1 == 2
____________________________________ test_b ____________________________________
tests/test_x.py:11: in test_b
    helper(2)
tests/test_x.py:4: in helper
    assert v == 3, "v should be 3"
E   AssertionError: v should be 3
E   assert 2 == 3
____________________________________ test_c ____________________________________
/usr/lib/python3.11/json/__init__.py:346: in loads
    return _default_decoder.decode(s)
tests/test_x.py:14: in test_c
    raise ValueError("boom")
E   ValueError: boom
=========================== short test summary info ============================
FAILED tests/test_x.py::test_a - assert 1 == 2
FAILED tests/test_x.py::test_b - AssertionError: v should be 3
FAILED tests/test_x.py::test_c - ValueError: boom
3 failed, 1 passed in 0.03s
"""

COLLECTION_ERROR_OUTPUT = """\
==================================== ERRORS ====================================
____________________ ERROR collecting tests/test_broken.py _____________________
ImportError while importing test module '/tmp/p/tests/test_broken.py'.
Traceback:
/usr/lib/python3.11/importlib/__init__.py:126: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
tests/test_broken.py:1: in <module>
    import nonexistent_mod
E   ModuleNotFoundError: No module named 'nonexistent_mod'
=========================== short test summary info ============================
ERROR tests/test_broken.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 0.14s
"""


def test_pytest_failures_are_summarised() -> None:
    assert testrun.parse_failures(PYTEST_OUTPUT) == [
        "tests/test_x.py:8: test_a - assert 1 == 2",
        "tests/test_x.py:4: test_b - AssertionError: v should be 3",
        "tests/test_x.py:14: test_c - ValueError: boom",
    ]


def test_collection_errors_are_summarised() -> None:
    assert testrun.parse_failures(COLLECTION_ERROR_OUTPUT) == [
        "tests/test_broken.py:1: ERROR collecting tests/test_broken.py"
        " - ModuleNotFoundError: No module named 'nonexistent_mod'"
    ]


def test_at_most_six_failures_are_listed() -> None:
    blocks = "".join(f"_____ test_{i} _____\ntests/test_x.py:{i}: in test_{i}\nE   assert False\n" for i in range(9))
    output = f"===== FAILURES =====\n{blocks}===== short test summary info =====\n9 failed in 0.1s\n"

    failures = testrun.parse_failures(output)

    assert len(failures) == 7
    assert failures[-1] == "... and 3 more failure(s)"


def test_quick_mode_skips_tooling_tests_and_coverage() -> None:
    quick, full = testrun.pytest_args(quick=True), testrun.pytest_args(quick=False)

    assert quick[quick.index("not tooling") - 1] == "-m"
    assert "-x" in quick
    assert "--no-cov" in quick
    assert "not tooling" not in full
    assert "--no-cov" not in full
    assert "-rfEsx" in quick and "-rfEsx" in full


SKIP_SUMMARY = """\
.ssssx.                                                                  [100%]
=========================== short test summary info ============================
SKIPPED [1] tests/test_s.py:9: Skipped
SKIPPED [1] tests/test_s.py:25: needs docker
SKIPPED [1] tests/test_s.py:28: unconditional skip
XFAIL tests/test_s.py::test_xfail_bare
XFAIL tests/test_s.py::test_xfail_reason - bug 12
2 passed, 3 skipped, 2 xfailed in 0.07s
"""


def test_skips_and_xfails_with_the_default_reason_are_found() -> None:
    assert testrun.silent_skips(SKIP_SUMMARY) == [
        "tests/test_s.py:9: skipped without a reason (pytest: 'Skipped')",
        "tests/test_s.py:28: skipped without a reason (pytest: 'unconditional skip')",
        "tests/test_s.py::test_xfail_bare: xfail without a reason",
    ]


def fake_pytest(monkeypatch: pytest.MonkeyPatch, returncode: int, output: str) -> None:
    monkeypatch.setattr(testrun, "run_tool", lambda *args, **kwargs: ToolRun(returncode, output))


def test_skips_without_a_reason_fail_the_tests_stage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_pytest(monkeypatch, 0, SKIP_SUMMARY)

    result = testrun.run(GateContext(tmp_path))

    assert result.status == FAIL
    assert len(result.locations) == 3
    assert result.hint == testrun.SKIP_HINT


@pytest.mark.parametrize(
    "output",
    [
        "sss\n3 skipped in 0.01s\n",
        "\n12 deselected in 0.01s\n",
        "tests/test_a.py::test_a\n\n1 test collected in 0.01s\n",
    ],
    ids=["all skipped", "all deselected", "collect only"],
)
def test_no_passing_test_fails_the_tests_stage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, output: str) -> None:
    fake_pytest(monkeypatch, 0, output)

    result = testrun.run(GateContext(tmp_path))

    assert result.status == FAIL
    assert result.locations[0].startswith("no test passed (")


@pytest.mark.parametrize("code", [3, 4])
def test_a_conftest_that_cannot_load_fails_rather_than_cannot_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int
) -> None:
    fake_pytest(monkeypatch, code, "ImportError while loading conftest 'tests/conftest.py'.\n")

    result = testrun.run(GateContext(tmp_path))

    assert result.status == FAIL
    assert result.locations == [f"pytest exited {code} (a conftest that cannot be loaded, or a bad option)"]


def test_a_passing_run_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_pytest(monkeypatch, 0, "....\n4 passed, 1 warning in 0.10s\n")

    result = testrun.run(GateContext(tmp_path))

    assert result.status == "ok"
    assert result.notes == ["4 passed, 1 warning"]


# --- runner: output and exit codes -----------------------------------------------------------


def test_stage_output_is_truncated() -> None:
    result = StageResult(
        "lint",
        status=FAIL,
        seconds=0.42,
        locations=[f"app/x.py:{n}:1: E1 problem" for n in range(25)],
        tail=[f"line {n}" for n in range(20)],
        hint="fix it",
    )

    lines = render_stage(result)

    assert lines[0] == "[gate] lint FAIL (0.4s)"
    assert len([line for line in lines if line.startswith("  app/x.py:")]) == 10
    assert "  ... and 15 more" in lines
    assert [line for line in lines if line.startswith("  | ")] == [f"  | line {n}" for n in range(12, 20)]
    assert lines[-1] == "  fix: fix it"


def test_long_lines_are_clipped() -> None:
    lines = render_stage(StageResult("lint", status=FAIL, locations=["x" * 1000]))

    assert max(len(line) for line in lines) <= MAX_LINE + 2


def test_pass_report() -> None:
    report = GateReport("default", [StageResult("structure", seconds=0.01)], seconds=0.5)

    assert render(report) == "[gate] structure ok (0.0s)\n[gate] PASS (1 stage, 0.5s)"
    assert report.exit_code == 0


def test_default_and_quick_stop_at_the_first_failure_ci_runs_all(tmp_path: Path, monkeypatch) -> None:
    stages = (
        ("first", lambda ctx: StageResult("first", status=FAIL, locations=["a.py:1: bad"])),
        ("second", lambda ctx: StageResult("second")),
    )
    monkeypatch.setattr(runner, "STAGES", stages)

    assert [stage.name for stage in run_gate(tmp_path).stages] == ["first"]
    assert [stage.name for stage in run_gate(tmp_path, quick=True).stages] == ["first"]
    assert [stage.name for stage in run_gate(tmp_path, ci=True).stages] == ["first", "second"]
    assert render(run_gate(tmp_path, ci=True)).splitlines()[-1] == "[gate] FAIL first (exit 2)"


def test_a_failure_outranks_cannot_run() -> None:
    report = GateReport(
        "ci", [StageResult("lint", status=ERROR, error="ruff missing"), StageResult("tests", status=FAIL)], 1.0
    )

    assert report.exit_code == 2
    assert render(report).splitlines()[-1] == "[gate] FAIL tests; cannot run: lint (exit 2)"


def test_missing_tool_means_cannot_run(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(proc, "find_tool", lambda name: None)

    report = run_gate(make_project(tmp_path), only=["lint"])

    assert report.exit_code == 1
    text = render(report)
    assert "`ruff` not found" in text
    assert text.splitlines()[-1] == "[gate] CANNOT RUN lint (exit 1)"


def test_a_crashing_stage_means_cannot_run(tmp_path: Path, monkeypatch) -> None:
    def crash(ctx: GateContext) -> StageResult:
        raise RuntimeError("bug in a stage")

    monkeypatch.setattr(runner, "STAGES", (("structure", crash),))

    report = run_gate(tmp_path)

    assert report.exit_code == 1
    assert "internal error: RuntimeError: bug in a stage" in render(report)


def test_timeout_means_cannot_run(tmp_path: Path) -> None:
    with pytest.raises(CannotRun, match=r"timed out after 0\.5s"):
        proc.run_tool([sys.executable, "-c", "import time; time.sleep(30)"], tmp_path, 0.5, "sleeper")


def test_missing_binary_means_cannot_run(tmp_path: Path) -> None:
    with pytest.raises(CannotRun, match="not found"):
        proc.run_tool(["fastddd-no-such-tool"], tmp_path, 5, "probe")


def test_tools_are_found_next_to_the_interpreter() -> None:
    found = proc.find_tool("ruff")

    assert found is not None
    assert Path(found).name in {"ruff", "ruff.exe"}


def test_cli_passes_with_exit_0(tmp_path: Path) -> None:
    root = make_project(tmp_path, ["order"])

    result = run_cli("--root", str(root), "--only", "structure,test-integrity")

    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    assert len(lines) == 3
    assert lines[0].startswith("[gate] structure ok (")
    assert lines[1].startswith("[gate] test-integrity ok (")
    assert lines[2].startswith("[gate] PASS (2 stages, ")


def test_cli_fails_with_exit_2_and_a_compact_report(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    write(root / "app/models.py")

    result = run_cli("--root", str(root))

    assert result.returncode == 2
    lines = result.stdout.splitlines()
    assert lines[0] == "[gate] structure FAIL (0.0s)"
    assert lines[1].startswith("  app/models.py: not allowed directly under app/")
    assert lines[2].startswith("  fix: ")
    assert lines[-1] == "[gate] FAIL structure (exit 2)"


def test_cli_usage_error_exits_1() -> None:
    result = run_cli("--only", "nope")

    assert result.returncode == 1
    assert "unknown stage(s): nope" in result.stderr


def test_cli_json_report(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    write(root / "app/models.py")

    result = run_cli("--root", str(root), "--ci", "--only", "structure,test-integrity", "--json")

    report = json.loads(result.stdout)
    assert result.returncode == 2
    assert report["exit_code"] == 2
    assert report["mode"] == "ci"
    assert [(stage["name"], stage["status"]) for stage in report["stages"]] == [
        ("structure", "fail"),
        ("test-integrity", "ok"),
    ]
