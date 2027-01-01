"""Tests for tools/agent_sync (single-source skills and rules).

Every test builds a small project under tmp_path; the real template is never written.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tools.agent_sync import EXIT_DRIFT, EXIT_ERROR, EXIT_OK, run
from tools.agent_sync.core import SKILL_TARGETS, marker_line, marker_source
from tools.agent_sync.frontmatter import FrontmatterError, split_frontmatter

pytestmark = pytest.mark.tooling

TEMPLATE_ROOT = Path(__file__).resolve().parents[2]

DEMO_SKILL = """---
name: demo
description: Demo skill for tests.
---

# Demo

Body.
"""

NOTE_WITH_FRONTMATTER = """---
doc_id: "{x}"
---

# Note
"""


def _write(path: Path, content: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8", newline="")


def _skill(name: str, description: str = "A skill.") -> str:
    return f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    _write(tmp_path / "agent/skills/demo/SKILL.md", DEMO_SKILL)
    _write(tmp_path / "agent/skills/demo/templates/plain.md", "# Plain\r\ntext\r\n")
    _write(tmp_path / "agent/skills/demo/templates/note.md", NOTE_WITH_FRONTMATTER)
    _write(tmp_path / "agent/skills/demo/script.sh", b"echo hi\r\n\x00raw")
    _write(tmp_path / "agent/skills/other/SKILL.md", _skill("other"))
    _write(
        tmp_path / "agent/rules/arch.md",
        '---\ndescription: Layers\nglobs:\n  - "app/**/*.py"\n  - tests/**/*.py\nalwaysApply: false\n---\n\n# Arch\n',
    )
    _write(tmp_path / "agent/rules/always.md", "---\ndescription: Always on\nalwaysApply: true\n---\n# Always\n")
    return tmp_path


def _sync(root: Path) -> tuple[int, list[str]]:
    return run(root, check=False)


def _check(root: Path) -> tuple[int, list[str]]:
    return run(root, check=True)


def _snapshot(root: Path) -> dict[str, tuple[bytes, int]]:
    return {
        p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


# --------------------------------------------------------------------------- sync


def test_sync_creates_every_target_with_marker(project: Path) -> None:
    code, lines = _sync(project)

    assert code == EXIT_OK
    assert lines == ["agent_sync: 17 written, 0 removed, 0 unchanged"]  # 5 files x 3 targets + 2 rules
    for target in SKILL_TARGETS:
        skill = (project / target / "demo/SKILL.md").read_text(encoding="utf-8")
        assert skill.startswith("---\nname: demo\ndescription: Demo skill for tests.\n---\n")
        assert skill.splitlines()[4] == marker_line("agent/skills/demo/SKILL.md")
        assert skill.endswith("\n\n# Demo\n\nBody.\n")

        plain = (project / target / "demo/templates/plain.md").read_bytes()
        assert plain == f"{marker_line('agent/skills/demo/templates/plain.md')}\n# Plain\ntext\n".encode()

        note = (project / target / "demo/templates/note.md").read_text(encoding="utf-8")
        assert note.splitlines()[:4] == [
            "---",
            'doc_id: "{x}"',
            "---",
            marker_line("agent/skills/demo/templates/note.md"),
        ]

        assert (project / target / "demo/script.sh").read_bytes() == b"echo hi\r\n\x00raw"
        assert (project / target / "other/SKILL.md").is_file()
    assert (project / ".cursor/rules/arch.mdc").is_file()
    assert (project / ".cursor/rules/always.mdc").is_file()


def test_generated_skill_frontmatter_still_parses(project: Path) -> None:
    _sync(project)

    data, _, body = split_frontmatter((project / ".claude/skills/demo/SKILL.md").read_text(encoding="utf-8"))

    assert data == {"name": "demo", "description": "Demo skill for tests."}
    assert body.startswith(marker_line("agent/skills/demo/SKILL.md"))


def test_second_sync_writes_nothing(project: Path) -> None:
    _sync(project)
    before = _snapshot(project)

    code, lines = _sync(project)

    assert code == EXIT_OK
    assert lines == ["agent_sync: 0 written, 0 removed, 17 unchanged"]
    assert _snapshot(project) == before


def test_crlf_checkout_of_generated_file_is_in_sync(project: Path) -> None:
    _sync(project)
    target = project / ".claude/skills/demo/SKILL.md"
    target.write_bytes(target.read_bytes().replace(b"\n", b"\r\n"))

    assert _check(project)[0] == EXIT_OK
    assert _sync(project)[1] == ["agent_sync: 0 written, 0 removed, 17 unchanged"]


# --------------------------------------------------------------------------- check


def test_check_passes_after_sync(project: Path) -> None:
    _sync(project)

    code, lines = _check(project)

    assert code == EXIT_OK
    assert lines == ["agent_sync: in sync (17 generated files)"]


def test_check_writes_nothing(project: Path) -> None:
    before = _snapshot(project)

    code, _ = _check(project)

    assert code == EXIT_DRIFT
    assert _snapshot(project) == before


def test_check_reports_edited_generated_file(project: Path) -> None:
    _sync(project)
    edited = project / ".cursor/skills/demo/SKILL.md"
    edited.write_text(edited.read_text(encoding="utf-8") + "hand edit\n", encoding="utf-8")

    code, lines = _check(project)

    assert code == EXIT_DRIFT
    assert lines == [
        "drift: .cursor/skills/demo/SKILL.md (differs)",
        "hint: edit agent/ then run uv run python -m tools.agent_sync",
    ]
    assert _sync(project)[1] == ["agent_sync: 1 written, 0 removed, 16 unchanged"]
    assert _check(project)[0] == EXIT_OK


def test_check_reports_missing_file(project: Path) -> None:
    _sync(project)
    (project / ".agents/skills/demo/templates/note.md").unlink()
    (project / ".cursor/rules/always.mdc").unlink()

    code, lines = _check(project)

    assert code == EXIT_DRIFT
    assert "drift: .agents/skills/demo/templates/note.md (missing)" in lines
    assert "drift: .cursor/rules/always.mdc (missing)" in lines


def test_check_output_is_capped_at_20_lines(tmp_path: Path) -> None:
    for i in range(30):
        _write(tmp_path / f"agent/skills/skill-{i:02d}/SKILL.md", _skill(f"skill-{i:02d}"))

    code, lines = _check(tmp_path)

    assert code == EXIT_DRIFT
    assert len(lines) == 20
    assert lines[-2] == "... and 72 more drift(s)"  # 90 missing files, 18 listed
    assert lines[-1].startswith("hint: ")


# --------------------------------------------------------------------------- stale items and ownership


def test_deleted_source_skill_is_stale(project: Path) -> None:
    _sync(project)
    shutil.rmtree(project / "agent/skills/other")

    code, lines = _check(project)
    assert code == EXIT_DRIFT
    assert lines[:3] == [
        "drift: .agents/skills/other/ (stale)",
        "drift: .claude/skills/other/ (stale)",
        "drift: .cursor/skills/other/ (stale)",
    ]

    assert _sync(project)[1] == ["agent_sync: 0 written, 3 removed, 14 unchanged"]
    for target in SKILL_TARGETS:
        assert not (project / target / "other").exists()
        assert (project / target / "demo/SKILL.md").is_file()
    assert _check(project)[0] == EXIT_OK


def test_generated_file_whose_source_file_was_removed_is_stale(project: Path) -> None:
    _sync(project)
    (project / "agent/skills/demo/templates/plain.md").unlink()

    code, lines = _check(project)
    assert code == EXIT_DRIFT
    assert "drift: .cursor/skills/demo/templates/plain.md (stale)" in lines

    _sync(project)
    assert not (project / ".cursor/skills/demo/templates/plain.md").exists()
    assert (project / ".cursor/skills/demo/templates/note.md").is_file()
    assert _check(project)[0] == EXIT_OK


def test_unknown_file_in_managed_skill_dir_is_an_error_and_kept(project: Path) -> None:
    _sync(project)
    _write(project / ".claude/skills/demo/extra/notes.md", "mine\n")
    _write(project / ".claude/skills/other/NOTES.txt", "mine\n")
    shutil.rmtree(project / "agent/skills/other")  # the managed dir is stale, but holds an unknown file

    for mode in (_check, _sync):
        code, lines = mode(project)
        assert code == EXIT_ERROR
        assert any(".claude/skills/demo/extra/notes.md is not a generated file" in line for line in lines)
        assert any(".claude/skills/other/NOTES.txt is not a generated file" in line for line in lines)
    assert (project / ".claude/skills/demo/extra/notes.md").read_text(encoding="utf-8") == "mine\n"
    assert (project / ".claude/skills/other/SKILL.md").is_file()
    assert (project / ".cursor/skills/other/SKILL.md").is_file()  # nothing is deleted while there are errors


def test_user_copy_of_generated_files_is_never_deleted(project: Path) -> None:
    _sync(project)
    copy = project / ".claude/skills/my-demo"
    shutil.copytree(project / ".claude/skills/demo", copy)
    skill_md = copy / "SKILL.md"
    skill_md.write_text(skill_md.read_text(encoding="utf-8").replace("name: demo", "name: my-demo"), encoding="utf-8")
    _write(copy / "NOTES.txt", "mine\n")
    shutil.copy(project / ".cursor/rules/arch.mdc", project / ".cursor/rules/my-arch.mdc")
    before = _snapshot(project)

    for mode in (_check, _sync):
        code, lines = mode(project)
        assert code == EXIT_ERROR
        assert any(
            line.startswith("error: .claude/skills/my-demo/SKILL.md looks like a copy of a generated file")
            for line in lines
        )
        assert any(line.startswith("error: .cursor/rules/my-arch.mdc looks like a copy") for line in lines)
    assert _snapshot(project) == before


def test_marker_must_be_right_after_frontmatter(project: Path) -> None:
    # A user's own skill that merely mentions the marker further down is not managed.
    user_skill = _skill("mine") + "\n" + marker_line("agent/skills/mine/SKILL.md") + "\n"
    _write(project / ".claude/skills/mine/SKILL.md", user_skill)
    _write(project / ".claude/skills/mine/data.txt", "keep\n")

    assert _sync(project)[0] == EXIT_OK
    assert _check(project)[0] == EXIT_OK
    assert (project / ".claude/skills/mine/SKILL.md").read_text(encoding="utf-8") == user_skill
    assert (project / ".claude/skills/mine/data.txt").is_file()


def test_stale_non_text_file_needs_proof_it_was_generated(project: Path) -> None:
    _sync(project)
    (project / "agent/skills/demo/script.sh").unlink()

    code, lines = _check(project)  # no git history: script.sh cannot be shown to be a generated copy

    assert code == EXIT_ERROR
    assert any(".claude/skills/demo/script.sh is not a generated file" in line for line in lines)
    assert (project / ".claude/skills/demo/script.sh").is_file()


@pytest.mark.skipif(shutil.which("git") is None, reason="needs the git executable")
def test_stale_non_text_file_identical_to_former_source_is_removed(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(project / ".no-global-gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    subprocess.run(["git", "-C", str(project), "add", "agent"], check=True)  # staged, never committed
    _sync(project)
    (project / "agent/skills/demo/script.sh").unlink()
    (project / ".agents/skills/demo/script.sh").write_bytes(b"edited by hand\n")

    code, lines = _check(project)
    assert code == EXIT_ERROR  # the edited copy is no longer byte-identical: kept and reported
    assert lines == [
        "error: .agents/skills/demo/script.sh is not a generated file but sits in the generated folder "
        ".agents/skills/demo/; move it out or delete it, then sync"
    ]

    (project / ".agents/skills/demo/script.sh").unlink()
    assert "drift: .claude/skills/demo/script.sh (stale)" in _check(project)[1]
    assert _sync(project)[0] == EXIT_OK
    assert not (project / ".claude/skills/demo/script.sh").exists()
    assert _check(project)[0] == EXIT_OK


def test_deleted_source_rule_is_stale(project: Path) -> None:
    _sync(project)
    (project / "agent/rules/always.md").unlink()

    assert "drift: .cursor/rules/always.mdc (stale)" in _check(project)[1]
    _sync(project)
    assert not (project / ".cursor/rules/always.mdc").exists()
    assert (project / ".cursor/rules").is_dir()


def test_unmarked_user_files_are_never_touched(project: Path) -> None:
    user_files = {
        ".claude/skills/mine/SKILL.md": _skill("mine"),
        ".claude/skills/mine/data.txt": "keep\n",
        ".agents/skills/notes.md": "loose file\n",
        ".cursor/rules/team.mdc": "---\ndescription: Team rule\nalwaysApply: true\n---\nteam\n",
    }
    for rel, content in user_files.items():
        _write(project / rel, content)
    before = {rel: (project / rel).read_bytes() for rel in user_files}

    assert _sync(project)[0] == EXIT_OK
    assert _check(project)[0] == EXIT_OK
    shutil.rmtree(project / "agent/skills/other")
    (project / "agent/rules/always.md").unlink()
    assert _sync(project)[0] == EXIT_OK

    assert {rel: (project / rel).read_bytes() for rel in user_files} == before


def test_unmarked_dir_with_a_source_name_blocks_sync(project: Path) -> None:
    _write(project / ".cursor/skills/demo/SKILL.md", "my own demo\n")
    _write(project / ".cursor/rules/arch.mdc", "my own rule\n")

    code, lines = _sync(project)

    assert code == EXIT_ERROR
    assert any(".cursor/skills/demo/ exists but its SKILL.md has no agent_sync marker" in line for line in lines)
    assert any(".cursor/rules/arch.mdc exists but has no agent_sync marker" in line for line in lines)
    assert not (project / ".claude").exists()  # nothing written while there are errors
    assert (project / ".cursor/skills/demo/SKILL.md").read_text(encoding="utf-8") == "my own demo\n"
    assert _check(project)[0] == EXIT_ERROR


# --------------------------------------------------------------------------- invalid sources


@pytest.mark.parametrize(
    ("rel", "content", "message"),
    [
        ("agent/skills/demo/SKILL.md", "# no frontmatter\n", "missing frontmatter"),
        ("agent/skills/demo/SKILL.md", "---\nname: demo\ndescription: x\n", "unterminated frontmatter"),
        ("agent/skills/demo/SKILL.md", _skill("wrong"), "must equal the directory name 'demo'"),
        ("agent/skills/demo/SKILL.md", "---\nname: demo\n---\n", "'description' is required"),
        ("agent/skills/demo/SKILL.md", "---\nname: demo\ndescription: >\n  folded\n---\n", "block scalars"),
        ("agent/skills/Bad_Name/SKILL.md", _skill("Bad_Name"), "lowercase letters"),
        ("agent/skills/empty/notes.md", "no SKILL.md here\n", "missing SKILL.md"),
        ("agent/rules/arch.md", "---\ndescription: x\nalwaysApply: yes please\n---\n", "'alwaysApply' must be"),
        ("agent/rules/arch.md", "---\ndescription: x\nalwaysapply: true\n---\n", "unknown frontmatter key"),
        ("agent/rules/arch.md", "---\nglobs: a\n---\n", "'description' is required"),
        ("agent/rules/my rule.md", "---\ndescription: x\n---\n", "names may only use"),
        ("agent/skills/demo/my notes.md", "notes\n", "names may only use"),
        ("agent/skills/demo/sub dir/a.md", "a\n", "names may only use"),
    ],
)
def test_invalid_source_exits_1_and_writes_nothing(project: Path, rel: str, content: str, message: str) -> None:
    _write(project / rel, content)

    for mode in (_check, _sync):
        code, lines = mode(project)
        assert code == EXIT_ERROR
        assert any(line.startswith("error: ") and message in line for line in lines), lines
    assert not (project / ".claude").exists()


def test_missing_agent_dir_exits_1(tmp_path: Path) -> None:
    code, lines = _check(tmp_path)

    assert code == EXIT_ERROR
    assert lines[0].startswith("error: agent/ not found")


def test_empty_agent_dir_is_valid(tmp_path: Path) -> None:
    (tmp_path / "agent").mkdir()

    assert _sync(tmp_path) == (EXIT_OK, ["agent_sync: 0 written, 0 removed, 0 unchanged"])
    assert _check(tmp_path) == (EXIT_OK, ["agent_sync: in sync (0 generated files)"])


# --------------------------------------------------------------------------- rule rendering


def _mdc_header(root: Path, rule: str) -> list[str]:
    return (root / f".cursor/rules/{rule}.mdc").read_text(encoding="utf-8").splitlines()[:6]


@pytest.mark.parametrize(
    ("frontmatter", "expected"),
    [
        (
            'description: Layers\nglobs:\n  - "app/**/*.py"\n  - tests/**/*.py\nalwaysApply: false',
            ["description: Layers", "globs: app/**/*.py,tests/**/*.py", "alwaysApply: false"],
        ),
        (
            "description: Layers\nglobs: app/**/*.py, tests/**/*.py",
            ["description: Layers", "globs: app/**/*.py,tests/**/*.py", "alwaysApply: false"],
        ),
        (
            'description: Layers\nglobs: ["**/*.py"]\nalwaysApply: true',
            ["description: Layers", "globs: **/*.py", "alwaysApply: true"],
        ),
        (
            "description: 'Rules: always'\nalwaysApply: true",
            ['description: "Rules: always"', "globs:", "alwaysApply: true"],
        ),
    ],
)
def test_rule_renders_cursor_frontmatter(tmp_path: Path, frontmatter: str, expected: list[str]) -> None:
    _write(tmp_path / "agent/rules/r.md", f"---\n{frontmatter}\n---\n\n# Rule\r\nbody\r\n")

    assert _sync(tmp_path)[0] == EXIT_OK

    text = (tmp_path / ".cursor/rules/r.mdc").read_text(encoding="utf-8")
    assert text.splitlines()[:6] == ["---", *expected, "---", marker_line("agent/rules/r.md")]
    assert text.endswith("\n\n# Rule\nbody\n")


def test_readme_in_rules_is_ignored(tmp_path: Path) -> None:
    _write(tmp_path / "agent/rules/README.md", "# About rules\n")

    assert _sync(tmp_path) == (EXIT_OK, ["agent_sync: 0 written, 0 removed, 0 unchanged"])


@pytest.mark.parametrize("source", ["agent/skills/demo/SKILL.md", "agent/rules/a b; c.md"])
def test_marker_round_trips(source: str) -> None:
    assert marker_source(marker_line(source)) == source
    assert marker_source(marker_line(source) + "  ") == source
    assert marker_source("<!-- some other comment -->") is None


# --------------------------------------------------------------------------- frontmatter parser


def test_frontmatter_parser_accepts_the_supported_subset() -> None:
    text = (
        "---\n"
        "# comment\n"
        "plain: value  # trailing comment\n"
        'double: "a \\"b\\" c"\n'
        "single: 'it''s'\n"
        "flag: true\n"
        "inline: [a, 'b']\n"
        "block:\n"
        "- x\n"
        '- "y"\n'
        "empty:\n"
        "---\n"
        "body\n"
    )

    data, header, body = split_frontmatter(text)

    assert data == {
        "plain": "value",
        "double": 'a "b" c',
        "single": "it's",
        "flag": True,
        "inline": ["a", "b"],
        "block": ["x", "y"],
        "empty": "",
    }
    assert header + body == text


@pytest.mark.parametrize(
    "frontmatter",
    ["a: 1\na: 2", "a:\n  nested: 1", "not a key", 'a: "open', "a: [1, 2"],
)
def test_frontmatter_parser_rejects_unsupported_syntax(frontmatter: str) -> None:
    with pytest.raises(FrontmatterError):
        split_frontmatter(f"---\n{frontmatter}\n---\n")


# --------------------------------------------------------------------------- command line


def test_module_entrypoint_exit_codes(project: Path) -> None:
    def cli(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "tools.agent_sync", "--root", str(project), *args],
            cwd=TEMPLATE_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    assert cli("--check").returncode == EXIT_DRIFT
    synced = cli()
    assert synced.returncode == EXIT_OK, synced.stderr
    assert synced.stdout.strip() == "agent_sync: 17 written, 0 removed, 0 unchanged"
    assert cli("--check").returncode == EXIT_OK
