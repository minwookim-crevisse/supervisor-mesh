# WO-0071 - liveness watch (backend lead report)

> Order: `docs/work-orders/2026-12-21-liveness-watch.md` (WO-0071). Design: `docs/designs/liveness-watch.md` (W1-W8), spec row D143.
> Base: f28428f. Operating model: lead + one in-process subagent worker (DEC-0016); lead review of every file, lead re-run of the gates.
> Evidence (outside the repo): `~/.local/state/supervisor-mesh-qa/WO-0071/` (tdd-log.md with RED/GREEN per slice, pm-rulings.md, worker and lead make check logs, install-dry-run.txt).

## Result
- **Done**, with the gates captured (see "Gates").
- No live install on this host. No `systemctl` call was run. No commits, no push.
- Every W1 to W8 decision is implemented, and every PM ruling (Q1 to Q9) is applied.

## What was built
- `mesh/liveness.py` (new): a pure decision core and thin I/O around it.
  - **W2 cause classifier**, `cause(screen, *, pane_alive, no_session)`:
    - Labels: `usage_limit`, `spend_limit`, `dialog`, `idle_prompt`, `no_session`, `pane_dead`, `unknown`.
    - Labelled by position:
      - A limit line counts when it is in the footer under the active input box, or in the bottom lines when no box is shown.
      - Above the box, only the exact Claude Code system-entry forms count, and only within the latest turn and 12 non-empty lines (Q7).
      - A model reply that mentions a limit stays `idle_prompt`.
    - The matched line is redacted: escapes, home paths, emails, uuids and token-like strings are masked, and the line is cut at 120 characters.
  - **W1 signal**:
    - A lead is LIVE when any of these moved within `stall_after_min`:
      - its transcript (projmux `transcriptPath`);
      - any `subagents/*.jsonl` of that session;
      - its screen hash (one plain capture, compared with its latest `liveness_seen` line or `stall_alert` hash, Q1).
    - STALLED: an item in running or verifying whose lead is not LIVE.
    - The boundary is tested on both sides.
    - Rows: `{role, uid, state: live|stalled|absent|unknown, since, last_activity, cause, cause_line, item_ids, screen_baseline}`.
  - **W6**: `[liveness] stall_after_min` (5-240, default 20) and `held_items`.
    - Read per call through `model.LivenessConfig`.
    - Not stored and outside the verify hash; the D142 fingerprint test is unchanged and green.
  - **W7**:
    - Every projmux and tmux call is bounded.
    - A failure gives `unknown` for that lead, never a refusal.
    - Each pass writes one `liveness_unknown` line.
    - Three passes in a row raise one `watch_blind` alert.
  - **W5 `--once`**:
    - Its only state is events lines; `state.json` is byte-identical after a pass (tested).
    - An episode is derived from the lines (Q2): a second pass on the same facts sends no alert, and activity followed by quiet starts a new episode.
  - **W4 alert, per episode**:
    1. Attention on the lead's pane: `attention list --json --all`, then `attention toggle` only when the pane's `attention_state` is empty. `clear` is never called.
       - A non-empty state is recorded as `attention_skipped: "<state>"`.
       - A list failure or no pane is recorded as `attention_skipped: true` (Q4 and Q9).
    2. One projmux message to the pinned PM: under 1000 bytes, pointer style, with a recovery hint from `hints.LIVENESS_RECOVERY`, no source uid and a deterministic ref per episode.
    3. One `stall_alert` events line.
    4. Slack only when `scripts/slack/slack_bridge.py` exists and the root `.env` names both keys (presence only).
       - The text goes into a 0600 `O_EXCL` file under `.mesh/`, which is deleted in `finally` (Q5).
  - **W8** `install|uninstall [--yes] [--dry-run]`:
    - Both units are printed first, and nothing is written without `--yes`.
    - Units: `supervisor-mesh-liveness-<name>-<sha8>.{service,timer}` (the durable_root key), from the new `templates/systemd/`.
      - The service is oneshot: `WorkingDirectory=<root>`, then `ExecSearchPath=` (Q9: only the directories of python3, projmux, tmux and git, each checked), then `ExecStart=<root>/.mesh/bin/mesh liveness --once`.
      - The timer runs on `OnBootSec=2min` and `OnUnitActiveSec=2min`.
    - Refusals: `systemd_absent`, `unsafe_path` (shell or systemd characters in the project path), `unsafe_tool_dir`, `tool_missing` and `launcher_missing`.
    - The units hold no env value (tested).
