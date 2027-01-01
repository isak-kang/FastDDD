"""Validate the skill sources of the FastDDD catalog.

Checks
  1. Frontmatter of ``skills/*/SKILL.md`` (shared skills) and ``templates/*/agent/skills/*/SKILL.md``
     (template skill sources): ``name`` equals the directory name and ``description`` is not empty.
  2. For every template that ships ``tools/agent_sync/``: ``python -m tools.agent_sync --check``
     (cwd = template) reports that generated agent files match their sources.
     Needs Python >= 3.11; skipped with a warning when none is available.

Usage: python3 scripts/validate-skills.py
Exit code: 0 when every check passes, 1 otherwise.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIN_PYTHON = (3, 11)
BLOCK_SCALAR_MARKERS = {"|", "|-", "|+", ">", ">-", ">+"}


def parse_frontmatter(text: str) -> dict[str, str] | None:
    """Return top-level ``key: value`` pairs of a ``---`` frontmatter block, or None if absent.

    Handles the YAML subset skills use: plain or quoted scalars and indented continuation /
    block scalar lines (appended to the previous key).
    """
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return None

    fields: dict[str, str] = {}
    current: str | None = None
    for line in lines[1:]:
        if line.strip() == "---":
            return fields
        if line[:1] in (" ", "\t"):
            if current is not None and line.strip():
                fields[current] = f"{fields[current]} {line.strip()}".strip()
            continue
        key, sep, value = line.partition(":")
        if not sep or not key.strip() or key.lstrip().startswith("#"):
            current = None
            continue
        current = key.strip()
        value = value.strip()
        if value in BLOCK_SCALAR_MARKERS:
            value = ""
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1].strip()
        fields[current] = value
    return None  # no closing ---


def rel(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def skill_dirs() -> list[Path]:
    bases = [ROOT / "skills", *sorted(ROOT.glob("templates/*/agent/skills"))]
    found: list[Path] = []
    for base in bases:
        if not base.is_dir():
            continue
        for child in sorted(base.iterdir()):
            if child.is_dir() and not child.name.startswith((".", "_")):
                found.append(child)
    return found


def check_skill(skill_dir: Path) -> list[str]:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return [f"{rel(skill_dir)}: missing SKILL.md"]

    fields = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
    if fields is None:
        return [f"{rel(skill_md)}: missing or unterminated frontmatter (--- ... ---)"]

    errors: list[str] = []
    name = fields.get("name", "")
    if not name:
        errors.append(f"{rel(skill_md)}: frontmatter 'name' is missing")
    elif name != skill_dir.name:
        errors.append(f"{rel(skill_md)}: name '{name}' does not match directory '{skill_dir.name}'")
    if not fields.get("description"):
        errors.append(f"{rel(skill_md)}: frontmatter 'description' is missing or empty")
    return errors


def find_python() -> str | None:
    if sys.version_info >= MIN_PYTHON:
        return sys.executable
    for candidate in ("python3.13", "python3.12", "python3.11"):
        path = shutil.which(candidate)
        if path:
            return path
    return None


def check_agent_sync(template: Path, python: str) -> list[str]:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    result = subprocess.run(
        [python, "-m", "tools.agent_sync", "--check"],
        cwd=template,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode == 0:
        print(f"ok   {rel(template)}: agent_sync --check (generated agent files match sources)")
        return []

    kind = {1: "error", 2: "drift"}.get(result.returncode, f"exit {result.returncode}")
    output = (result.stdout + result.stderr).strip().splitlines()
    tail = "\n".join(f"       {line}" for line in output[-20:])
    return [f"{rel(template)}: agent_sync --check failed ({kind})\n{tail}"]


def main() -> int:
    errors: list[str] = []

    dirs = skill_dirs()
    for skill_dir in dirs:
        errors.extend(check_skill(skill_dir))
    if not errors:
        print(f"ok   frontmatter of {len(dirs)} skill(s): name matches directory, description present")

    skipped = False
    templates = sorted(path.parent.parent for path in ROOT.glob("templates/*/tools/agent_sync") if path.is_dir())
    if templates:
        python = find_python()
        if python is None:
            skipped = True
            print(
                "WARN agent_sync --check skipped: Python >= 3.11 not found "
                f"(running {sys.version_info.major}.{sys.version_info.minor})",
                file=sys.stderr,
            )
        else:
            for template in templates:
                errors.extend(check_agent_sync(template, python))

    if errors:
        print(f"\n{len(errors)} problem(s):", file=sys.stderr)
        for error in errors:
            print(f"FAIL {error}", file=sys.stderr)
        return 1

    if skipped:
        print("Skill frontmatter checks passed; agent_sync --check was SKIPPED (needs Python >= 3.11).")
    else:
        print("All skill checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
