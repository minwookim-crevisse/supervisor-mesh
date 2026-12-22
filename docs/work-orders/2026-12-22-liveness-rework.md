# Work order - liveness watch rework from the live run (0.3.0)

> Paths: `<repo>` = this repo. Absolute paths travel only in dispatch messages (DEC-0008).
> Common header: same as `docs/work-orders/2026-10-21-verification-skills.md`, EXCEPT write access as stated.
> Operating model: lead + in-process subagent worker + lead review (DEC-0016). No worker pane.
> Design: `docs/designs/liveness-watch.md`; spec D143. Live findings: QA WO-0074 interim (2026-12-22).

## WO-0076 - make the alert path work outside a tmux pane (role: backend) - depends: WO-0075 pushed (0031bc1)
**Findings (QA, live, Claude Code 2.1.354, projmux 0.19.0):**
- F1 Detection took ~12-13 min instead of N+2: while the transcript is fresh no `liveness_seen` line is written, so the first quiet pass treats the screen as first-sight and the clock restarts.
- F2 Every alert had `attention_skipped`: without `TMUX` (the systemd context) `projmux attention list` talks to the default tmux socket and exits 1; and an idle lead always shows attention_state `reply`, so the "already flagged" rule (Q4/Q9) skips it anyway.
- F3 Every alert had `pm_sent=false`: `projmux agent message send` without `--source` and without an active pane fails; the reason was not recorded.
- F4 The real 2.1.354 `/resume` picker (lowercase footer "enter to resume ... esc to close") is labelled `unknown`; the fixture was a different dialog.
**Must (RED captured on a fixture or fake runner for each, then GREEN):**
1. F1: a lead with a running/verifying item gets its screen hash recorded on every pass, also while its files are fresh, so quiet time is measured from the last real change; one line per lead per pass stays the cap.
2. F2: every projmux/tmux call the pass makes targets the projmux socket explicitly (no reliance on `TMUX`), and the alert flag no longer depends on the generic `reply` state: use a dedicated marker the watch owns (for example a pane user option such as `@mesh_stall`, set on alert and cleared when the lead is live again; it is never the operator's flag) and test that an operator flag is untouched.
3. F3: the PM message is sent with an explicit `--source` anchor that works from systemd (choose and justify: the pinned PM agent as source to itself, or projmux notification if it delivers to the PM pane); on failure the alert line records `pm_error` (the projmux error class, no message text).
4. F4: add a real-capture fixture of the 2.1.354 `/resume` picker (redacted, from QA's evidence) labelled `dialog`; matching stays case-insensitive on the fixed footer forms.
5. Run the existing liveness tests unchanged except where they pinned the broken behaviour (list each).
**DoD (captured):** RED then GREEN per item; `make check` exit 0 with the tail; ruff 0; scrub 0; one `mesh liveness --once` run from a shell with `TMUX` and `PATH` reduced to the systemd values against QA's kept scratch project (read its evidence dir for the uids; do not touch its panes), showing `pm_sent=true` and the marker set; lead review of every file.
**Then:** QA reruns WO-0074 K1, K2 and K5 on the same scratch project.

## Constraints
Read-only on `docs/decisions/`, `docs/tracker.md`, `docs/work-orders/`, `AGENTS.md`, `README.md`, design docs. No commits, no push. No worktree-destroying git commands. No secrets, session ids or absolute home paths in repo files. Never type into, resume, relaunch or answer any pane. Worktrees under the durable root.
