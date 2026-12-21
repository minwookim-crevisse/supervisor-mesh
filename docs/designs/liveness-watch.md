# Liveness watch (D143 draft, 0.3.0, WO-0071)

> Status: DECIDED 2026-12-21. Operator decided the order (stall watch first in 0.3.0) and answered L1 (a), L2 20 min, L3 Slack only when set up.
> Sources: adopt1 PF-035 (P0 for the project: a lead stopped three days on a spend limit, nobody saw it), PF-038 (no machine-readable blocked state), PF-033 (messages "delivered" to a session that never received them). Plugin-side evidence: WO-0050 and WO-0060 live runs (usage-limit footers read as idle), the 2026-12-01 reboot (a lead stuck on the resume dialog, messages refused).

## Problem
mesh finds a stall only when someone calls `mesh_status`, and its stall rule looks at item phases and projmux interaction, not at whether the lead's session is actually doing anything. A lead can sit on a usage or spend limit, a dialog, a crashed or forked session, while its item stays `running` and every message shows `delivered`.

## Decisions
- W1 Signal, cause-independent. A lead is LIVE when any of these moved in the last N minutes: its transcript file (projmux `transcriptPath` for the agent's live session), any file under that session's subagent transcripts, or its pane screen (hash of a plain capture). An item in `running` or `verifying` whose lead is not LIVE for N minutes is STALLED. No cause is needed to raise it.
- W2 Cause label, never the trigger. For a STALLED lead, a fixed classifier reads the bottom of the pane and returns one label: `usage_limit`, `spend_limit`, `dialog` (resume / trust / permission / selection menu), `idle_prompt`, `no_session` (transcript path missing or not growing while projmux says delivered: PF-033), `pane_dead`, `unknown`. The label and the matched line (redacted) are shown; a wrong label never hides a stall.
- W3 Machine-readable state (PF-038). `mesh liveness --json` prints, per lead of the project: `{role, uid, state: live|stalled|absent, since, last_activity, cause, item_ids}`. `mesh_status` gains the same rows under `liveness`. Read-only; nothing is typed into any pane.
- W4 Alert. A new STALLED (not alerted before for that lead and item) produces: (a) projmux attention on the lead's pane (visible in the operator's tmux status), (b) one projmux message to the pinned PM naming the lead, item, cause and the recovery hint, (c) one line in `.mesh/events.jsonl` (`type: stall_alert`). Repeats only after the lead was LIVE again. The watch never resumes, relaunches, types or answers dialogs.
- W5 One-shot check. `mesh liveness --once` does one pass and exits; it holds no state beyond the alert lines in events.jsonl. Whatever schedules it (L1) only runs that command, so a crash or reboot loses nothing.

- W6 Paused work (adopt1 PF-039): an item held by a decision is not a stall. Until a `paused` state exists (WO-0073), `[liveness] held_items = ["<id>", ...]` in config lists items the watch skips (PM-editable, read per call, outside the verify hash); once `paused` exists, paused items are never STALLED and the list is retired.
- W7 Fail quiet, not blind. A projmux or git call that fails or times out gives `state: unknown` for that lead (never an alert, never a refusal) and one `liveness_unknown` line per pass; three passes in a row of `unknown` for the same lead is itself alerted once (cause `watch_blind`).
- W8 Scheduling (L1 a). An operator-only step (`/supervisor-mesh:init` stage or `mesh liveness install`) prints the exact user units first: a `.service` running the project's own launcher under `.mesh/bin/` with `liveness --once`, and a `.timer` every 2 minutes; then installs them under `~/.config/systemd/user/` only after the operator confirms; `mesh liveness uninstall` removes them. The launcher resolves the installed plugin at run time, so an update needs no reinstall. Where systemd is absent, the step says so and stops.

## Operator answers (2026-12-21)
- L1 Who runs the check after a reboot with nobody at the keyboard?
  - (a) CHOSEN: a per-user systemd timer (WSL has systemd on) running `mesh liveness --once` every 2 minutes for each registered mesh project. Installed by an operator-only init step that prints the exact unit files first; removable with one command.
  - (b) A projmux `post-attach` hook: runs only once the operator attaches after a reboot.
  - (c) The PM's own `/loop`: dies with the PM session, so it cannot catch a stalled PM.
- L2 N, the quiet time before STALLED. CHOSEN 20 minutes default, `[liveness] stall_after_min` in config (range 5-240), read per call, outside the verify hash.
- L3 Operator channel beyond tmux attention. CHOSEN none by default; the Slack bridge (DEC-0005) when the project set it up.

## Out of scope
Auto-recovery of any kind; the PM's own liveness (a later step: the timer can also check the pinned PM); projmux delivery fixes (upstream, PF-024..029).

## Tests (TDD, expected values from these tables)
- W1 table: transcript / subagent file / screen moved or not, item phase, N boundary both sides.
- W2 fixtures: one captured screen per label, plus a lead's reply text that mentions a limit (the false positive adopt1 saw) labelled by position, not by keyword alone.
- W3 JSON shape; W4 alert once per stall episode, again after LIVE; W5 no state written except the alert line.
- Live (qa): a scratch lead made idle with an item `running`, and one left on a dialog: alert within N + 2 minutes, nothing typed into either pane.
