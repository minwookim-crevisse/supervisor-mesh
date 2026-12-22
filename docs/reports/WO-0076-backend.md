# WO-0076 - liveness watch rework from QA's live run (backend lead report)

> Order: `docs/work-orders/2026-12-22-liveness-rework.md` (WO-0076, findings F1-F4), plus the PM's additions A (draft box), B (stale menu fixture) and C (dispatch source, report only). Base: 0031bc1.
> Operating model: lead + one in-process subagent worker (DEC-0016). I reviewed every file and re-ran the gates.
> Evidence (outside the repo): `~/.local/state/supervisor-mesh-qa/WO-0076/`
> - `tdd-log.md`; RED/GREEN raw output in `red*.txt` and `green*.txt`
> - `pm-rulings.md` and `lead-probes.md`
> - `capture-37.txt` and `capture-38.txt`
> - `live-*.txt`
> - the worker's and lead's make check logs

## Result
- **Done.** The live `--once` pass from a systemd-like environment delivered the PM message (`pm_sent: true`) and set the marker for all three alerts.
- No commits, no push. Nothing was typed into, resumed, relaunched or answered in any pane.

## Fixes
- **F1: detection took about 2N.**
  - `assess` now records the screen hash whenever it differs from the lead's last recorded hash, also while the transcript is fresh.
  - The first quiet pass therefore finds the settled screen already recorded, and quiet time runs from the last real change.
  - The cap stays at one `liveness_seen` line per lead per pass, written only when the hash changes.
  - Test `F1JustFinishedTurn` covers QA's case: a lead that just finished a turn, N=5, a pass every 2 min. The alert must fire within N + one pass.
    - RED: the alert came 660 s after the last real change; the limit is 420 s.
- **F2: alerts failed without `TMUX`.**
  - Every projmux and tmux call in `--once` runs without `TMUX`, `TMUX_PANE` and `PMX_INTERNAL_*` (`pass_env`). tmux calls already use `-L projmux`.
  - `projmux attention` has no socket flag, so only the two attention calls get `TMUX=<projmux socket>,0,0`, the form probed to work.
  - **Marker owned by the watch:**
    - Each alert sets `tmux -L projmux set-option -p -t %N @mesh_stall <cause>`.
    - When the lead is LIVE again, only that option is unset.
  - **Attention (Q12):**
    - The pane is toggled only when its projmux state is `''`, then read back; it must become `reply`, otherwise `attention_failed` is recorded and that episode is not toggled again.
    - `reply` is recorded as `attention_skipped: "reply"` (already visible); the marker is still set.
    - `busy` and any other state are never toggled.
- **F3: the PM message was never delivered.**
  - The message is sent with `--source uid:<pinned PM>` to the pinned PM itself (Q10). My probes in a clean env: with an explicit source it is delivered, rc 0; without one projmux answers "source authority unavailable", rc 1.
  - The text starts "From the mesh liveness watch (an automatic check, not the operator)".
  - A failed send records `pm_error`, one fixed class from `projmux.SEND_ERRORS` (`source_unavailable`, `refused`, `expired`, `stale`, `failed`, `unavailable`), never projmux text.
  - A test shows a coordination-envelope message from the PM uid is never taken as an operator prompt.
  - `projmux.send_argv` builds `agent message send uid:<pm> --source uid:<pm> --message-ref mesh-liveness-<16 hex> -- <text>`.
- **F4 and B: dialogs not recognised.**
  - New case-insensitive pattern for the 2.1.354 `/resume` picker footer (`enter to resume`, `esc to close`, `Resume session (`, `type to search`), labelled `dialog`.
  - The `enter to select/confirm` footer is now case-insensitive.
  - `dialog-menu.txt` is refreshed from QA's lowercase 2.1.354 scope menu.
- **A: unsent draft box.**
  - A box whose top rule reads `─── ↑ N more ───`, with no `❯` line on screen, is labelled `idle_prompt` with `draft: true` on the row and the alert line. The PM message adds "An unsent draft is in its input box."
  - The matched line is the rule, never the draft text.
  - This check lives only in the liveness classifier: `tmux.RULE_RE`, `_box_span` and `classify()` (pane_command) are unchanged, and a test pins that.
- **Fixtures** come from real 2.1.354 captures of QA's kept panes, taken read-only by the lead and redacted. Rule, marker and footer lines are kept byte-exact.
  - New: `dialog-resume-picker.txt` and `idle-draft-box.txt`.
  - The old `dialog-resume.txt`, the large-session prompt, is kept: it is a real but different dialog.

## Existing tests changed (they pinned the broken behaviour)
- `W1Signal.test_moving_files_write_no_seen_line_even_when_the_screen_changed` is renamed `test_moving_files_still_record_a_changed_screen` (F1).
- `W1Signal.test_an_absent_lead` and `test_the_row_shape`: rows gain `draft`.
- `LabelPerFixture`: the menu needle is now lowercase, and the two new fixtures are added.
- `W4Alert.test_one_stall_alerts_once...`: it asserts `--source uid:<pm>` and the "mesh liveness watch" wording (F3). The marker and attention expectations follow Q12.
- `W4Alert.test_an_already_flagged_pane_is_not_toggled...`: the example state is `busy`; `reply` is covered by the new Q12 test.
- The process allowlist test adds exactly `tmux -L projmux set-option -p`, naming only `@mesh_stall`. `send-keys` and `attention clear` stay forbidden.

