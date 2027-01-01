#!/usr/bin/env bash
# Install the shared documentation skills (skills/*) into an existing project.
#   ./scripts/bootstrap.sh [target-dir] [options]                      (from a checkout)
#   curl -fsSL .../scripts/bootstrap.sh | bash -s -- [target-dir] [options]
# Without a checkout (or with --ref/--repo) the catalog of <repo>@<ref> is downloaded and that
# catalog's own scripts/bootstrap.sh does the work. The sync-*.sh scripts wrap this one.
# Nothing runs until `main "$@"` on the last line: a truncated download does nothing.
set -euo pipefail

DEFAULT_REPO="${FASTDDD_DEFAULT_REPO:-isak-kang/FastDDD}"
DEFAULT_REF="${FASTDDD_DEFAULT_REF:-dev}"
SCRIPT_PATH="${BASH_SOURCE[0]:-}"
FASTDDD_TMPDIR=""

TARGET=""
ADAPTERS=""
REF="$DEFAULT_REF"
REPO="$DEFAULT_REPO"
REMOTE_REQUESTED=false

usage() {
  cat <<EOF
Usage:
  ./scripts/bootstrap.sh [target-dir] [options]
  curl -fsSL https://raw.githubusercontent.com/${DEFAULT_REPO}/${DEFAULT_REF}/scripts/bootstrap.sh \\
    | bash -s -- [target-dir] [options]

Installs the shared documentation skills (skills/*/SKILL.md) into an existing project
(default target: current directory).
  - Project with tools/agent_sync/ (v2): copies each skill to agent/skills/<skill>/ and runs
    python -m tools.agent_sync, which generates the .claude/, .cursor/ and .agents/ files.
    A locally edited agent/skills/<skill>/ is first moved to .fastddd/replaced-skills/<time>/.
  - Otherwise (v1): copies into .claude/skills/fastddd/ (+ .claude/commands/fastddd/),
    .agents/skills/ and .cursor/skills/. Existing copies there are replaced without a backup.
Shared skills are owned by the catalog: to change one, copy it under a new name instead.

Options:
  --only <claude|codex|cursor>  v1 projects only: limit to one tool (repeatable). Default: all.
  --ref <ref>                   Catalog branch, tag or commit (default: ${DEFAULT_REF})
  --repo <owner/name>           Catalog repository, e.g. a fork (default: ${DEFAULT_REPO})
  -h, --help                    Show this help (downloads nothing)

Options also accept the --name=value form. Put -- before a target that starts with '-'.
From a checkout the local skills are used, unless --ref or --repo is given.
FASTDDD_REPO_ROOT=<checkout> makes a piped script use that local catalog instead of GitHub.
To create a new project, use create.sh instead.
EOF
}

die() {
  echo "$*" >&2
  exit 1
}

cleanup() {
  if [[ -n "${FASTDDD_TMPDIR:-}" ]]; then
    rm -rf "$FASTDDD_TMPDIR"
  fi
}

add_adapter() {
  case "$1" in
    claude | codex | cursor)
      ADAPTERS="${ADAPTERS:+$ADAPTERS }$1"
      ;;
    *)
      die "--only requires one of: claude, codex, cursor"
      ;;
  esac
}

add_positional() {
  if [[ -z "$TARGET" ]]; then
    TARGET="$1"
  else
    echo "Unexpected argument: $1" >&2
    usage >&2
    exit 1
  fi
}

parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --only=*)
        add_adapter "${1#*=}"
        ;;
      --only)
        add_adapter "${2:-}"
        shift
        ;;
      --ref=*)
        REF="${1#*=}"
        [[ -n "$REF" ]] || die "--ref requires a value."
        REMOTE_REQUESTED=true
        ;;
      --ref)
        [[ -n "${2:-}" ]] || die "--ref requires a value."
        REF="$2"
        REMOTE_REQUESTED=true
        shift
        ;;
      --repo=*)
        REPO="${1#*=}"
        [[ -n "$REPO" ]] || die "--repo requires a value."
        REMOTE_REQUESTED=true
        ;;
      --repo)
        [[ -n "${2:-}" ]] || die "--repo requires a value."
        REPO="$2"
        REMOTE_REQUESTED=true
        shift
        ;;
      -h | --help)
        usage
        exit 0
        ;;
      --)
        shift
        while [[ $# -gt 0 ]]; do
          add_positional "$1"
          shift
        done
        break
        ;;
      -*)
        echo "Unknown option: $1" >&2
        usage >&2
        exit 1
        ;;
      *)
        add_positional "$1"
        ;;
    esac
    shift
  done
}

# Download <repo>@<ref> into <dest> with that ref's own catalog-fetch.sh; print the catalog root.
download_catalog() {
  local dest="$1"
  local lib_url="https://raw.githubusercontent.com/${REPO}/${REF}/scripts/lib/catalog-fetch.sh"

  command -v curl >/dev/null 2>&1 || die "curl is required to fetch the FastDDD catalog."
  echo "Fetching FastDDD catalog ${REPO}@${REF} ..." >&2
  if ! curl -fsSL "$lib_url" -o "$dest/catalog-fetch.sh"; then
    die "Failed to download $lib_url (check --repo/--ref)."
  fi
  # shellcheck source=lib/catalog-fetch.sh
  source "$dest/catalog-fetch.sh"
  fastddd_fetch_catalog "$dest/catalog" "$REPO" "$REF"
}

# Hand over to <catalog>/scripts/bootstrap.sh, which then runs in local mode.
delegate() {
  local catalog="$1"
  local args=("$TARGET")
  local adapter

  [[ -f "$catalog/scripts/bootstrap.sh" ]] || die "No scripts/bootstrap.sh in catalog ${REPO}@${REF}."
  if [[ -f "$catalog/scripts/lib/shared-skills.sh" ]]; then
    for adapter in $ADAPTERS; do
      args+=(--only "$adapter")
    done
  elif [[ -n "$ADAPTERS" ]]; then
    echo "Note: ${REPO}@${REF} predates --only; installing for all tools." >&2
  fi
  # v1 scripts call each other directly but are stored without the executable bit.
  chmod +x "$catalog"/scripts/*.sh 2>/dev/null || true
  FASTDDD_REPO_ROOT="$catalog" "${BASH:-bash}" "$catalog/scripts/bootstrap.sh" "${args[@]}"
}

main() {
  local script_dir="" catalog=""

  parse_args ${1+"$@"}

  TARGET="${TARGET:-.}"
  [[ -d "$TARGET" ]] || die "Target project not found: $TARGET"

  trap cleanup EXIT

  if [[ -n "$SCRIPT_PATH" && "$SCRIPT_PATH" != "-" && -f "$SCRIPT_PATH" ]]; then
    script_dir="$(cd "$(dirname "$SCRIPT_PATH")" && pwd)"
  fi

  # Running from a v2 checkout: use its helpers and its (or FASTDDD_REPO_ROOT's) catalog.
  if ! $REMOTE_REQUESTED && [[ -n "$script_dir" && -f "$script_dir/lib/shared-skills.sh" ]]; then
    # shellcheck source=lib/catalog-fetch.sh
    source "$script_dir/lib/catalog-fetch.sh"
    # shellcheck source=lib/shared-skills.sh
    source "$script_dir/lib/shared-skills.sh"
    catalog="$(fastddd_resolve_local_root "$SCRIPT_PATH")" || die "No templates/ next to $script_dir."
    echo "Using catalog: $catalog"
    echo "Installing shared skills into $TARGET ..."
    # shellcheck disable=SC2086 # ADAPTERS is a space-separated list on purpose
    fastddd_install_shared_skills "$catalog" "$TARGET" $ADAPTERS
    echo "Shared skills installed in $TARGET"
    return
  fi

  if ! $REMOTE_REQUESTED && [[ -n "${FASTDDD_REPO_ROOT:-}" && -d "${FASTDDD_REPO_ROOT}/templates" ]]; then
    catalog="$(cd "$FASTDDD_REPO_ROOT" && pwd)"
  else
    FASTDDD_TMPDIR="$(mktemp -d)"
    catalog="$(download_catalog "$FASTDDD_TMPDIR")"
  fi
  delegate "$catalog"
}

main ${1+"$@"}