- `mesh/store.py` (Q8):
  - `append_liveness(record)` accepts only `liveness_seen`, `liveness_unknown` and `stall_alert`; any other type is refused (tested).
  - `event_lines()` is the public reader.
  - The docstring's writer list is updated. The existing writers and `state.json` are unchanged.
- `mesh/projmux.py`: `attention_flags()` and `attention_toggle(pane)`. There is no clear method.
- `mesh/cli.py`: `mesh liveness [--json] | --once | install | uninstall`. These are not in `tools.REGISTRY`, and no MCP tool calls install (tested).
- `mesh/view.py` and `mesh/tools.py`:
  - `mesh_status.liveness` is the last key. It is read-only: it writes nothing and alerts nobody (Q3).
  - It reuses the one `get agents` answer.
  - `lead_roles()` is shared by `mesh_status` and liveness.
- `mesh/hints.py`:
  - `LIVENESS_RECOVERY` holds the recovery text for each cause.
  - The `liveness.install` hint is `operator_only`. It shows in `next` when a live lead holds work and no timer unit exists.
- `skills/init/SKILL.md`: the operator-only timer step.
- `skills/run/SKILL.md`: what a stall alert means, and that the operator recovers it.

### No recovery in the code path (tested)
- An argv allowlist test records every process started during a stall pass. The only commands allowed are:
  - `projmux get agents`, `projmux get panes`, `projmux describe agent`, `projmux attention list`;
  - `projmux attention toggle`, `projmux agent message send`;
  - `tmux -L projmux capture-pane`;
  - `python3 scripts/slack/slack_bridge.py send`.
- Every allowed prefix is exercised in that test.
- An AST test over `mesh/liveness.py` finds no call to type, enter, clear, popup, resume, relaunch or answer, and no such word in any argv list.

## Existing tests changed (pinned mesh_status key list only)
- `tests/test_mesh_view.py`: `WO0045_KEYS` gains `liveness`.
- `tests/test_mesh_view_wo0045.py`: `NEW_KEYS` gains `liveness`.
- `tests/test_mesh_worktrees_wo0063.py`: the "last key" test now expects `[..., "worktrees", "liveness"]`.

## PM rulings (recorded here; the design doc is unchanged)
- **Q1**: `liveness_seen` lines hold `{lead_uid, item_ids, sha256, at}` only. At most one per lead per pass, and only for a lead whose files are quiet and that holds an item.
- **Q2**: the episode is derived from the lines. A lead is alerted when a `stall_alert` line exists for (lead, item) at or after its last activity.
- **Q3**: `mesh_status.liveness` is read-only, with a bounded capture. A timeout gives `unknown`.
- **Q4**: `attention list` runs first, and a pane is toggled only when unflagged. `clear` is never called, and a list failure is recorded as `attention_skipped`.
- **Q5**: Slack runs through `scripts/slack/slack_bridge.py` only when it is set up (key presence only). The temp file is 0600 under `.mesh/`, not named `.env*`, and deleted in `finally`.
- **Q6**: the unit names, their content, and the print-first / `--yes` flow. Install is refused when the project path holds metacharacters, and no env value goes into the units.
- **Q7**: above the box, only the exact system-entry lines count. Three fixtures are pinned:
  - the real WO-0060 screen gives `spend_limit`;
  - reply prose gives `idle_prompt`;
  - an old limit line above a newer finished turn gives `idle_prompt`.
- **Q8**: `store.py` was added to the write set, for exactly one restricted append and one public reader.
  - Also confirmed: the `delivered_at` stand-in for "delivered" (the latest history time of an item whose last send was delivered).
  - Also confirmed: a screen seen for the first time counts as moved, and rows show `screen_baseline: true` in that case.
  - Also confirmed: a live lead with no item is reported live and not probed.
  - Also confirmed: `cause_line` is redacted the same way as evidence.
