#!/usr/bin/env bash
# shellcheck shell=bash
#
# Shared (stack-agnostic) skill installation into a project.
# Sourced by scripts that already run with `set -euo pipefail`; defines functions only.
# Callers may run these functions in an `if`/`||` context, where `set -e` is off: every step
# that can fail therefore returns explicitly.
# Keep it bash 3.2 compatible (macOS): no mapfile, no associative arrays,
# and never expand an empty array under `set -u`.
#
# v2 project (has tools/agent_sync/): copy each skill to agent/skills/<skill>/ and run
#   `python -m tools.agent_sync`, which generates .claude/, .cursor/ and .agents/ files.
#   A locally edited agent/skills/<skill>/ is moved to .fastddd/replaced-skills/<time>/ first.
#   agent_sync never touches files without its marker and refuses to run while such a file has
#   the name of a source skill or rule (usually a v1 copy); nothing is deleted here.
# v1 project (no tools/agent_sync/): copy straight into the tool folders, as v1 did
#   (an existing copy is replaced):
#   claude -> .claude/skills/fastddd/<skill>/ + .claude/commands/fastddd/<skill>.md
#   codex  -> .agents/skills/<skill>/
#   cursor -> .cursor/skills/<skill>/

FASTDDD_ADAPTERS="claude codex cursor"
# Command prefix chosen by fastddd_find_python (array, e.g. `uv run --no-sync python`).
FASTDDD_PYTHON=()

