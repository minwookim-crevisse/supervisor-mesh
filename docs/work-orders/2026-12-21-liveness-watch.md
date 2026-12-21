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

## WO-0074 - live check of WO-0071 (role: qa) - depends: WO-0071 committed
Scratch project from the committed tree: one lead made idle with an item `running`, one left on a dialog, one live; operator installs the timer in the scratch project only (one operator step through the PM); alert within 20 + 2 minutes for the first two, none for the third; nothing typed into any pane; uninstall leaves no unit behind. Order text follows WO-0071's report.

## Constraints
Read-only on `docs/decisions/`, `docs/tracker.md`, `docs/work-orders/`, `AGENTS.md`, `README.md`, design docs. No commits, no push. No worktree-destroying git commands. No secrets, session ids or absolute home paths in repo files. Self-report is not evidence. Worktrees under the durable root, never /tmp or a scratchpad.
