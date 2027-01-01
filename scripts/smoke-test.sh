#!/usr/bin/env bash
# Smoke test of the v2 workflow on a project generated from this checkout:
#   create (local mode, shared skills) -> uv sync --extra dev -> gate -> scaffold context order -> gate
# Also checks that create.sh fails when a shared skill cannot be copied (regression).
# Prints PASS/FAIL/SKIP per step and exits 1 when any step did not pass (N/A does not count).
# Nested scripts run with the same bash as this one ("$BASH"), e.g. /bin/bash 3.2 on macOS.
#
# Usage: bash scripts/smoke-test.sh [--template <name>] [--keep]
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE="ddd"
CONTEXT="order"
KEEP=false

usage() {
  cat <<'EOF'
Usage: bash scripts/smoke-test.sh [--template <name>] [--keep]

  --template <name>  Template to test (default: ddd)
  --keep             Keep the temporary project and logs for debugging
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --template)
      TEMPLATE="${2:-}"
      if [[ -z "$TEMPLATE" ]]; then
        echo "--template requires a value." >&2
        exit 1
      fi
      shift 2
      ;;
    --keep)
      KEEP=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/fastddd-smoke.XXXXXX")"
PROJECT="$WORKDIR/smoke-app"
LOGDIR="$WORKDIR/logs"
mkdir -p "$LOGDIR"

cleanup() {
  if $KEEP; then
    echo "Kept project and logs: $WORKDIR"
  else
    rm -rf "$WORKDIR"
  fi
}
trap cleanup EXIT

SUMMARY=""
FAILED=0

record() {
  local result="$1"
  local name="$2"
  local note="${3:-}"

  printf '%-4s %s%s\n' "$result" "$name" "${note:+  ($note)}"
  SUMMARY="${SUMMARY}$(printf '%-4s %s%s' "$result" "$name" "${note:+  ($note)}")"$'\n'
  if [[ "$result" != "PASS" && "$result" != "N/A" ]]; then
    FAILED=1
  fi
}

# run_step <name> <command...>: run in the project dir (or WORKDIR before it exists), log output.
run_step() {
  local name="$1"
  shift
  local log="$LOGDIR/${name// /_}.log"
  local dir="$PROJECT"
  local status=0

  [[ -d "$dir" ]] || dir="$WORKDIR"
  echo "---- $name: $*"
  (cd "$dir" && "$@") >"$log" 2>&1 || status=$?

  if [[ "$status" -eq 0 ]]; then
    record PASS "$name"
    return 0
  fi
  echo "     last lines of $name output:"
  tail -n 40 "$log" | sed 's/^/     | /'
  record FAIL "$name" "exit $status"
  return 1
}

check_shared_skills() {
  local skill_md name path missing=0

  for skill_md in "$REPO_ROOT"/skills/*/SKILL.md; do
    [[ -f "$skill_md" ]] || continue
    name="$(basename "$(dirname "$skill_md")")"
    if [[ -d "$PROJECT/tools/agent_sync" ]]; then
      for path in "agent/skills/$name/SKILL.md" ".claude/skills/$name/SKILL.md"; do
        if [[ ! -f "$PROJECT/$path" ]]; then
          echo "missing: $path"
          missing=1
        fi
      done
    elif [[ ! -f "$PROJECT/.claude/skills/fastddd/$name/SKILL.md" ]]; then
      echo "missing: .claude/skills/fastddd/$name/SKILL.md (v1 layout; no tools/agent_sync)"
      missing=1
    fi
  done
  return "$missing"
}

# Regression: a shared skill that cannot be copied must make create.sh fail, not exit 0.
check_copy_failure_fails() {
  local fake="$WORKDIR/fake-catalog"
  local skill_dir broken="" status=0

  mkdir -p "$fake/templates/mini" || return 1
  echo "placeholder" >"$fake/templates/mini/README.md" || return 1
  cp -R "$REPO_ROOT/skills" "$fake/skills" || return 1
  for skill_dir in "$fake"/skills/*/; do
    if [[ -f "$skill_dir/SKILL.md" ]]; then
      broken="$skill_dir/SKILL.md"
      break
    fi
  done
  [[ -n "$broken" ]] || return 1
  chmod 000 "$broken"

  FASTDDD_REPO_ROOT="$fake" "${BASH:-bash}" "$REPO_ROOT/scripts/create.sh" mini "$WORKDIR/copy-fail" \
    --with-shared-skills || status=$?
  chmod 644 "$broken"

  if [[ "$status" -eq 0 ]]; then
    echo "create.sh exited 0 although $broken could not be copied"
    return 1
  fi
  echo "create.sh exited $status as expected"
}

echo "FastDDD smoke test (template: $TEMPLATE, workdir: $WORKDIR, bash: $BASH_VERSION)"

if [[ "$(id -u)" -eq 0 ]]; then
  record N/A "create fails on an uncopyable skill" "running as root: file permissions are not enforced"
else
  run_step "create fails on an uncopyable skill" check_copy_failure_fails || true
fi

if ! command -v uv >/dev/null 2>&1; then
  record FAIL "prerequisites" "uv not found on PATH"
  echo ""
  echo "Summary:"
  printf '%s' "$SUMMARY"
  exit 1
fi

CREATED=false
SYNCED=false
SCAFFOLDED=false

if run_step "create" env FASTDDD_REPO_ROOT="$REPO_ROOT" \
  "${BASH:-bash}" "$REPO_ROOT/scripts/create.sh" "$TEMPLATE" "$PROJECT" --with-shared-skills; then
  CREATED=true
fi

if $CREATED; then
  run_step "shared skills installed" check_shared_skills || true
  if run_step "uv sync --extra dev" uv sync --extra dev; then
    SYNCED=true
  fi
else
  record SKIP "shared skills installed" "create failed"
  record SKIP "uv sync --extra dev" "create failed"
fi

if $SYNCED; then
  run_step "gate (fresh project)" uv run --no-sync python -m tools.gate || true
  if run_step "scaffold context $CONTEXT" uv run --no-sync python -m tools.scaffold context "$CONTEXT"; then
    SCAFFOLDED=true
  fi
else
  record SKIP "gate (fresh project)" "no environment"
  record SKIP "scaffold context $CONTEXT" "no environment"
fi

if $SCAFFOLDED; then
  run_step "gate (after scaffold)" uv run --no-sync python -m tools.gate || true
else
  record SKIP "gate (after scaffold)" "scaffold did not run"
fi

echo ""
echo "Summary:"
printf '%s' "$SUMMARY"

if [[ "$FAILED" -ne 0 ]]; then
  echo "Smoke test FAILED"
  exit 1
fi
echo "Smoke test PASSED"
