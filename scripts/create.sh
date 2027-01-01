#!/usr/bin/env bash
# Create a new project from a FastDDD template.
#   ./scripts/create.sh <template> <target-dir> [options]                      (from a checkout)
#   curl -fsSL .../scripts/create.sh | bash -s -- <template> <target-dir> [options]
# Without a checkout (or with --ref/--repo) the catalog of <repo>@<ref> is downloaded and that
# catalog's own scripts/create.sh creates the project, so templates and scripts always match.
# Nothing runs until `main "$@"` on the last line: a truncated download does nothing.
set -euo pipefail

DEFAULT_REPO="${FASTDDD_DEFAULT_REPO:-isak-kang/FastDDD}"
DEFAULT_REF="${FASTDDD_DEFAULT_REF:-dev}"
SCRIPT_PATH="${BASH_SOURCE[0]:-}"
FASTDDD_TMPDIR=""

TEMPLATE=""
TARGET=""
WITH_SHARED_SKILLS=false
REF="$DEFAULT_REF"
REPO="$DEFAULT_REPO"
REMOTE_REQUESTED=false

usage() {
  cat <<EOF
Usage:
  ./scripts/create.sh <template> <target-dir> [options]
  curl -fsSL https://raw.githubusercontent.com/${DEFAULT_REPO}/${DEFAULT_REF}/scripts/create.sh \\
    | bash -s -- <template> <target-dir> [options]

Options:
  --with-shared-skills   Also install the stack-agnostic documentation skills (skills/*).
                         v2 projects: copied to agent/skills/ and synced with tools.agent_sync.
                         v1 projects: copied into .claude/, .cursor/ and .agents/.
  --ref <ref>            Catalog branch, tag or commit (default: ${DEFAULT_REF}). The scripts of that
                         ref create the project, e.g. --ref v1.0.0 for v1 (tag to be created).
  --repo <owner/name>    Catalog repository, e.g. a fork (default: ${DEFAULT_REPO})
  -h, --help             Show this help (downloads nothing)

Options also accept the --name=value form. Put -- before a target that starts with '-'.
From a checkout the local catalog is used, unless --ref or --repo is given.
FASTDDD_REPO_ROOT=<checkout> makes a piped script use that local catalog instead of GitHub.

Examples:
  ./scripts/create.sh ddd ../my-backend --with-shared-skills
  curl -fsSL https://raw.githubusercontent.com/${DEFAULT_REPO}/${DEFAULT_REF}/scripts/create.sh \\
    | bash -s -- ddd ./my-backend --with-shared-skills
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

add_positional() {
  if [[ -z "$TEMPLATE" ]]; then
    TEMPLATE="$1"
  elif [[ -z "$TARGET" ]]; then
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
      --with-shared-skills)
        WITH_SHARED_SKILLS=true
        ;;
      --ref=*)
        REF="${1#*=}"
        [[ -n "$REF" ]] || die "--ref requires a value."
        REMOTE_REQUESTED=true
        ;;
      --repo=*)
        REPO="${1#*=}"
        [[ -n "$REPO" ]] || die "--repo requires a value."
        REMOTE_REQUESTED=true
        ;;
      --ref)
        [[ -n "${2:-}" ]] || die "--ref requires a value."
        REF="$2"
        REMOTE_REQUESTED=true
        shift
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

print_next_steps() {
  local dir
  dir="$(printf '%q' "$TARGET")"

  if [[ -d "$TARGET/tools/gate" ]]; then
    cat <<EOF

Next steps:
  cd $dir
  git init                                          # the Stop hook uses git to see what changed
  cp .env.example .env                              # optional; defaults work without it
  uv sync --extra dev
  uv run python -m tools.gate                       # 0 = pass, 2 = fail, 1 = cannot run
  uv run python -m tools.scaffold context <name>    # e.g. order
  uv run uvicorn main:app --reload
EOF
  else
    cat <<EOF

Next steps:
  cd $dir
  git init
  cp .env.example .env
  uv sync --extra dev
  uv run pytest
  uv run uvicorn main:app --reload
EOF
  fi
}

# Create the project from a catalog on disk, using the helpers next to this script.
create_project() {
  local catalog="$1"
  local template_dir="$catalog/templates/$TEMPLATE"
  local status=0

  if [[ ! -d "$template_dir" ]]; then
    echo "Template not found: templates/$TEMPLATE" >&2
    echo "Available templates:" >&2
    fastddd_list_templates "$catalog" | sed 's/^/  /' >&2
    exit 1
  fi

  echo "Using catalog: $catalog"
  fastddd_copy_template "$template_dir" "$TARGET"
  echo "Created project from template '$TEMPLATE' at $TARGET"

  if $WITH_SHARED_SKILLS; then
    fastddd_install_shared_skills "$catalog" "$TARGET" || status=$?
  fi

  print_next_steps

  if [[ "$status" -ne 0 ]]; then
    echo "" >&2
    echo "The project was created, but installing shared skills failed (exit $status); see above." >&2
    exit "$status"
  fi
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

# Hand over to <catalog>/scripts/create.sh, which then runs in local mode.
delegate() {
  local catalog="$1"
  local args=("$TEMPLATE" "$TARGET")

  [[ -f "$catalog/scripts/create.sh" ]] || die "No scripts/create.sh in catalog ${REPO}@${REF}."
  if $WITH_SHARED_SKILLS; then
    args+=(--with-shared-skills)
  fi
  # v1 scripts call each other directly but are stored without the executable bit.
  chmod +x "$catalog"/scripts/*.sh 2>/dev/null || true
  FASTDDD_REPO_ROOT="$catalog" "${BASH:-bash}" "$catalog/scripts/create.sh" "${args[@]}"
}

main() {
  local script_dir="" catalog=""

  parse_args ${1+"$@"}

  if [[ -z "$TEMPLATE" || -z "$TARGET" ]]; then
    usage >&2
    exit 1
  fi
  [[ "$TEMPLATE" =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]] || die "Invalid template name: $TEMPLATE"
  [[ ! -e "$TARGET" ]] || die "Target already exists: $TARGET"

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
    create_project "$catalog"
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
