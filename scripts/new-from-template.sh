#!/usr/bin/env bash
# Kept for backward compatibility: same as ./scripts/create.sh run from this checkout.
#   ./scripts/new-from-template.sh <template> <target-dir> [--with-shared-skills]
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

FASTDDD_REPO_ROOT="$REPO_ROOT" exec "${BASH:-bash}" "$REPO_ROOT/scripts/create.sh" ${1+"$@"}
