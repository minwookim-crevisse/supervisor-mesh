# Work order - liveness watch (0.3.0)

> Paths: `<repo>` = this repo. Absolute paths travel only in dispatch messages (DEC-0008).
> Common header: same as `docs/work-orders/2026-10-21-verification-skills.md`, EXCEPT write access as stated.
> Operating model: lead + in-process subagent worker + lead review (DEC-0016). No worker pane.
> Design: `docs/designs/liveness-watch.md` (DECIDED, W1-W8); spec row D143.

## WO-0071 - liveness watch (role: backend) - depends: WO-0066 pushed (f28428f)
**Read set:** the design (all of it); spec rows D93, D135, D137, D141, D142, D143; `mesh/view.py`, `mesh/status.py`, `mesh/projmux.py`, `mesh/tmux.py` (classify, capture), `mesh/cli.py`, `mesh/init.py` (the `.mesh/bin` launcher), `mesh/defaults.py`, `mesh/model.py` (Config), `mesh/hints.py`, `templates/slack/`, the WO-0050 and WO-0060 reports (usage-limit and dialog screens).
**Write access:** NEW `mesh/liveness.py`, `mesh/cli.py`, `mesh/view.py`, `mesh/tools.py` (only to expose `liveness` in `mesh_status`), `mesh/projmux.py` (read helpers and the attention call), `mesh/tmux.py` (classifier labels only), `mesh/model.py` + `mesh/defaults.py` (`[liveness]` config: `stall_after_min` 5-240 default 20, `held_items`), `mesh/hints.py`, `mesh/init.py` (the operator-only install step), `skills/init/SKILL.md` and `skills/run/SKILL.md` (texts), NEW `templates/systemd/` (unit templates), NEW `tests/test_mesh_liveness.py` + fixtures under `tests/fixtures/liveness/`, existing tests only where they pin the mesh_status key list (list each), your report `docs/reports/WO-0071-backend.md`.
**Must (one vertical slice at a time, RED captured then GREEN; expected values from the design tables):**
1. W1 signal and W6 held items; W7 unknown handling (bounded projmux/git calls, never a refusal).
2. W2 classifier with one fixture per label, including a reply that mentions a limit above the input box (must not be `usage_limit`).
3. W3 `mesh liveness --json` and `mesh_status.liveness`; existing keys keep name and shape. Config keys are not stored state: no schema bump (the D142 fingerprint must stay green; if you find you need a stored field, stop and ask).
4. W4 alerts once per episode: projmux attention on the lead pane, one projmux message to the pinned PM (short, under 1 KB, pointer style), one `stall_alert` events line; Slack only through the existing bridge when the project set it up. Nothing is typed into any pane; no resume, relaunch or dialog answer anywhere in the code path (a test asserts the tmux/projmux calls made are read-only plus attention and message).
5. W5 `--once` holds no state beyond events lines; W8 `mesh liveness install|uninstall` prints the units first, installs only after an explicit confirm flag the operator passes, refuses where systemd is absent, and the PM can never run it (operator_only hint; the MCP tools never call it).
**DoD (captured):** RED then GREEN per slice; `make check` exit 0 with the tail; ruff 0; scrub 0; `git diff --stat`; the unit files printed by `install --dry-run` for a scratch project; lead review of every file. No live install on this host in this order (qa does the live check in WO-0074). Load rule for test_mesh_d121/d122 as before.

## WO-0074 - live check of WO-0071 (role: qa) - depends: WO-0075 pushed (0031bc1)
**Read set:** this file (WO-0071), `docs/designs/liveness-watch.md`, `docs/reports/WO-0071-backend.md` (PM rulings Q1-Q9 and the open items), `.claude/skills/verify-supervisor-mesh/SKILL.md` (operator-stand-in mode, usage-limit stop, second-PM helpers from WO-0054).
**Write access:** your report `docs/reports/WO-0074-qa.md`; evidence under `~/.local/state/supervisor-mesh-qa/WO-0074/`; a throwaway projmux project you delete at the end. Nothing else in this repo.
**Must:** install from commit 0031bc1 at PROJECT scope, `mesh_init`, three leads with one `running` item each; set `[liveness] stall_after_min = 5` in the scratch config (deviation, recorded) so the run is short.
- K1 a lead left idle at its prompt with its item running -> one stall_alert (cause idle_prompt) within 5 + 2 min: projmux attention on its pane, one PM message, one events line; no second alert while still idle; a new alert only after it was live again.
- K2 a lead left on a dialog (resume or selection menu, real capture) -> stall_alert with cause dialog; replaces the constructed fixture wording if it differs (record the real line, redacted).
- K3 a working lead (a long read-only task) -> no alert.
- K4 `mesh liveness --json` and `mesh_status.liveness` rows match; `screen_baseline` shown on a first pass.
- K5 the timer path: the OPERATOR runs `mesh liveness install --yes` for the scratch project only (one step through the PM, the exact command and the printed units shown first); the timer fires at least twice (journal lines); `uninstall --yes` leaves 0 units (`systemctl --user list-unit-files 'supervisor-mesh-liveness*'`).
- K6 nothing typed into any pane by the watch: compare each lead pane's input line before and after every pass; no resume, relaunch or dialog answer in projmux events.
**Operator keystrokes:** K5 install and uninstall only, one step at a time through the PM; folder trust under the standing delegation.
**DoD (captured):** K1-K6 verdicts with evidence paths; units removed; the scratch project, agents and marketplace deleted; this repo's `git status` equal before and after; scrub 0 on your report.

## Constraints
Read-only on `docs/decisions/`, `docs/tracker.md`, `docs/work-orders/`, `AGENTS.md`, `README.md`, design docs. No commits, no push. No worktree-destroying git commands. No secrets, session ids or absolute home paths in repo files. Self-report is not evidence. Worktrees under the durable root, never /tmp or a scratchpad.