## PM rulings
- **Q10:** the PM message source is the pinned PM itself, never `--operator`. A test shows the hook never records it as an operator event, and its text names the watch.
- **Q11, re-ruled as Q12:**
  - `@mesh_stall` is the watch's own marker; the watch clears only that.
  - Attention is toggled only from `''`, with a read-back.
  - `reply` is recorded as `attention_skipped "reply"`; `busy` is never toggled.
- **Live check (Q12 (i)):** the rows are the evidence, plus one exact send-argv run under `env -i` with the systemd PATH. End-to-end `pm_sent` and the marker are left to QA's rerun.
- **projmux source version:** the attention semantics come from projmux **v0.16.0** `internal/app/attention.go`, the source available on this host. The **0.19.0** source was **not read**. That source says:
  - the only states are `''`, `busy` and `reply`;
  - `attention toggle` clears the state when the pane title starts with the sparkle marker, and otherwise sets `reply`.

## Live check (QA's kept scratch project; I typed into no pane)
- Environment: `env -i HOME PATH=<systemd user PATH>:<projmux dir> CLAUDE_PROJECT_DIR=<scratch>`, using this checkout's `mesh/cli.py`.
- **`mesh liveness --json`, rc 0:**

  | role | state | cause | draft | matched line |
  |---|---|---|---|---|
  | backend | stalled | `dialog` | | `Resume session (1 of 3)` |
  | fe | stalled | `idle_prompt` | true | `─── ↑ 1 more ───` |
  | qa | stalled | `idle_prompt` | | |

- **`mesh liveness --once`, rc 0:** `{"rows":3,"lines":0,"alerts":3}`.
  - The PM ruling expected no alert under the episode rule. Instead all three leads had activity at about 04:54-04:55Z, after their old alerts, so each was a new episode and the alerts were correct.
  - Each new `stall_alert` line has `pm_sent: true`, no `pm_error`, `marker: true` and `attention_skipped: "reply"`. The fe line also has `draft: true`.
  - `tmux show-options` afterwards: `%37 @mesh_stall=dialog`, `%38 @mesh_stall=idle_prompt`, `%36 @mesh_stall=idle_prompt`. The option was unset before the pass.
  - So the exact send argv delivered three times from the systemd-like env, with the scratch PM as source and target. I sent no separate probe message, since that would have been a duplicate.
  - The scratch `events.jsonl` gained exactly 3 lines, all `stall_alert`. No operator event was recorded for the delivered messages.
  - These markers stay on QA's panes until those leads are LIVE again; that is the designed clear. QA's rerun owns them.

## C: work_dispatch `sent=False` (report only, not fixed)
- `work_dispatch` passes `--source uid:<caller.agent_uid>` (`state.py`, `tools.py`).
- The dispatch row accepts only a PM caller. In production `identity.resolve` returns that caller with a non-empty uid; every resolution failure gives an UNKNOWN caller, which is refused before any send. There is no CLI path for `work_dispatch`.
- So the source is empty only for injected test callers.
- **QA's `sent=False` is therefore not the F3 failure.** It was a bare `exit 1` with no receipt reason, so its cause cannot be named from mesh's record.
- Related cases:
  - A resend reuses the stored `source_uid`. After a PM handover, that is the old PM's uid.
  - `Sent.error` now classifies a failed send, but `tools.py` still records only `reason or "exit N"`. Recording `sent.error` there would name the class next time. Suggested as a follow-up; it is outside this order's write set.

## Lead review notes
- I reviewed the diffs of `mesh/liveness.py` and `mesh/projmux.py`, the test changes and the three fixtures.
- **Marker clear:**
  - It runs only for a lead the pass probes (one with a running or verifying item and a known pane), and is retried until a seen line records it.
  - A lead that went idle with no item keeps its marker until its next alert.
- **F1 cost:** a lead whose screen changes on every pass (a running turn) writes one seen line per pass, at most about 720 a day per busy lead. The cap is still one per pass.
- **Draft flag scope:** `draft` is true only for the `↑ N more` box. Text typed after `❯` in a normal box is not flagged, because a plain capture cannot tell it from Claude Code's suggestion text.
- **Not changed here:** `mesh_status.liveness` still runs with the caller's pane env. QA's K4 note says that with a pane identity, `get agents` is scoped to the caller's project. `--once` and `--json` from the timer are unaffected.

## Gates
- **Worker:** RED then GREEN per item, in `tdd-log.md`.
  - Final: 117 liveness tests OK.
  - `make check`: 1032 tests OK, audit PASS, rc 0 (`worker-make-check-2.log`).
- **Lead:**
  - `uvx ruff check .`: all checks passed.
  - `bash scripts/scrub.sh`: 0 hits.
  - `python3 -m unittest tests.test_mesh_liveness`: OK.
  - `make check`: 1032 tests OK, audit PASS, rc 0 (`lead-make-check.log`).

## Commit path list (for Ship)
```
mesh/liveness.py
mesh/projmux.py
tests/test_mesh_liveness.py
tests/fixtures/liveness/dialog-menu.txt
tests/fixtures/liveness/dialog-resume-picker.txt
tests/fixtures/liveness/idle-draft-box.txt
docs/reports/WO-0076-backend.md
```
Not part of this order: these PM-owned files carry uncommitted edits from before it: `docs/tracker.md`, `docs/work-orders/2026-12-21-liveness-watch.md`, `docs/work-orders/2026-12-22-liveness-rework.md`, `docs/handoff.md` and `docs/reports/WO-0074-qa.md` (QA's).
