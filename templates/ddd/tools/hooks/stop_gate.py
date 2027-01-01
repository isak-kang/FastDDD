"""Stop hook: ``python -m tools.hooks.stop_gate``.

When git shows changed ``.py`` files, gate configuration (``pyproject.toml``, ``pytest.ini``,
``.importlinter``) or agent files (``AGENTS.md``, ``CLAUDE.md``, ``agent/``, ``.claude/skills/``,
``.cursor/``, ``.agents/``) - uncommitted, or committed since the gate last passed - run
``tools.gate --quick``. A failure blocks the stop and hands the compact gate output to Claude.

Hand-over to a human: the same failure three times in a row (same stage and same files/tests;
an attempt that changed no file counts as the same failure), or six blocks in a row within one
turn whatever the failure. Claude is then told to stop retrying and report, and the next stop is
allowed. Any internal error allows the stop with a warning.

State (failure counter, last result, HEAD at the last pass) lives in ``.fastddd/gate-state.json``
(gitignored).
"""

import hashlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

from tools.hooks.common import emit, project_root, read_payload

if TYPE_CHECKING:
    from tools.gate.model import GateReport

STATE_FILE = Path(".fastddd") / "gate-state.json"
MAX_STRIKES = 3  # the same failure this many times in a row
MAX_BLOCKS = 6  # blocks in a row within one turn, whatever the failure (Claude Code itself stops at 8)
WATCHED_NAMES = frozenset({"pyproject.toml", "pytest.ini", ".importlinter"})
WATCHED_AGENT_FILES = frozenset({"AGENTS.md", "CLAUDE.md"})
WATCHED_AGENT_DIRS = ("agent/", ".claude/skills/", ".cursor/", ".agents/")
GIT_TIMEOUT = 20

RETRY_NOTE = (
    "Fix the failure and finish. Attempt {count}/{limit}: the same failure {limit} times in a row"
    " hands over to a human."
)
HANDOVER_NOTE = (
    "The gate has failed {reason}. Stop retrying. Tell the user that the gate still fails: "
    "the stage, the locations above, what you tried and what you think is wrong. Then end your turn; "
    "the next stop will be allowed."
)

# "path:12:3: text" -> path and text (line numbers dropped); locations without a path are kept as text.
_LOCATION = re.compile(r"^(?P<path>[^\s:]+)(?::\d+)*:(?:\s(?P<rest>.*))?$")


@dataclass
class GateOutcome:
    exit_code: int
    text: str
    signature: str = ""


GateRunner = Callable[[Path], GateOutcome]


def main() -> int:
    try:
        payload = read_payload()
        active = payload.get("stop_hook_active") is True
        answer = decide(project_root(payload), run_quick_gate, stop_hook_active=active)
    except Exception as exc:  # never break the session: allow the stop and say why
        message = f"FastDDD stop hook error ({type(exc).__name__}: {exc}); gate skipped, stop allowed."
        print(message, file=sys.stderr)
        answer = {"systemMessage": message}
    emit(answer)
    return 0


def run_quick_gate(root: Path) -> GateOutcome:
    from tools.gate.runner import render, run_gate

    report = run_gate(root.resolve(), quick=True)
    return GateOutcome(report.exit_code, render(report), signature_of(report))


def signature_of(report: "GateReport") -> str:
    """Identify "the same failure": failing stage plus the files (and test ids) it names.

    Messages are left out on purpose: they can differ on every run (ids, timings, counts).
    """
    failed = report.failed
    if not failed:
        return ""
    stage = failed[0]
    keys: set[str] = set()
    for location in stage.locations:
        if location.startswith("... and "):
            continue
        match = _LOCATION.match(location)
        if match is None:
            keys.add(re.sub(r"\d+", "#", location))
        elif stage.name == "tests":
            test_id = (match.group("rest") or "").split(" - ", 1)[0]
            keys.add(f"{match.group('path')}::{test_id}")
        else:
            keys.add(match.group("path"))
    digest = hashlib.sha256("\n".join(sorted(keys)).encode("utf-8")).hexdigest()[:16]
    return f"{stage.name}:{digest}"