# Print shared skill names: every <catalog>/skills/<name>/ that has a SKILL.md.
fastddd_list_shared_skills() {
  local catalog_root="$1"
  local skill_md

  for skill_md in "$catalog_root"/skills/*/SKILL.md; do
    [[ -f "$skill_md" ]] || continue
    basename "$(dirname "$skill_md")"
  done
}

# Pick a Python >= 3.11 launcher for <project-dir> and store it in FASTDDD_PYTHON.
# Order: `uv run --no-sync python` (when .venv exists), `uv run python`, python3, python.
fastddd_find_python() {
  local dir="$1"
  local check='import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'
  local candidate

  FASTDDD_PYTHON=()

  if command -v uv >/dev/null 2>&1; then
    if [[ -d "$dir/.venv" ]] && (cd "$dir" && uv run --no-sync python -c "$check") >/dev/null 2>&1; then
      FASTDDD_PYTHON=(uv run --no-sync python)
      return 0
    fi
    echo "Preparing the project environment with uv (first run downloads dependencies) ..."
    if (cd "$dir" && uv run python -c "$check") >/dev/null; then
      FASTDDD_PYTHON=(uv run python)
      return 0
    fi
    echo "uv could not provide Python >= 3.11 here; trying python3/python." >&2
  fi

  for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c "$check" >/dev/null 2>&1; then
      FASTDDD_PYTHON=("$candidate")
      return 0
    fi
  done

  return 1
}

# Run `python -m tools.agent_sync` in <project-dir>.
# No usable Python: print the command for the user and return 0 (the project is still usable).
# agent_sync itself fails: explain, print the command and return its exit code.
fastddd_run_agent_sync() {
  local target="$1"
  local status=0
  local where

  where="$(printf '%q' "$target")"

  if ! fastddd_find_python "$target"; then
    echo "WARN: no Python >= 3.11 found (tried uv, python3, python); agent files were not regenerated." >&2
    echo "      Run this yourself:  cd $where && uv run python -m tools.agent_sync" >&2
    return 0
  fi

  echo "Running: ${FASTDDD_PYTHON[*]} -m tools.agent_sync  (in $target)"
  (cd "$target" && "${FASTDDD_PYTHON[@]}" -m tools.agent_sync) || status=$?

  if [[ "$status" -ne 0 ]]; then
    {
      echo "ERROR: agent_sync failed (exit $status)."
      echo "       Paths reported as colliding with agent/... have the name of a skill or rule in agent/"
      echo "       but no agent_sync marker; they are usually v1 copies. This script deleted nothing."
      echo "       Move or delete them (or fix the problem above), then run:"
      echo "         cd $where && ${FASTDDD_PYTHON[*]} -m tools.agent_sync"
    } >&2
    return "$status"
  fi
}

# Copy one skill directory to <dest>, replacing an older copy.
_fastddd_copy_skill() {
  local src="$1"
  local dest="$2"

  rm -rf "${dest:?}" || return 1
  mkdir -p "$(dirname "$dest")" || return 1
  cp -R "$src" "$dest" || return 1
}

# Move <dest> into <backup-dir> when it differs from <src> (a locally edited copy).
_fastddd_backup_if_modified() {
  local src="$1"
  local dest="$2"
  local backup_dir="$3"

  [[ -e "$dest" ]] || return 0
  if diff -r "$src" "$dest" >/dev/null 2>&1; then
    return 0
  fi
  mkdir -p "$backup_dir" || return 1
  mv "$dest" "$backup_dir/" || return 1
  echo "Moved locally modified $dest to $backup_dir/"
}

# fastddd_install_shared_skills <catalog-root> <project-dir> [adapter ...]
# Adapters (claude, codex, cursor) only matter for v1 projects; default is all three.
fastddd_install_shared_skills() {
  local catalog_root="$1"
  local target="$2"
  shift 2

  local adapters="$*"
  local names=()
  local count=0
  local name adapter backup_dir

  if [[ -z "$adapters" ]]; then
    adapters="$FASTDDD_ADAPTERS"
  fi

  if [[ ! -d "$target" ]]; then
    echo "Target project not found: $target" >&2
    return 1
  fi

  while IFS= read -r name; do
    names+=("$name")
    count=$((count + 1))
  done < <(fastddd_list_shared_skills "$catalog_root")

  if [[ "$count" -eq 0 ]]; then
    echo "No shared skills found under $catalog_root/skills/*/SKILL.md" >&2
    return 1
  fi

  if [[ -d "$target/tools/agent_sync" ]]; then
    if [[ "$adapters" != "$FASTDDD_ADAPTERS" ]]; then
      echo "Note: this project uses tools/agent_sync, which always generates files for all tools."
    fi
    backup_dir="$target/.fastddd/replaced-skills/$(date +%Y%m%d-%H%M%S)"
    for name in "${names[@]}"; do
      _fastddd_backup_if_modified "$catalog_root/skills/$name" "$target/agent/skills/$name" "$backup_dir" ||
        return 1
      _fastddd_copy_skill "$catalog_root/skills/$name" "$target/agent/skills/$name" || return 1
      echo "Copied shared skill: agent/skills/$name"
    done

    if [[ -d "$target/.claude/skills/fastddd" || -d "$target/.claude/commands/fastddd" ]]; then
      echo "Note: v1 copies in .claude/skills/fastddd/ and .claude/commands/fastddd/ are no longer updated;"
      echo "      the shared skills now live in agent/skills/. Delete the old folders when convenient."
    fi

    fastddd_run_agent_sync "$target"
    return
  fi

  echo "No tools/agent_sync in $target; copying skills straight into tool folders (v1 layout)."
  for adapter in $adapters; do
    case "$adapter" in
      claude)
        mkdir -p "$target/.claude/commands/fastddd" || return 1
        for name in "${names[@]}"; do
          _fastddd_copy_skill "$catalog_root/skills/$name" "$target/.claude/skills/fastddd/$name" || return 1
          cp "$catalog_root/skills/$name/SKILL.md" "$target/.claude/commands/fastddd/$name.md" || return 1
          echo "Synced shared skill (claude): $name"
        done
        ;;
      codex)
        for name in "${names[@]}"; do
          _fastddd_copy_skill "$catalog_root/skills/$name" "$target/.agents/skills/$name" || return 1
          echo "Synced shared skill (codex): $name"
        done
        ;;
      cursor)
        for name in "${names[@]}"; do
          _fastddd_copy_skill "$catalog_root/skills/$name" "$target/.cursor/skills/$name" || return 1
          echo "Synced shared skill (cursor): $name"
        done
        ;;
      *)
        echo "Unknown adapter: $adapter (expected: $FASTDDD_ADAPTERS)" >&2
        return 1
        ;;
    esac
  done
}
