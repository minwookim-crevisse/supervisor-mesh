# WO-0056: PM pin module, a pure move into `mesh/pin.py` (backend)

Verdict: **PASS, commit-ready** (lead-verified 2026-12-02, base 5f47807). Worker: one in-process subagent (DEC-0016). Nothing committed; commit and push are Ship's.

## Change (no behaviour change)
- **NEW `mesh/pin.py`** is the only reader of `Doc.pm_uid` and `Doc.pm_repin`, and it holds every handover rule.
  - **Pin state:** `pinned(doc)`, `pending(doc, uid)`, `facts(doc, agents)` (D137 `mesh_status.pm`) and `offline_uid(doc, agents)` (A9).
  - **Verdict:** `verdict(store, agent_uid, live_pms, *, unpinned_ok, agents) -> NotPm(rule, why) | None`. This is the old `layers.pm_gate`, now returning the rule code with the text.
  - **Hook:** `hook_decision(doc, uid, prompt)` and `record_repin(doc, event_id, uid)`.
  - **Handover:** `check_handover(store, caller_uid, *, refuse, prove, agents, confirm)`, where pin owns the D109/D114/D113 rule order and the caller supplies the effects; and `apply(store, doc, caller_uid, repin)` on the locked document.
  - **Texts:** `PM_AMBIGUOUS_WHY`, `NOT_PINNED_WHY`, `OTHER_PM_WHY`, `OFFLINE_PM_WHY`, `RULES` (the old `PM_GATE_RULES`), `RE_PIN`, `RE_PIN_UNBOUND_WHY` and `STILL_RUNNING_WHY`. All are byte-identical to the old texts.
- **`mesh/cli.py`:** the hook calls `pin.hook_decision` and `pin.record_repin`. The local `hook_decision` and `RE_PIN` are removed.
- **`mesh/tools.py`:** `_pin_check` hands its effects to `pin.check_handover`, and `_pin` calls `pin.apply`. The status snapshot uses `pin.facts`, and the uid it returns goes to `claude_session`.
- **`mesh/layers.py`:** the pin texts, `PM_GATE_RULES` and `pm_gate` are removed. `proven_caller` imports `pin` at call time, the same pattern identity already uses, and asks `pin.verdict`.
- **`mesh/view.py`:** `pm_pin` is removed. `pm` uses `pin.facts`, and the A9 hint uses `pin.offline_uid`.
- `mesh/hints.py` is unchanged.
- `git diff --stat -- mesh`: 4 files, +52 / −151, plus the new `mesh/pin.py`. `git diff --stat -- tests` is empty: no existing test was edited, not even an import.

## Tests (`tests/test_mesh_pin.py`, new, 20 tests)
- **`PinCaptureTests`** (12): literals captured at 5f47807 before any edit, through the production `identity.PaneCaller` with the fake projmux and tmux, a fixed clock and fixed uids.
  - Each case runs the hook, mesh_init dry run plus apply, `work_new` and `mesh_status`.
  - Each case records:
    - the result (code, reason, rule, message, hint);
    - the hook exit, stdout and `hook_error`;
    - `mesh_status` `identity`, `pm`, `pm_session` and `next`;
    - the popup count, `pm_uid` / `pm_repin`, the events and refusals lines, and the sha256 of `state.json`.
  - The capture was run twice at the base and `cmp` showed the two outputs identical. The full captured `state.json` text is in `~/.local/state/supervisor-mesh-qa/WO-0056/captures-base.py`.
  - The cases are the ten in the order plus two:
    - `repin_self_pinned_running`, the D114 `re_pin_refused` path;
    - `projmux_session_unavailable`, the D120 hook_error.

  | case | hook | mesh_init apply | work_new |
  |---|---|---|---|
  | no pin | pm_not_pinned | pins the caller | pm_not_pinned |
  | pinned self | event recorded | ok | ok |
  | other PM Running | not_pinned_pm | caller_not_pm / not_pinned_pm | not_pinned_pm (OTHER text) |
  | other PM offline | not_pinned_pm | caller_not_pm / not_pinned_pm | not_pinned_pm (OFFLINE text); `next` pm.resume |
  | other PM absent | not_pinned_pm | caller_not_pm / not_pinned_pm | not_pinned_pm (OTHER text) |
  | two live PMs | pm_ambiguous | caller_not_pm / pm_ambiguous | pm_ambiguous |
  | pending re-pin for this caller | pending recorded | 1 popup, pin moves | not_pinned_pm |
  | re-pin, pinned PM Running | pending recorded | re_pin_refused, 0 popups | not_pinned_pm |
  | re-pin naming another uid | re_pin_not_self | caller_not_pm / not_pinned_pm | not_pinned_pm |
  | re-pin, code refused | pending recorded | confirm_failed, 1 popup, pin kept | not_pinned_pm |
  | projmux unavailable | nothing recorded | caller_not_pm / projmux_unavailable | projmux_unavailable |
  | projmux session unavailable | hook_error projmux_unavailable | ok | ok |