def decide(root: Path, run_gate: GateRunner, *, stop_hook_active: bool = False) -> dict[str, Any] | None:
    """The hook answer (None = allow the stop silently)."""
    state = load_state(root)
    head = git_head(root)
    changed = changed_files(root, since=state.get("base_head"))
    if changed is not None:
        changed = [path for path in changed if is_watched(_relative(path, root))]
        if not changed:
            # Nothing to check: remember HEAD so that later commits are checked against it.
            save_state(root, {"base_head": head} if head else {})
            return None

    fingerprint = fingerprint_of(changed) if changed is not None else ""
    unchanged = bool(fingerprint) and state.get("fingerprint") == fingerprint
    last_failed = state.get("result") == "fail"
    if unchanged and state.get("result") == "pass":
        return None  # nothing changed since the gate last passed
    if last_failed and state.get("handed_over") and (unchanged or stop_hook_active):
        return {"systemMessage": "FastDDD gate still fails (handed over to you); see the earlier gate output."}

    outcome = run_gate(root)
    if outcome.exit_code == 0:
        save_state(root, {"result": "pass", "fingerprint": fingerprint, "base_head": head})
        return None
    base = {"base_head": state["base_head"]} if state.get("base_head") else {}
    if outcome.exit_code != 2:
        save_state(root, {**base, "result": "error", "fingerprint": ""})
        return {"systemMessage": f"FastDDD gate could not run, stop allowed:\n{outcome.text}"}

    # An attempt that changed nothing is a repeat, whatever the gate printed this time.
    same = last_failed and (unchanged or state.get("signature") == outcome.signature)
    count = int(state.get("count", 0)) + 1 if same else 1
    blocks = int(state.get("blocks", 0)) + 1 if stop_hook_active and last_failed else 1
    handed_over = bool(state.get("handed_over")) and same
    new_state = {
        **base,
        "result": "fail",
        "signature": outcome.signature,
        "count": count,
        "blocks": blocks,
        "fingerprint": fingerprint,
    }
    if handed_over:
        save_state(root, {**new_state, "handed_over": True})
        final_line = outcome.text.strip().splitlines()[-1] if outcome.text.strip() else "gate failed"
        return {"systemMessage": f"FastDDD gate still fails (handed over to you): {final_line}"}
    if count >= MAX_STRIKES or blocks >= MAX_BLOCKS:
        save_state(root, {**new_state, "handed_over": True})
        reason = f"the same way {count} times in a row" if count >= MAX_STRIKES else f"{blocks} times in a row"
        return _block(outcome.text, HANDOVER_NOTE.format(reason=reason))
    save_state(root, new_state)
    return _block(outcome.text, RETRY_NOTE.format(count=count, limit=MAX_STRIKES))


def _block(gate_text: str, note: str) -> dict[str, Any]:
    return {"decision": "block", "reason": f"{gate_text}\n\n{note}"}


def is_watched(relative: str) -> bool:
    """Changes (paths relative to the project root) that make the Stop hook run the gate."""
    relative = relative.replace("\\", "/")
    return (
        relative.endswith(".py")
        or PurePosixPath(relative).name in WATCHED_NAMES
        or relative in WATCHED_AGENT_FILES
        or relative.startswith(WATCHED_AGENT_DIRS)
    )


def _relative(path: str, root: Path) -> str:
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return Path(path).as_posix()


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes] | None:
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, timeout=GIT_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        return None


def git_head(root: Path) -> str | None:
    result = _git(root, "rev-parse", "--verify", "-q", "HEAD")
    if result is None or result.returncode != 0:
        return None
    return result.stdout.decode("ascii", "replace").strip() or None


def changed_files(root: Path, since: str | None = None) -> list[str] | None:
    """Absolute paths of changed, deleted and untracked files under ``root`` according to git,
    plus files changed by commits since ``since`` (the HEAD of the last pass).

    None when git cannot tell (git missing, not a repository): then the gate runs anyway.
    """
    top = _git(root, "rev-parse", "--show-toplevel")
    if top is None or top.returncode != 0:
        return None
    status = _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", ".")
    if status is None or status.returncode != 0:
        return None

    toplevel = Path(top.stdout.decode("utf-8", "replace").strip())
    entries = status.stdout.decode("utf-8", "replace").split("\0")
    relative: list[str] = []
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if len(entry) < 4:
            continue
        code, path = entry[:2], entry[3:]
        if "R" in code or "C" in code:
            index += 1  # the next entry is the original path of a rename/copy
        relative.append(path)

    if since:
        committed = _git(root, "diff", "--name-only", "-z", since, "HEAD", "--", ".")
        if committed is None or committed.returncode != 0:
            return None  # the recorded commit is gone (rebase, gc): let the gate decide
        relative.extend(name for name in committed.stdout.decode("utf-8", "replace").split("\0") if name)

    paths = {
        str(toplevel / path)
        for path in relative
        # our own state file, in case .fastddd/ is not gitignored
        if f"/{STATE_FILE.parent.as_posix()}/" not in f"/{path}"
    }
    return sorted(paths)


def fingerprint_of(paths: list[str]) -> str:
    """Identify the current content of the changed files (deleted files count too).

    Content, not size and mtime: two quick edits of the same size can share an mtime tick.
    """
    digest = hashlib.sha256()
    for path in paths:
        try:
            content = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        except OSError:
            content = "deleted"
        digest.update(f"{path}\0{content}\n".encode())
    return digest.hexdigest()


def load_state(root: Path) -> dict[str, Any]:
    try:
        state = json.loads((root / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def save_state(root: Path, state: dict[str, Any]) -> None:
    path = root / STATE_FILE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
        os.replace(temporary, path)
    except OSError:
        pass  # a missing counter must not turn a gate failure into an allowed stop


def clear_state(root: Path) -> None:
    try:
        (root / STATE_FILE).unlink(missing_ok=True)
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(main())
