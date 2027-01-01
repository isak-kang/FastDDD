"""Claude Code hooks: guard_files (PreToolUse) and stop_gate (Stop)."""

import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.tools.gate_helpers import TEMPLATE_ROOT, make_project, write
from tools.gate.model import FAIL, GateReport, StageResult
from tools.hooks import guard_files, stop_gate
from tools.hooks.stop_gate import GateOutcome

pytestmark = pytest.mark.tooling


def run_hook(module: str, stdin: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", f"tools.hooks.{module}"],
        input=stdin,
        cwd=TEMPLATE_ROOT,
        env=os.environ | env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


# --- guard_files -----------------------------------------------------------------------------


def edit(root: Path, path: str, tool: str = "Edit", key: str = "file_path") -> dict[str, Any] | None:
    return guard_files.decide({"tool_name": tool, "tool_input": {key: path}, "cwd": str(root)}, root)


def decision(answer: dict[str, Any] | None) -> str | None:
    return answer["hookSpecificOutput"]["permissionDecision"] if answer else None


def reason(answer: dict[str, Any] | None) -> str:
    assert answer is not None
    return answer["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.parametrize(
    "relative",
    [
        ".env",
        ".env.local",
        ".env.prod",
        "deploy/.ENV",
        "certs/server.pem",
        "tls.key",
        "id_rsa",
        "keys/id_ed25519.pub",
        "client.p12",
        "secrets/db_password.txt",
        "infra/secrets/token",
    ],
)
def test_secret_files_are_denied(tmp_path: Path, relative: str) -> None:
    answer = edit(tmp_path, str(tmp_path / relative))

    assert decision(answer) == "deny"
    assert answer is not None
    assert answer["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
    assert "secrets or keys" in reason(answer)


@pytest.mark.parametrize(
    "relative",
    [
        ".importlinter",
        "pytest.ini",
        "pyproject.toml",
        "tools/gate/runner.py",
        "tools/hooks/guard_files.py",
        ".claude/settings.json",
        "conftest.py",
        ".fastddd/gate-state.json",
        "tests/conftest.py",
        "tests/contexts/order/conftest.py",
        "tests/tools/conftest.py",
        "tests/network_guard.py",
        "AGENTS.md",
        "CLAUDE.md",
        "agent/rules/testing.md",
        "agent/skills/review-code/SKILL.md",
    ],
)
def test_gate_and_agent_files_ask_the_user(tmp_path: Path, relative: str) -> None:
    answer = edit(tmp_path, str(tmp_path / relative))

    assert decision(answer) == "ask"
    assert f"`{relative}`" in reason(answer)


@pytest.mark.parametrize(
    "relative", [".claude/skills/review-code/SKILL.md", ".cursor/rules/testing.mdc", ".agents/skills/x/SKILL.md"]
)
def test_generated_agent_files_ask_with_the_sync_hint(tmp_path: Path, relative: str) -> None:
    answer = edit(tmp_path, str(tmp_path / relative))

    assert decision(answer) == "ask"
    assert "generated — edit agent/ then run tools.agent_sync" in reason(answer)


@pytest.mark.parametrize(
    "relative",
    [
        ".env.example",
        "app/contexts/order/domain/order.py",
        "tests/contexts/order/test_order_api.py",
        "tests/contexts/order/fakes.py",
        "app/contexts/order/conftest.py",
        "app/contexts/secrets/domain/vault.py",
        "README.md",
        "docs/environment.md",
    ],
)
def test_other_files_pass_through(tmp_path: Path, relative: str) -> None:
    assert edit(tmp_path, str(tmp_path / relative)) is None


def test_relative_paths_resolve_against_the_cwd(tmp_path: Path) -> None:
    assert decision(edit(tmp_path, "pytest.ini")) == "ask"
    assert decision(edit(tmp_path, "app/../.env")) == "deny"
    assert edit(tmp_path, "app/main.py") is None


def test_notebook_path_is_checked(tmp_path: Path) -> None:
    answer = edit(tmp_path, str(tmp_path / "secrets/analysis.ipynb"), tool="NotebookEdit", key="notebook_path")

    assert decision(answer) == "deny"


def test_paths_outside_the_project(tmp_path: Path) -> None:
    root, outside = tmp_path / "project", tmp_path / "elsewhere"

    assert edit(root, str(outside / "pyproject.toml")) is None
    assert decision(edit(root, str(outside / ".ssh/id_rsa"))) == "deny"


def test_a_symlink_to_a_secret_is_denied(tmp_path: Path) -> None:
    write(tmp_path / ".env", "TOKEN=x\n")
    link = tmp_path / "notes.txt"
    try:
        link.symlink_to(tmp_path / ".env")
    except OSError:
        pytest.skip("symlinks are not available on this system")

    assert decision(edit(tmp_path, str(link))) == "deny"


def test_input_without_a_path_is_ignored(tmp_path: Path) -> None:
    assert guard_files.decide({"tool_name": "Edit", "tool_input": {}}, tmp_path) is None
    assert guard_files.decide({}, tmp_path) is None


def test_guard_files_command(tmp_path: Path) -> None:
    env = {"CLAUDE_PROJECT_DIR": str(tmp_path)}

    denied = run_hook("guard_files", json.dumps({"tool_input": {"file_path": str(tmp_path / ".env")}}), env)
    allowed = run_hook("guard_files", json.dumps({"tool_input": {"file_path": str(tmp_path / "app/x.py")}}), env)

    assert denied.returncode == 0
    assert decision(json.loads(denied.stdout)) == "deny"
    assert allowed.returncode == 0
    assert allowed.stdout == ""


def test_guard_files_asks_when_it_cannot_read_the_input(tmp_path: Path) -> None:
    result = run_hook("guard_files", "not json", {"CLAUDE_PROJECT_DIR": str(tmp_path)})

    assert result.returncode == 0
    answer = json.loads(result.stdout)
    assert decision(answer) == "ask"
    assert "could not check this edit" in reason(answer)


# --- stop_gate -------------------------------------------------------------------------------

PASSED = GateOutcome(0, "[gate] PASS (6 stages, 1.0s)")
LINT_FAILED = GateOutcome(
    2, "[gate] lint FAIL (0.1s)\n  app/x.py:1:8: F401 `os` imported but unused\n[gate] FAIL lint (exit 2)", "lint:1"
)
TESTS_FAILED = GateOutcome(
    2, "[gate] tests FAIL (1.0s)\n  tests/test_x.py:3: test_x\n[gate] FAIL tests (exit 2)", "t:2"
)
CANNOT_RUN = GateOutcome(1, "[gate] lint ERROR (0.0s)\n  `ruff` not found\n[gate] CANNOT RUN lint (exit 1)")


class FakeGate:
    def __init__(self, *outcomes: GateOutcome) -> None:
        self.outcomes = list(outcomes)
        self.calls = 0

    def __call__(self, root: Path) -> GateOutcome:
        self.calls += 1
        return self.outcomes[min(self.calls, len(self.outcomes)) - 1]


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    write(root / ".gitignore", ".fastddd/\n")
    return root


def state(root: Path) -> dict[str, Any]:
    return json.loads((root / stop_gate.STATE_FILE).read_text(encoding="utf-8"))


def test_clean_tree_allows_the_stop_without_running_the_gate(repo: Path) -> None:
    gate = FakeGate(LINT_FAILED)

    assert stop_gate.decide(repo, gate) is None
    assert gate.calls == 0


@pytest.mark.parametrize("changed", ["README.md", "docs/environment.md", ".claude/settings.json", "notes/agent/x.md"])
def test_other_changes_do_not_run_the_gate(repo: Path, changed: str) -> None:
    write(repo / changed, "# notes\n")
    gate = FakeGate(LINT_FAILED)

    assert stop_gate.decide(repo, gate) is None
    assert gate.calls == 0


@pytest.mark.parametrize(
    "changed",
    [
        "app/x.py",
        "pyproject.toml",
        "pytest.ini",
        ".importlinter",
        "AGENTS.md",
        "CLAUDE.md",
        "agent/rules/testing.md",
        ".claude/skills/review-code/SKILL.md",
        ".cursor/rules/testing.mdc",
        ".agents/skills/review-code/SKILL.md",
    ],
)
def test_python_gate_config_and_agent_changes_run_the_gate(repo: Path, changed: str) -> None:
    write(repo / changed, "# changed\n")
    gate = FakeGate(PASSED)

    assert stop_gate.decide(repo, gate) is None
    assert gate.calls == 1


def test_agent_paths_are_relative_to_the_project_inside_a_larger_repository(repo: Path) -> None:
    project = repo / "services/api"
    write(project / "README.md", "# api\n")
    write(repo / "agent/rules/elsewhere.md", "# not this project\n")
    gate = FakeGate(PASSED)

    assert stop_gate.decide(project, gate) is None
    assert gate.calls == 0

    write(project / "agent/rules/testing.md", "# changed\n")
    assert stop_gate.decide(project, gate) is None
    assert gate.calls == 1


def test_a_pass_is_remembered_until_something_changes(repo: Path) -> None:
    write(repo / "app.py", "x = 1\n")
    gate = FakeGate(PASSED)

    assert stop_gate.decide(repo, gate) is None
    assert stop_gate.decide(repo, gate) is None
    assert gate.calls == 1

    write(repo / "app.py", "x = 100\n")
    assert stop_gate.decide(repo, gate) is None
    assert gate.calls == 2


def test_outside_a_git_repository_the_gate_always_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    root = tmp_path / "plain"
    root.mkdir()
    gate = FakeGate(PASSED)

    assert stop_gate.decide(root, gate) is None
    assert gate.calls == 1


def test_a_failure_blocks_with_the_gate_output(repo: Path) -> None:
    write(repo / "app/x.py", "import os\n")

    answer = stop_gate.decide(repo, FakeGate(LINT_FAILED))

    assert answer is not None
    assert answer["decision"] == "block"
    assert LINT_FAILED.text in answer["reason"]
    assert "Attempt 1/3" in answer["reason"]
    assert state(repo)["count"] == 1


def test_the_same_failure_three_times_hands_over_to_a_human(repo: Path) -> None:
    write(repo / "app/x.py", "import os\n")
    gate = FakeGate(LINT_FAILED)

    first = stop_gate.decide(repo, gate)
    second = stop_gate.decide(repo, gate)
    third = stop_gate.decide(repo, gate)
    fourth = stop_gate.decide(repo, gate)

    assert first is not None and "Attempt 1/3" in first["reason"]
    assert second is not None and "Attempt 2/3" in second["reason"]
    assert third is not None and third["decision"] == "block"
    assert "Stop retrying. Tell the user" in third["reason"]
    assert fourth is not None and "decision" not in fourth
    assert "handed over" in fourth["systemMessage"]
    assert gate.calls == 3  # nothing changed after the hand-over: the gate is not run again

    write(repo / "app/x.py", "import os  # still failing\n")
    fifth = stop_gate.decide(repo, gate)
    assert fifth is not None and "decision" not in fifth
    assert gate.calls == 4


def test_a_different_failure_starts_counting_again(repo: Path) -> None:
    gate = FakeGate(LINT_FAILED, LINT_FAILED, TESTS_FAILED)

    for attempt in range(2):
        write(repo / "app/x.py", f"import os  # attempt {attempt}\n")
        stop_gate.decide(repo, gate)
    write(repo / "app/x.py", "import os  # attempt 2\n")
    third = stop_gate.decide(repo, gate)

    assert third is not None
    assert "Attempt 1/3" in third["reason"]
    assert TESTS_FAILED.text in third["reason"]


def test_an_attempt_that_changed_nothing_counts_as_the_same_failure(repo: Path) -> None:
    write(repo / "app/x.py", "import os\n")
    gate = FakeGate(LINT_FAILED, TESTS_FAILED, LINT_FAILED)

    stop_gate.decide(repo, gate)
    second = stop_gate.decide(repo, gate)
    third = stop_gate.decide(repo, gate)

    assert second is not None and "Attempt 2/3" in second["reason"]
    assert third is not None and "Stop retrying" in third["reason"]


def test_blocks_in_a_row_within_a_turn_are_capped(repo: Path) -> None:
    outcomes = [GateOutcome(2, f"[gate] FAIL lint (exit 2) #{n}", f"lint:{n}") for n in range(10)]
    gate = FakeGate(*outcomes)
    answers = []
    for attempt in range(stop_gate.MAX_BLOCKS + 1):
        write(repo / "app/x.py", f"import os  # attempt {attempt}\n")
        answers.append(stop_gate.decide(repo, gate, stop_hook_active=attempt > 0))

    assert all("Attempt 1/3" in answer["reason"] for answer in answers[: stop_gate.MAX_BLOCKS - 1])
    assert "Stop retrying" in answers[stop_gate.MAX_BLOCKS - 1]["reason"]
    assert "decision" not in answers[-1]  # handed over: the next stop in the same turn is allowed
    assert gate.calls == stop_gate.MAX_BLOCKS


def test_a_new_turn_resets_the_block_cap(repo: Path) -> None:
    outcomes = [GateOutcome(2, f"[gate] FAIL lint (exit 2) #{n}", f"lint:{n}") for n in range(10)]
    gate = FakeGate(*outcomes)
    for attempt in range(stop_gate.MAX_BLOCKS + 2):
        write(repo / "app/x.py", f"import os  # attempt {attempt}\n")
        answer = stop_gate.decide(repo, gate, stop_hook_active=False)
        assert answer is not None and "Attempt 1/3" in answer["reason"]


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


def test_committed_changes_since_the_last_pass_are_checked(repo: Path) -> None:
    write(repo / "README.md", "# x\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")
    gate = FakeGate(LINT_FAILED)
    assert stop_gate.decide(repo, gate) is None  # clean tree: HEAD is remembered as the baseline
    assert gate.calls == 0

    write(repo / "app/x.py", "import os\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "failing code")
    answer = stop_gate.decide(repo, gate)  # clean tree again, but the commit changed Python code

    assert answer is not None and answer["decision"] == "block"
    assert gate.calls == 1


def test_committing_code_that_passed_does_not_rerun_the_gate(repo: Path) -> None:
    write(repo / "README.md", "# x\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")
    write(repo / "app/x.py", "VALUE = 1\n")
    gate = FakeGate(PASSED)
    assert stop_gate.decide(repo, gate) is None

    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "passing code")
    assert stop_gate.decide(repo, gate) is None
    assert gate.calls == 1


def test_a_pass_resets_the_count(repo: Path) -> None:
    write(repo / "app/x.py", "import os\n")
    gate = FakeGate(LINT_FAILED, LINT_FAILED, PASSED, LINT_FAILED)

    for _ in range(3):
        stop_gate.decide(repo, gate)
    write(repo / "app/x.py", "import os  # again\n")
    answer = stop_gate.decide(repo, gate)

    assert answer is not None
    assert "Attempt 1/3" in answer["reason"]


def test_a_gate_that_cannot_run_allows_the_stop_with_a_warning(repo: Path) -> None:
    write(repo / "app/x.py", "import os\n")

    answer = stop_gate.decide(repo, FakeGate(CANNOT_RUN))

    assert answer is not None
    assert "decision" not in answer
    assert "could not run" in answer["systemMessage"]


def test_signature_ignores_line_numbers() -> None:
    def report(location: str) -> GateReport:
        return GateReport("quick", [StageResult("lint", status=FAIL, locations=[location])], 0.1)

    moved = stop_gate.signature_of(report("app/x.py:3:1: F401 `os` imported but unused"))
    same = stop_gate.signature_of(report("app/x.py:9:1: F401 `os` imported but unused"))
    other = stop_gate.signature_of(report("app/y.py:3:1: F401 `os` imported but unused"))

    assert moved == same != other
    assert moved.startswith("lint:")


def test_signature_ignores_error_messages_but_not_the_test() -> None:
    def report(location: str) -> GateReport:
        return GateReport("quick", [StageResult("tests", status=FAIL, locations=[location])], 0.1)

    first = stop_gate.signature_of(report("tests/test_x.py:8: test_a - KeyError: 'id-4f1c9a'"))
    again = stop_gate.signature_of(report("tests/test_x.py:9: test_a - KeyError: 'id-77be02'"))
    other = stop_gate.signature_of(report("tests/test_x.py:8: test_b - KeyError: 'id-4f1c9a'"))

    assert first == again != other


def test_stop_hook_active_is_read_from_the_input(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[bool] = []

    def fake_decide(root: Path, run_gate: object, *, stop_hook_active: bool = False) -> None:
        seen.append(stop_hook_active)

    monkeypatch.setattr(stop_gate, "decide", fake_decide)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    for payload in ('{"stop_hook_active": true}', '{"stop_hook_active": false}', "{}"):
        monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
        stop_gate.main()

    assert seen == [True, False, False]


def test_an_internal_error_allows_the_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken_gate(root: Path) -> GateOutcome:
        raise RuntimeError("gate exploded")

    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    monkeypatch.setattr(stop_gate, "run_quick_gate", broken_gate)
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"hook_event_name": "Stop"}'))

    assert stop_gate.main() == 0

    answer = json.loads(capsys.readouterr().out)
    assert "decision" not in answer
    assert "RuntimeError: gate exploded" in answer["systemMessage"]


def test_unreadable_input_allows_the_stop(tmp_path: Path) -> None:
    result = run_hook("stop_gate", "not json", {"CLAUDE_PROJECT_DIR": str(tmp_path)})

    assert result.returncode == 0
    answer = json.loads(result.stdout)
    assert "decision" not in answer
    assert "stop hook error" in answer["systemMessage"]


def test_stop_hook_blocks_on_a_real_gate_failure(tmp_path: Path) -> None:
    root = make_project(tmp_path / "project")
    write(root / "app/models.py")  # not allowed under app/: the structure stage fails first

    result = run_hook(
        "stop_gate",
        json.dumps({"hook_event_name": "Stop", "stop_hook_active": False}),
        {"CLAUDE_PROJECT_DIR": str(root), "GIT_CEILING_DIRECTORIES": str(tmp_path)},
    )

    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert answer["decision"] == "block"
    assert "app/models.py: not allowed directly under app/" in answer["reason"]
    assert "[gate] FAIL structure (exit 2)" in answer["reason"]
    assert state(root)["count"] == 1
