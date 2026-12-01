# WO-0063: durable worktrees, warn when one is in /tmp (adopt1 PF-020) (backend)

Verdict: **PASS, commit-ready** (lead-verified 2026-11-30, base aa886dd). Worker: one in-process subagent (DEC-0016). Nothing committed; commit and push are Ship's.

## PM rulings
- **a1 Q1:** an item's worktree goes at `<root>/<item id>/wt`, its patches at `<root>/<item id>/patches/`. The header names both. D5 checks `<root>/<item id>/wt` in the same porcelain list.
- **a1 (a):** the root is created on `mesh_init` apply only, with mode 0700. The dry run lists it as one plan row marked as outside the repo, kept out of the repo-file counts.
- **a1 (b):** a worktree under /tmp is flagged even when XDG_CACHE_HOME points there. A computed root under /tmp or a scratchpad is reported in `worktrees` and `next`, even before any worktree exists.
- **a2 Q1:** one line in each of two WO-0045 tests patches `git.TMP_DIRS` to `()` for their status call (listed below).
- **a2 Q2:** the main worktree is never in `outside`, so it gets no move hint. `worktrees.main_outside` plus one `next` hint report a clone under a temporary directory.
- **a2 (a)-(e):** accepted.
  - (a) the D4 line is also in `templates/agents/role-lead.md`;
  - (b) the wire and mcp composed-text edits count as header-text edits;
  - (c) mesh's own `mesh-wt-*` verify worktrees are not flagged;
  - (d) the release-notes line below;
  - (e) the ruff scope.

## Release notes line
Dispatches still pending from before 0.3.0 are not re-sent after the upgrade. The composed order now names the durable root, so a replay is marked superseded ("order changed") and nothing is delivered; call `work_dispatch` again for those items. The same happens when the server's HOME or XDG_CACHE_HOME changes between a send and its replay.

## Change
- **D1** (`mesh/git.py`, `mesh/init.py`, `mesh/tools.py`):
  - `git.durable_root(root, env)` returns `${XDG_CACHE_HOME:-~/.cache}/supervisor-mesh/worktrees/<realpath basename>-<sha256(realpath)[:8]>`. An empty or relative XDG_CACHE_HOME is ignored. Without a usable base it returns None.
  - `durable_root_display` gives the unexpanded form for the plan row, so the row holds no absolute path and `plan_id` stays stable.
  - `mesh_init` adds one row with `outside: true`: CREATE, or SKIP "exists". `summary()` leaves it out of the counts.
  - The directory is created on apply only, with chmod 0700. Direct `init.mesh_init` and CLI callers get no row, so the tests write nothing to the real cache; the lead checked that `~/.cache/supervisor-mesh/worktrees/` is empty after the runs.
  - No config key, no state field and no schema bump; the WO-0062 fingerprint stays green.
- **D2** (`mesh/dispatch.py`, `skills/dispatch/SKILL.md`, `mesh/tools.py`):
  - One HEADER line, mirrored in the skill, with no backtick and no `$`: the worktree goes at `<durable root>/<item id>/wt` and patches at `<durable root>/<item id>/patches/`, never /tmp or a session scratchpad, and `git diff` is saved as a patch at each GREEN slice.
  - `compose(..., worktree_root)` adds the absolute body line `Durable root: <abs> (worktree <abs>/<id>/wt, patches <abs>/<id>/patches/)`, so HEADER stays equal to the skill text. `work_dispatch` and the replay pass it.
  - HEADER went from **1000 to 1263 bytes**. The longest realistic order is 2461 bytes (the test asserts ≤ 2560), and an extreme order is 3136 bytes, under MAX_MESSAGE 4096.
- **D3** (`mesh/tools.py`, `mesh/view.py`, `mesh/hints.py`):
  - `mesh_status.worktrees = {root, outside, root_outside, main_outside}` is the last key. It comes from ONE `git worktree list --porcelain` through runner, with no projmux call. A git failure or a non-repo gives `null`, never a refusal.
  - `outside` holds linked worktrees under /tmp, `$TMPDIR` or a `/scratchpad/` path, compared as resolved paths. The main worktree and `mesh-wt-*` are excluded.
  - Hints: `worktrees.main_outside` (the ruled text), `worktrees.root_outside` and `worktrees.outside` (`git worktree move`). All are operator_only false, with unique ids.
- **D4:**
  - One rule line in the invariant block of `agents/role-lead-{backend,designer,fe,qa,security,ship}.md` and `templates/agents/role-lead.md`. All 7 must be identical (`test_components`).
  - `templates/AGENTS.md`: a Cleanup line, plus `docs/reference/` in the restore order (the WO-0045 open item).
  - `skills/dispatch/SKILL.md`: a constraints sentence.
  - No absolute paths in these files, and a test checks it.
