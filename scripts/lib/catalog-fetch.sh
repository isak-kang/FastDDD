#!/usr/bin/env bash
# shellcheck shell=bash
#
# Catalog helpers: locate a local checkout, download a catalog archive, copy a template.
# Sourced by scripts that already run with `set -euo pipefail`; defines functions only.
# Keep it bash 3.2 compatible (macOS): no mapfile, no associative arrays.
#
# create.sh / bootstrap.sh piped through curl download this file from the requested
# <repo>@<ref> and call `fastddd_fetch_catalog <dest> <repo> <ref>`; keep that signature stable
# (v1.0.0 has the same function with the same signature).

FASTDDD_DEFAULT_REPO="${FASTDDD_DEFAULT_REPO:-isak-kang/FastDDD}"
# `dev` is the only branch on the remote (PRD P7, D-14). Override with --ref (branch, tag or commit).
FASTDDD_DEFAULT_REF="${FASTDDD_DEFAULT_REF:-dev}"

# Print the catalog root (directory containing templates/) for a script inside a checkout.
# FASTDDD_REPO_ROOT wins when it points at a catalog. Returns 1 when run via `curl | bash`.
fastddd_resolve_local_root() {
  local script_path="${1:-}"
  local root

  if [[ -n "${FASTDDD_REPO_ROOT:-}" && -d "${FASTDDD_REPO_ROOT}/templates" ]]; then
    (cd "$FASTDDD_REPO_ROOT" && pwd)
    return
  fi

  if [[ -n "$script_path" && "$script_path" != "-" && -f "$script_path" ]]; then
    root="$(cd "$(dirname "$script_path")/.." && pwd)"
    if [[ -d "$root/templates" ]]; then
      printf '%s\n' "$root"
      return 0
    fi
  fi

  return 1
}

# GitHub archive URL. archive/<ref>.tar.gz accepts a branch, a tag, a commit SHA or refs/...
fastddd_archive_url() {
  printf 'https://github.com/%s/archive/%s.tar.gz\n' "$1" "$2"
}

# Download <repo>@<ref> into <dest> and print the extracted catalog root.
fastddd_fetch_catalog() {
  local dest="$1"
  local repo="${2:-$FASTDDD_DEFAULT_REPO}"
  local ref="${3:-$FASTDDD_DEFAULT_REF}"
  local url dir extracted=""

  if ! command -v curl >/dev/null 2>&1; then
    echo "curl is required to fetch templates from GitHub." >&2
    return 1
  fi
  if ! command -v tar >/dev/null 2>&1; then
    echo "tar is required to extract the FastDDD catalog archive." >&2
    return 1
  fi

  url="$(fastddd_archive_url "$repo" "$ref")"
  mkdir -p "$dest" || return 1

  if ! curl -fsSL "$url" -o "$dest/archive.tar.gz"; then
    echo "Failed to download FastDDD catalog: $url" >&2
    echo "Check --repo/--ref (default ref: $FASTDDD_DEFAULT_REF)." >&2
    return 1
  fi

  tar -xzf "$dest/archive.tar.gz" -C "$dest" || return 1
  rm -f "$dest/archive.tar.gz"

  for dir in "$dest"/*/; do
    if [[ -d "$dir" ]]; then
      extracted="${dir%/}"
      break
    fi
  done

  if [[ -z "$extracted" || ! -d "$extracted/templates" ]]; then
    echo "Downloaded archive does not contain templates/: $url" >&2
    return 1
  fi

  printf '%s\n' "$extracted"
}

# Copy a template directory without local artefacts (virtualenvs, caches, coverage, .env files).
# A checkout may contain these; a GitHub archive never does.
fastddd_copy_template() {
  local src="$1"
  local dest="$2"

  mkdir -p "$dest" || return 1
  (
    cd "$src" || exit 1
    tar -cf - \
      --exclude='.venv' \
      --exclude='venv' \
      --exclude='__pycache__' \
      --exclude='*.py[cod]' \
      --exclude='.pytest_cache' \
      --exclude='.ruff_cache' \
      --exclude='.mypy_cache' \
      --exclude='.import_linter_cache' \
      --exclude='.coverage' \
      --exclude='.coverage.*' \
      --exclude='htmlcov' \
      --exclude='.fastddd' \
      --exclude='.env' \
      --exclude='*.egg-info' \
      --exclude='*.log' \
      --exclude='.DS_Store' \
      .
  ) | (cd "$dest" && tar -xf -) || return 1

  # .env.* files are local secrets too; only .env.example belongs to a template.
  find "$dest" -type f -name '.env.*' ! -name '.env.example' -exec rm -f {} + || return 1
}

# Print the template names available in a catalog (one per line).
fastddd_list_templates() {
  local catalog_root="$1"
  local dir

  for dir in "$catalog_root"/templates/*/; do
    [[ -d "$dir" ]] || continue
    basename "$dir"
  done
}