- **`PinInterfaceTests`** (8): the verdict, the facts, the hook decision, and the handover order (including fail-closed when projmux is unavailable) and `apply`.

## Evidence
| check | result | exit |
|---|---|---|
| worker, base (mesh/ clean): `PinCaptureTests` | 12 tests, `OK` | 0 |
| **lead**: the new test file run in a detached worktree of 5f47807 under the durable root (removed afterwards): `PinCaptureTests` | `OK` | 0 |
| RED at base: `PinInterfaceTests` | 8 errors, `ImportError: cannot import name 'pin'` | 1 |
| GREEN: `test_mesh_pin` | 20 tests, `OK` | 0 |
| worker: review_w5, state, cli, tail_wo0030, view_wo0045, d141, security_wo0023, review_r1, schema_wo0062, d123 | 469 tests, `OK` | 0 |
| worker `make check` | 915 tests `OK`, `audit: PASS` | 0 |
| **lead** `make check` (log `.../WO-0056/lead-make-check.log`) | `Ran 915 tests in 631.096s`, `OK`, `no doc drift`, `no structure drift`, `scrub: 0 hits`, `audit: PASS` | 0 |
| **lead**: `grep -n "pm_uid\|pm_repin" mesh/*.py`, excluding pin.py, model.py and store.py | no match | 1 |
| **lead**: `uvx ruff check mesh tests` | `All checks passed!` | 0 |
| **lead**: `scripts/scrub.sh` | `scrub: 0 hits` | 0 |
| **lead**: `git diff --stat -- tests` | empty | 0 |

test_mesh_d121 and test_mesh_d122 did not fail. The schema fingerprint (WO-0062) stays green with no bump.

## Lead review (every file)
- **`check_handover`** keeps the old order exactly:
  1. read;
  2. no pin, or the pinned caller with no re-pin: None;
  3. no pending re-pin: `caller_not_pm` with rule `not_pinned_pm` and the old detail;
  4. prove the re-pin event;
  5. pinned agent Running, or projmux unavailable (fail closed): `re_pin_refused` without a rule;
  6. confirm.

  The projmux agents call is still made only when the pin is on another agent.
- **`apply`** does the same consume, pin move and first pin as the old `_pin`, and returns None where the old code returned without writing.
- **Operator binding stays in `tools.py`,** as the `prove` callback. `test_mesh_review_w5` pins the modules that call `bind_event` to `{state, pane, tools}`, and pin still owns the rule order. This is a recorded deviation, needed to keep that test unchanged.
- **Imports:** `pin` imports `layers` at the top, and `layers` imports `pin` inside `proven_caller` only, so there is no import cycle at load. D95 holds: only `runner` imports subprocess.
- **No re-exports were kept.** No test or module imported `layers.PM_GATE_RULES`, the `*_WHY` names, `layers.pm_gate`, `view.pm_pin` or `cli.hook_decision`.

## Notes for the PM
- `docs/designs/pm-pin.md` still names `layers.pm_gate`, `PM_GATE_RULES` and `cli.hook_decision`. It needs a one-line update to `pin.verdict`, `pin.RULES` and `pin.hook_decision`; the design doc is the PM's.
- WO-0057 can build the DEC-0019 handover on `pin.check_handover` and `pin.apply`.

## Commit path list (WO-0056)
`mesh/pin.py`, `mesh/cli.py`, `mesh/tools.py`, `mesh/layers.py`, `mesh/view.py`, `tests/test_mesh_pin.py`, `docs/reports/WO-0056-backend.md`.

Not part of this list, and not touched by backend: the PM's `docs/tracker.md`, `docs/handoff.md` and `docs/work-orders/2026-12-02-pm-pin-module.md`.
