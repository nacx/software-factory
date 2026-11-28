#!/usr/bin/env bash
# Resolves the software factory's storage locations.
#
# The project brain lives in the MAIN checkout's .factory/ (git-ignored via
# .git/info/exclude), so it is shared by every worktree created with `git wta`.
# Works whether invoked from the main checkout or from any linked worktree.
#
# Usage:
#   factory-paths.sh            # prints KEY=VALUE lines
#   factory-paths.sh brain      # prints just the project brain path
#   factory-paths.sh global     # prints just the global brain path
set -euo pipefail

global="${SOFTWARE_FACTORY_HOME:-$HOME/.software-factory}"

if ! common=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null); then
  echo "error: not inside a git repository" >&2
  exit 1
fi
main_root=$(dirname "$common")
worktree_root=$(git rev-parse --show-toplevel)
brain="$main_root/.factory"
exclude="$common/info/exclude"

case "${1:-all}" in
  brain)  echo "$brain" ;;
  global) echo "$global" ;;
  all)
    echo "BRAIN=$brain"
    echo "GLOBAL=$global"
    echo "MAIN_ROOT=$main_root"
    echo "WORKTREE_ROOT=$worktree_root"
    echo "EXCLUDE_FILE=$exclude"
    echo "REPO=$(basename "$main_root")"
    ;;
  *) echo "usage: $0 [brain|global|all]" >&2; exit 2 ;;
esac
