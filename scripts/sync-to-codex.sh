#!/usr/bin/env bash
# Kept for backward compatibility: install shared skills for Codex (.agents/skills).
# Same as: ./scripts/bootstrap.sh [target-dir] --only codex
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

FASTDDD_REPO_ROOT="$REPO_ROOT" exec "${BASH:-bash}" "$REPO_ROOT/scripts/bootstrap.sh" "${1:-.}" --only codex