- **D5:** for each `closed` item whose `<root>/<id>/wt` is a registered worktree, `next` gets `worktrees.cleanup`: `git worktree remove <path>`, then `git worktree prune`. Nothing is removed automatically.
- **`next` order:**
  1. PM resume;
  2. the onboarding stage;
  3. stalls;
  4. `worktrees.main_outside`;
  5. `worktrees.root_outside`;
  6. `worktrees.outside`;
  7. `worktrees.cleanup`, one per item.

  The list is cut at 3.

## Existing tests changed
1. `tests/test_mesh_view.py` `WO0045_KEYS`: gains `worktrees` (key list).
2. `tests/test_mesh_view_wo0045.py` `NEW_KEYS`: gains `worktrees` (key list).
3. `tests/test_mesh_view_wo0045.py` `NextTests.test_stalls_follow_the_stage_and_a_finished_setup_shows_only_stalls` and `LeadRegistrationHintTests.test_the_hint_is_the_do_now_entry_of_that_stall`: one `mock.patch.object(mesh_git, "TMP_DIRS", ())` line each (ruling a2 Q1), plus the `mock` and `mesh_git` imports. Their temp repo sits under /tmp, and they pin `next` exactly.
4. `tests/test_mesh_wire.py` WorkDispatchTests and `tests/test_mesh_mcp.py` RecoveryOnStartTests: the expected composed text passes `git.durable_root(...)` (header-text assertions, ruling a2 (b)).

## Evidence
| check | result | exit |
|---|---|---|
| HEADER size before / after | 1000 / 1263 bytes | — |
| D1 RED / GREEN (worker log `~/.local/state/supervisor-mesh-qa/WO-0063/tdd-log.md`) | errors=8 / 8 OK | 1 / 0 |
| D2 RED / GREEN | failures=2 errors=2 / 4 OK | 1 / 0 |
| D3 RED / GREEN (with D5) | errors=12 / 14 OK | 1 / 0 |
| D4 RED / GREEN | failures=3 / 13 OK (with test_components) | 1 / 0 |
| D5 RED | errors=2 | 1 |
| a2 Q2 RED / GREEN | failures=4 errors=2 / the new file, 32 OK | 1 / 0 |
| worker `make check` run 1 (before a2) | `Ran 893`, `FAILED (failures=1, errors=1)`: the two WO-0045 tests | 2 |
| worker `make check` (after a2) | `Ran 895`, `OK`, `audit: PASS` | 0 |
| lead: `test_mesh_worktrees_wo0063`, `test_mesh_view_wo0045`, `test_mesh_view`, `test_mesh_wire`, `test_mesh_mcp`, `test_components` | `OK` | 0 |
| lead `make check` (log `.../WO-0063/lead-make-check.log`) | `Ran 895 tests in 579.978s`, `OK`, `no doc drift`, `no structure drift`, `scrub: 0 hits`, `audit: PASS` | 0 |
| lead: `uvx ruff check mesh tests agents skills templates` | `All checks passed!` | 0 |
| lead: `scripts/scrub.sh` | `scrub: 0 hits` | 0 |
| lead: `git diff --stat -- mesh tests agents skills templates` | 19 files, +255 / −25; new `tests/test_mesh_worktrees_wo0063.py` | 0 |

`uvx ruff check .` on the whole tree exits 1 only on another session's uncommitted files under `.claude/skills/verify-supervisor-mesh/`, which are outside this order (ruling a2 (e)).

## Lead review (every file)
- **Root function:** `durable_root` is the only place that computes the root. Callers pass env, so `compose` stays pure, and the porcelain read goes through runner (D95).
- **Paths:** `scratch_path` compares resolved paths and prefixes with a separator, so `/tmpfoo` is not under `/tmp`.
- **Plan row:** the dry-run row uses the display form, so the plan_id holds no home path.
- **QA allowlist:** `mcp-init.allow` needs no change for the new row, because it is outside the counts. The worker noted it is already stale for WO-0045 (`docs/reference/README.md`, `scripts/verify.sh`, `summary.create`), and that belongs to QA.

## Commit path list (WO-0063)
`mesh/git.py`, `mesh/init.py`, `mesh/tools.py`, `mesh/view.py`, `mesh/hints.py`, `mesh/dispatch.py`, `agents/role-lead-backend.md`, `agents/role-lead-designer.md`, `agents/role-lead-fe.md`, `agents/role-lead-qa.md`, `agents/role-lead-security.md`, `agents/role-lead-ship.md`, `templates/agents/role-lead.md`, `templates/AGENTS.md`, `skills/dispatch/SKILL.md`, `tests/test_mesh_worktrees_wo0063.py`, `tests/test_mesh_view.py`, `tests/test_mesh_view_wo0045.py`, `tests/test_mesh_wire.py`, `tests/test_mesh_mcp.py`, `docs/reports/WO-0063-backend.md`.

Not part of this list, and not touched by backend: the PM's `docs/tracker.md`, `docs/handoff.md` and `docs/work-orders/*`, and another session's `.claude/skills/verify-supervisor-mesh/*`.
