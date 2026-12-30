#!/usr/bin/env bash
# Repo audit gate (release blocker). Exit 0 = every gate holds; anything else blocks ship.
# why: completion is stamped by this script, not self-declared.
#   scripts/audit.sh          the full gate (`make check`): every unit test, both tiers
#   scripts/audit.sh --fast   the fast gate (`make check-fast`): the fast test tier and the schema fingerprint test
#                             instead of every test; every other gate is the same (WO-0053)
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  "") mode=full ;;
  --fast) mode=fast ;;
  *) echo "usage: scripts/audit.sh [--fast]" >&2; exit 2 ;;
esac
now() { date +%s.%N; }
since() { awk -v a="$1" -v b="$(now)" 'BEGIN { printf "%.1f", b - a }'; }
started=$(now)
times=()
phase() {  # phase <name> <command...>: one gate, timed (set -e stops at the first failing gate)
  local name=$1 t0 t
  shift
  printf '\n== %s\n' "$name"
  t0=$(now)
  "$@"
  t=$(since "$t0")
  printf -- '-- %s: %s s\n' "$name" "$t"
  times+=("$(printf '%-28s %8s s' "$name" "$t")")
}
validate() {
  claude plugin validate . --strict
  claude plugin validate .claude-plugin/plugin.json --strict
  claude plugin validate skills --strict
  claude plugin validate agents --strict
}

if command -v claude >/dev/null 2>&1; then
  phase "plugin validate --strict" validate
else
  echo "audit: claude CLI not found — validate skipped (CI runs it where available)" >&2
fi

if [ "$mode" = full ]; then
  phase "unit tests (all)" python3 -m unittest discover -s tests
else
  phase "unit tests (fast tier)" python3 scripts/test_tier.py fast
  phase "schema fingerprint" python3 -m unittest discover -s tests -p test_mesh_schema_wo0062.py
fi

phase "GC: doc drift" python3 scripts/gc/check_docs_drift.py --exclude templates --exclude docs/core
phase "GC: structure drift" python3 scripts/gc/check_structure.py --exclude templates --exclude docs/core

if command -v ruff >/dev/null 2>&1; then
  phase "lint (ruff)" ruff check .
elif command -v uvx >/dev/null 2>&1; then
  phase "lint (ruff via uvx)" uvx ruff check .
fi

phase "scrub" scripts/scrub.sh

printf '\n== phase wall times (%s)\n' "$mode"
printf '%s\n' "${times[@]}"
printf '%-28s %8s s\n' "total" "$(since "$started")"
printf '\naudit: PASS\n'
