# WO-0045: project view step 2, new facts (D130, D127-D129, A9, D137) (backend)

Verdict: **PASS, commit-ready** (lead-verified 2026-11-30, base 08ed4ae). Worker: one in-process subagent (DEC-0016), briefed slice by slice. A host reboot on 2026-11-30 stopped the worker; it was resumed with its context and nothing was reverted. Nothing committed; commit and push are Ship's.

## PM rulings (binding, recorded as given)
- **a1 Q1 (stage 5):** done when there is no unchecked `- [ ]` in `docs/harness/part-b-checklist.md` and no `<...>` left in `AGENTS.md`. The hint names the first unchecked item, or else the first blank.
- **a1 Q2 (stage 2):** done when `docs/reference/` holds any file besides README.md.
- **a1 Q3 (stage 4):** done when `package.json` or `pyproject.toml` exists, or when `.mesh/config.toml` carries the exact line `# stack: none`.
  - mesh_init writes that line only when the operator explicitly chose stack none.
  - It is a comment, so it is outside the verify hash and adds no state field.
- **a1 Q4 (stage 6):** the roles are the `AGENTS.md` "Roles in this project" list, read by the shared parser; the `<role>` template line is ignored.
- **a1 Q5 (D128 hint):** the trigger is the latest dispatch attempt reason matching `projmux._TRANSIENT[0]` (readiness-timeout). The window uid comes from the same get-agents JSON; `-w` is omitted when it is absent.
- **a1 Q6 (D129):** when the context is `reset` and `since_event` is null, warn if the handoff is missing or older than the newest event of the previous session.
- **a1 Q7 (A9):** offline means the pinned uid is present in the agents answer with phase != Running. When the pinned uid is absent, today's re-pin text is unchanged. The rule code is unchanged; only the text changes.
- **fyi1 (D127 context rule, replacing the lead's first proposal):** the rows are evaluated in this order.

  | condition | context | since_event |
  |---|---|---|
  | live hash unknown | `unknown` | — |
  | no events | `same` | null |
  | live hash != latest event hash | `reset` | null |
  | live hash == latest event hash, and the trailing run covers every event | `same` | first seq of the trailing run |
  | live hash == latest event hash, older events under another hash | `reset` while `docs/handoff.md` is missing or older than the `since_event` time, otherwise `same` | first seq of the trailing run |

  `unused_events` and `pm_context_resets` are unchanged.
- **fyi1 (existing tests):** the ByteIdentical literals stay as captured and are compared on the legacy projection. The 3 wire/mcp lead-row edits are listed below.
- **a3 + a3-2 (A9 text):** the resume-first line comes first, then the re-pin steps:
  1. `re-pin <uid>`;
  2. right after it, with no prompt in between, mesh_init apply;
  3. the popup code.

  The caller's own uid appears only in `mesh_status` `next[]` and the view. The refusal is uid-free and ends with `your agent uid is in mesh_status next`. `CallerRuleTests` is not edited.

## Change by slice
| # | slice | files | RED (worker log) | GREEN |
|---|---|---|---|---|
| 3 | role list, ONE parser `init.project_roles` (Q10/R1); spawn-roles takes `mesh_status.roles` | `mesh/init.py`, `mesh/view.py`, `mesh/tools.py`, `skills/spawn-roles/SKILL.md` | failures=2 errors=9, exit 1 | 6 OK |
| 8 | D137: `leads[].uids`, `pm: {uid, running}`, no new projmux call | `mesh/view.py`, `mesh/tools.py` | failures=3 errors=6, exit 1 | 15 OK |
| 4 | D127 `pm_session`; `claude_session` only for a Running pinned PM (R3); `mesh_metrics.pm_context_resets` | `mesh/metrics.py`, `mesh/view.py`, `mesh/tools.py` | failures=1 errors=19, exit 1 | 31 OK |
| 4r | fyi1 rule, handoff mtime in the snapshot | `mesh/view.py`, `mesh/tools.py` | failures=2, exit 1 | 35 OK |
| 1 | D130 `onboarding: {stage, next_hint}`, R2 git fact, `docs/reference/README.md` template, `# stack: none`, init skill preflight and resume | `mesh/init.py`, `mesh/hints.py`, `mesh/defaults.py`, `mesh/view.py`, `mesh/tools.py`, `skills/init/SKILL.md`, `templates/docs/reference/README.md` | failures=6 errors=29, exit 1 | 49 OK |
| 2 | `next` (≤3, `{id, text, operator_only, command}`), one Part B sentence, CLI `# ` prefix | `mesh/hints.py`, `mesh/init.py`, `mesh/view.py` | failures=2 errors=5, exit 1 | 56 OK |
| 5 | D128 "On a fresh session" routine; lead registration hint; `Agent.window_uid` | `mesh/projmux.py`, `mesh/hints.py`, `mesh/view.py`, `agents/pm-orchestrator.md` | failures=2 errors=3, exit 1 | 64 OK |
| 6 | A9 resume first (a3, a3-2) | `mesh/hints.py`, `mesh/layers.py`, `mesh/identity.py`, `mesh/view.py` | failures=1 errors=1, exit 1 | 67 OK (3 more tests after a3-2) |
| 7 | D129 `handoff: {age_s, warn}` | `mesh/view.py` | errors=9 failures=1, exit 1 (the post-reboot re-run) | four modules, 127 OK |

All slices put their tests in `tests/test_mesh_view_wo0045.py` (new). The full log is `~/.local/state/supervisor-mesh-qa/WO-0045/tdd-log.md`, and the rulings are copied in `pm-rulings.md` next to it. The reboot wiped the session scratchpad, so the slice-6 RED/GREEN lines in the log were copied from the worker's session; raw outputs are saved from slice 7 on.

## `mesh_status` keys
- **Existing keys, unchanged in name and shape:** `ok`, `initialized`, `identity`, `items`, `leads`, `pending_actions`, `companions`, `launcher`, `last_event`, `overlaps`, `stalls`, and the optional `projmux` and `metrics`.
  - A lead row gains `uids: [str] | null`.
  - A stall row may gain `hint`, for the readiness refusal only.
- **New keys, at the end, in this order:**
  - `roles: [str]`
  - `pm: {uid, running}`
  - `pm_session: {context, since_event, unused_events}`
  - `onboarding: {stage, next_hint}`
  - `next: [{id, text, operator_only, command}]`
  - `handoff: {age_s, warn}`
- **Stage tokens:** `scaffold`, `reference`, `understand`, `stack`, `part_b`, `roles`, `first_commit`, `first_goal`, `done`.
- **`next` order, cut to 3:** `pm.resume` (offline pin), then the open onboarding stage, then one entry per stall in `stalls` order; a readiness refusal gives `stall.lead_registration` instead of the stall's own entry.

## Existing tests changed (each because the text it asserts changed)
- `tests/test_mesh_view.py` `ByteIdenticalStatusTests`: compares `legacy_projection(output)` with the UNCHANGED WO-0044 literals. The new keys and lead `uids` are removed before the comparison. The literals were not recomputed (D135 Q3, ruling fyi1).
- `tests/test_mesh_wire.py` (2 tests):
  - the expected lead rows gain `uids` (`["be-uid"]`, `[]`, `null`);
  - `"be-uid"` is removed from that test's must-not-appear list, because D137 shows live lead uids. `pm-coordination.md` notes the uids are already visible through `projmux get agents`.
- `tests/test_mesh_mcp.py` (1 test): the expected lead row gains `uids: ["be-uid"]`.
- `tests/test_mesh_d141.py` (CallerRuleTests): untouched (`git diff --quiet` passes).

## Evidence (lead re-run)
| check | result | exit |
|---|---|---|
| `make check` (load avg 7-11; log `.../WO-0045/lead-make-check.log`) | `Ran 847 tests in 630.395s`, `OK`, `no doc drift`, `no structure drift`, `scrub: 0 hits`, `audit: PASS` | 0 |
| `uvx ruff check .` | `All checks passed!` | 0 |
| `scripts/scrub.sh` | `scrub: 0 hits` | 0 |
| `git diff --stat -- mesh skills agents templates tests` | 15 files, +548 / −48; new `tests/test_mesh_view_wo0045.py`, `templates/docs/reference/README.md` | 0 |
| no absolute home path under mesh, skills, agents, templates or the new test | 0 hits | — |

test_mesh_d121 and test_mesh_d122 did not fail, in either the worker's run or the lead's run.

## Lead review
- **Refusals:**
  - `pm_gate` returns `OFFLINE_PM_WHY` only when the pinned uid is in the same agents answer and not Running. Otherwise the answers are unchanged, and `OTHER_PM_WHY` keeps today's text byte for byte, pinned by a test of the literal.
  - Both texts map to `not_pinned_pm`.
  - The refusal text carries placeholders (`uid:<pinned uid>`, `<your agent uid>`) and no real uid, as a3-2 requires.
- **Resolution:** `identity.resolve` now keeps the agents answer it used on `Resolved.agents`. A self-fetch still asks projmux once; no new call.
- **Session ids:** `claude_session` is called only for a Running pinned PM, and a failure gives `unknown`. `.mesh/` holds hashes only, which a test checks by running the real hook under two sessions.
- **Stack-none line:** `config_toml` writes `# stack: none` only for an explicit `none`, into a new config. An existing config is never rewritten (D131); a test of that broke during development and the merge was removed.
  - Consequence: a project whose config predates this choice reaches stage 4 only through a manifest.
- **Hints:** the catalogue is English. Every `operator_only` hint carries a `/` command (U2), and the Part B sentence is one source line (U2 test).
- `mesh/dispatch.py` was not changed: `attempts` already holds each reason token, and a test pins it.

## Deviations and open points
1. **`mesh/layers.py` (A9 text) and `mesh/defaults.py` (the stack-none line)** were added to the write set by the lead. Both are needed by rulings Q3 and Q7.
2. **The role parser accepts only role tokens matching `[a-z][a-z0-9-]*`**, which drops `<...>` and invalid names.
3. **`skills/run/SKILL.md` and the `templates/AGENTS.md` "Restore order" were not changed.** The PM restore order that reads `docs/reference/` is in `agents/pm-orchestrator.md` under "On a fresh session".
   - Say if the template restore order should name `docs/reference/` too; it is a one-line change.
4. **For QA (E1-E4):** `.claude/skills/verify-supervisor-mesh/features/mcp-init.allow` needs `ADDED docs/reference/README.md`, because init now scaffolds it. This is outside the backend write set.

## Commit path list (WO-0045)
`mesh/defaults.py`, `mesh/hints.py`, `mesh/identity.py`, `mesh/init.py`, `mesh/layers.py`, `mesh/metrics.py`, `mesh/projmux.py`, `mesh/tools.py`, `mesh/view.py`, `skills/init/SKILL.md`, `skills/spawn-roles/SKILL.md`, `agents/pm-orchestrator.md`, `templates/docs/reference/README.md`, `tests/test_mesh_view_wo0045.py`, `tests/test_mesh_view.py`, `tests/test_mesh_wire.py`, `tests/test_mesh_mcp.py`, `docs/reports/WO-0045-backend.md`.

The PM's uncommitted files are not part of this list and were not touched: `docs/decisions/0001-decision-log.md`, `docs/tracker.md`, `docs/work-orders/2026-11-28-project-view.md`, `docs/designs/pm-pin.md` and `docs/handoff.md`.