- **Q9**: `ExecSearchPath=` holds only the tool directories, never the shell PATH. Each directory is checked: safe path, not `/tmp`, `$TMPDIR`, `/mnt/` or a scratchpad, and not writable by group or others. A tool that is not found is refused with `tool_missing`. A non-empty attention state is recorded as `attention_skipped: "<state>"`.

## Lead review notes
- I reviewed every changed file:
  - `mesh/liveness.py` in full: the classifier, the decision core, `once`, `_alert`, Slack, install and uninstall;
  - the diffs of `store.py`, `projmux.py`, `hints.py`, `cli.py`, `tools.py`, `view.py`, `model.py`, `defaults.py` and both skills;
  - the templates and the fixtures.
- **Found by the lead and reworked (R1)**: on this host the systemd user PATH does not hold projmux, so every timer pass would have been blind. The fix is ruling Q9.
- **Deviation**: `unit_names` imports the private `git._leaf`, to reuse the one project-key definition. `git.py` was not in the write set.
- **Known limits, for WO-0074 to check**:
  - Without the timer, `mesh_status` cannot show a stalled lead whose pane exists, because a screen seen for the first time counts as moved. Rows mark this with `screen_baseline`.
  - The resume-dialog fixture wording is constructed; no resume dialog has been captured yet.
  - git is in the ExecSearchPath tool list by ruling, but the current `--once` path starts no git process.
  - Attention on a pane that projmux already shows as `busy` is not raised; the PM message still goes out.

## Gates
- **Worker**: RED then GREEN per slice (W2, Q7, W1+W6+W7, W3, W5+W4+store, W8, R1), all logged in `tdd-log.md`.
  - Final: `tests.test_mesh_liveness`, 100 tests OK. `make check`: 1015 tests OK, audit PASS, rc 0.
- **Lead re-runs**:
  - `make check` before R1: audit PASS, rc 0 (`lead-make-check.log`).
  - `make check` after R1: 1015 tests OK, audit PASS, rc 0 (`lead-make-check-2.log`).
  - `uvx ruff check .`: All checks passed.
  - `bash scripts/scrub.sh`: 0 hits.
  - `python3 -m unittest tests.test_mesh_liveness`: 100 tests OK.
  - test_mesh_d121/d122 did not fail in any run.
- **Dry run**: the `install --dry-run` output for a scratch project under the durable worktree root is in `install-dry-run.txt`, exit 0. The scratch dir was removed.

## Commit path list (for Ship)
```
mesh/liveness.py
mesh/cli.py
mesh/defaults.py
mesh/hints.py
mesh/model.py
mesh/projmux.py
mesh/store.py
mesh/tools.py
mesh/view.py
skills/init/SKILL.md
skills/run/SKILL.md
templates/systemd/liveness.service
templates/systemd/liveness.timer
tests/test_mesh_liveness.py
tests/fixtures/liveness/dialog-menu.txt
tests/fixtures/liveness/dialog-permission.txt
tests/fixtures/liveness/dialog-resume.txt
tests/fixtures/liveness/dialog-trust.txt
tests/fixtures/liveness/idle-prompt.txt
tests/fixtures/liveness/idle-reply-mentions-limit.txt
tests/fixtures/liveness/limit-lines-above-box.txt
tests/fixtures/liveness/old-limit-above-done-turn.txt
tests/fixtures/liveness/spend-limit-footer.txt
tests/fixtures/liveness/unknown-shell.txt
tests/fixtures/liveness/usage-limit-footer.txt
tests/fixtures/liveness/usage-limit-in-place.txt
tests/test_mesh_view.py
tests/test_mesh_view_wo0045.py
tests/test_mesh_worktrees_wo0063.py
docs/reports/WO-0071-backend.md
```
These coordination files are not part of this order: `docs/designs/mcp-server-spec.md`, `docs/reports/fleet-findings.md`, `docs/tracker.md`, `docs/designs/liveness-watch.md`, `docs/handoff.md` and `docs/work-orders/2026-12-21-liveness-watch.md`. They are PM-owned, with uncommitted edits from before this order.
