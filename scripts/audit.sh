#!/usr/bin/env bash
# Repo audit gate (release blocker). Exit 0 = every gate holds; anything else blocks ship.
# why: completion is stamped by this script, not self-declared.
#   scripts/audit.sh          the full gate (`make check`): every unit test, the fast tier in shards, then the slow
#                             tier serially, and fast + slow must equal every discovered test
#   scripts/audit.sh --fast   the fast gate (`make check-fast`): the fast tier in shards and the schema fingerprint
#                             test instead of every test; every other gate is the same (WO-0053)
# Each phase prints its wall time and CPU-seconds (this shell's children, from `times`).
# No silent skip (WO-0096): a phase whose tool is missing prints `SKIPPED: <phase> (<reason>)` and the last line
# names it, `audit: PASS (skipped: ...)`. Skippable: plugin validate (no claude CLI), lint (neither ruff nor uvx).
#   AUDIT_REQUIRE=validate,lint   a would-be skip of a listed phase fails the audit instead (CI demands its tools)
#   AUDIT_DRY=1                   tool detection and the summary only; no gate runs (tests/test_audit_skip.py)
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  "") mode=full ;;
  --fast) mode=fast ;;
  *) echo "usage: scripts/audit.sh [--fast]" >&2; exit 2 ;;
esac
now() { date +%s.%N; }
since() { awk -v a="$1" -v b="$(now)" 'BEGIN { printf "%.1f", b - a }'; }
timesf=$(mktemp)
trap 'rm -f "$timesf"' EXIT
cpu_mark() { times >"$timesf"; }  # in THIS shell: `times` in a pipe or $(...) would see a fresh subshell's zero
cpu_read() {  # CPU-seconds (user + sys) of this shell's finished children at the last cpu_mark
  awk 'END { s = 0; for (i = 1; i <= 2; i++) { split($i, p, "m"); s += p[1] * 60 + p[2] } printf "%.1f", s }' "$timesf"
}
started=$(now)
rows=()
skipped=()
require=",${AUDIT_REQUIRE:-},"
for want in ${require//,/ }; do
  case "$want" in
    validate|lint) ;;
    *) echo "audit: AUDIT_REQUIRE: unknown phase '$want' (known: validate, lint)" >&2; exit 2 ;;
  esac
done
dry=${AUDIT_DRY:-}
phase() {  # phase <name> <command...>: one gate, timed (set -e stops at the first failing gate)
  local name=$1 t0 c0 t c
  shift
  printf '\n== %s\n' "$name"
  if [ -n "$dry" ]; then
    echo "(dry: not run)"
    return 0
  fi
  t0=$(now)
  cpu_mark
  c0=$(cpu_read)
  "$@"
  t=$(since "$t0")
  cpu_mark
  c=$(awk -v a="$c0" -v b="$(cpu_read)" 'BEGIN { printf "%.1f", b - a }')
  printf -- '-- %s: %s s wall, %s CPU-s\n' "$name" "$t" "$c"
  rows+=("$(printf '%-30s %8s s %10s CPU-s' "$name" "$t" "$c")")
}
skip() {  # skip <key> <phase label> <reason>: a visible skip, or a failure when AUDIT_REQUIRE lists <key>
  local key=$1 label=$2 reason=$3
  printf '\n== %s\n' "$label"
  if [[ $require == *",$key,"* ]]; then
    echo "audit: FAIL: $label required by AUDIT_REQUIRE but cannot run ($reason)" >&2
    exit 1
  fi
  echo "SKIPPED: $label ($reason)"
  skipped+=("$label")
  rows+=("$(printf '%-30s %s' "$label" SKIPPED)")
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
  skip validate "plugin validate" "claude CLI not on PATH"
fi

tiers() {  # fast + slow must be every discovered test
  local fast slow all
  fast=$(python3 scripts/test_tier.py fast --count)
  slow=$(python3 scripts/test_tier.py slow --count)
  all=$(python3 scripts/test_tier.py all --count)
  echo "tests: fast $fast + slow $slow = $((fast + slow)), discovered $all"
  [ $((fast + slow)) -eq "$all" ]
}
slow_files() {
  echo "slow tier: $(python3 scripts/test_tier.py slow --count) tests, NOT run by this gate (make check runs them):"
  python3 scripts/test_tier.py slow --files | sed 's/^/  /'
}

phase "test tiers" tiers
phase "unit tests (fast tier, shards)" python3 scripts/test_tier.py fast --shards
if [ "$mode" = full ]; then
  phase "unit tests (slow tier, serial)" python3 scripts/test_tier.py slow
else
  phase "schema fingerprint" python3 -m unittest discover -s tests -p test_mesh_schema_wo0062.py
  [ -n "$dry" ] || slow_files
fi

phase "GC: doc drift" python3 scripts/gc/check_docs_drift.py --exclude templates --exclude docs/core
phase "GC: structure drift" python3 scripts/gc/check_structure.py --exclude templates --exclude docs/core

if command -v ruff >/dev/null 2>&1; then
  phase "lint (ruff)" ruff check .
elif command -v uvx >/dev/null 2>&1; then
  phase "lint (ruff via uvx)" uvx ruff check .
else
  skip lint "lint" "neither ruff nor uvx on PATH"
fi

phase "scrub" scripts/scrub.sh

printf '\n== phases (%s)\n' "$mode"
printf '%s\n' "${rows[@]}"
cpu_mark
printf '%-30s %8s s %10s CPU-s\n' "total" "$(since "$started")" "$(cpu_read)"
if [ ${#skipped[@]} -eq 0 ]; then
  printf '\naudit: PASS\n'
else
  joined=$(printf ', %s' "${skipped[@]}")
  printf '\naudit: PASS (skipped: %s)\n' "${joined:2}"
fi
