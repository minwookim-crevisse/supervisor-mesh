# Work order - PM pin module (0.3.0)

> Paths: `<repo>` = this repo. Absolute paths travel only in dispatch messages (DEC-0008).
> Common header: same as `docs/work-orders/2026-10-21-verification-skills.md`, EXCEPT write access as stated.
> Operating model: lead + in-process subagent worker + lead review (DEC-0016). No worker pane.
> Design: `docs/designs/pm-pin.md` candidate 1; DEC-0019 (candidate 2 follows as WO-0057).

## WO-0056 - move every pin rule into `mesh/pin.py`, no behaviour change (role: backend) - depends: WO-0065 pushed (5f47807)
**Read set:** `docs/designs/pm-pin.md`; DEC-0019 in `docs/decisions/0001-decision-log.md`; spec rows D109, D114, D117, D120, D141 in `docs/designs/mcp-server-spec.md`; `mesh/cli.py` (`hook_decision`, `record_event`), `mesh/tools.py` (`_pin_check`, `_pin`), `mesh/layers.py` (`pm_gate`, `proven_caller`, the PM_GATE_RULES and *_WHY texts), `mesh/model.py` (`RePin`, `pm_uid`), `mesh/view.py` (the `pm` facts and the A9 resume-first hint), `mesh/hints.py`; every test that names these.
**Write access:** NEW `mesh/pin.py`, `mesh/cli.py`, `mesh/tools.py`, `mesh/layers.py`, `mesh/view.py`, `mesh/hints.py`, NEW `tests/test_mesh_pin.py`, your report `docs/reports/WO-0056-backend.md`. Existing tests stay UNCHANGED (an import path change is the only allowed edit; list each).
**Must:**
- `mesh/pin.py` owns the pin state reading and every handover rule. Its interface is two things: a verdict (may this caller act as the PM; if not, the fixed rule code and the existing text) and the handover transition (record a pending re-pin; check and apply it at mesh_init apply). The hook, `mesh_init`, `proven_caller` and the view call it; none of them reads `pm_uid` / `pm_repin` directly any more.
- Pure move: refusal codes, rule codes, refusal texts, hook_error codes, `mesh_status` output and state writes are byte-identical. No schema change (the fingerprint test must stay green without a bump).
- Before any edit, capture at the base a table of cases (no pin; caller is the pinned PM; other PM Running; other PM offline; other PM absent from projmux; two live PMs; pending re-pin for this caller; re-pin naming another uid; re-pin with the code refused; projmux unavailable) through the hook, mesh_init apply and a PM verb; the captures are literals in `tests/test_mesh_pin.py`.
**DoD (captured):** the captures pass at the base and after the move; a grep showing no `pm_uid` / `pm_repin` reads outside `mesh/pin.py`, `mesh/model.py` and `mesh/store.py`; `make check` exit 0 with the tail; ruff 0; scrub 0; `git diff --stat -- tests` showing only the new file (plus listed import edits); lead review of every file. Load rule for test_mesh_d121/d122 as before.
**Then:** WO-0057 (DEC-0019 handover) builds on this module; its live tmux-client check comes first.

## Constraints
Read-only on `docs/decisions/`, `docs/tracker.md`, `docs/work-orders/`, `AGENTS.md`, `README.md`, design docs. No commits, no push. No worktree-destroying git commands. No secrets or absolute home paths in repo files. Self-report is not evidence. Worktrees under the durable root, never /tmp or a scratchpad.
