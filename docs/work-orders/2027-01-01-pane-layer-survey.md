# Work order - which parts of mesh depend on the pane layer (phase 0 of mesh on Orca)

> Paths: `<repo>` = this repo. Absolute paths travel only in dispatch messages (DEC-0008).
> Common header: same as `docs/work-orders/2026-10-21-verification-skills.md`, EXCEPT write access as stated.
> Operating model: lead + in-process subagent worker + lead review (DEC-0016). No worker pane.
> Background: `docs/designs/mesh-on-orca.md` sections 2, 4.2, 4.3, 6 and 8. Section 6 names seven modules as retirement candidates from a line count; nobody has read them for that purpose.

## WO-0094 - survey: pane-layer dependence, by reading and by one measurement (role: qa) - depends: none
**Why:** phase 0 wants a core that runs from a plain shell with no pane layer and no caller identity. Before any code moves, we need to know what actually depends on what. This order changes no code.
**Must:**
1. Import graph: for every module in `mesh/`, which of the pane-layer modules (`projmux`, `pane`, `tmux`, `liveness`) and authority modules (`identity`, `pin`, `confirm`) it imports, directly or through one hop, and whether the use sits behind a parameter or seam that a caller can replace, or is hard-wired. A table, produced by a script kept in the evidence.
2. Tools: for each MCP tool, list each check that needs to know who the caller is (pin, role, pane), with file and line, and say what the tool would still guarantee if that check were gone and the transition needed mesh-produced evidence instead.
3. One measurement: in a `git archive` export of `main` under the durable root (not a worktree, nothing committed), remove the seven modules and run test discovery. Record, per test file: imports fail, runs and passes, runs and fails. Then the same with only the three authority modules removed. Keep the raw output.
4. Behaviour that would be lost: each behaviour that exists only because of the pane or authority modules, named with its decision number (for example the confirm popup, the pin, the stall alert), and one line on what would take its place under the design, or "nothing: dropped".
5. The smallest cut: the shortest list of seams that would let the core import and pass its own tests without the seven modules. A recommendation, not a patch.
**Write access:** your report `docs/reports/WO-0094-qa.md` on branch `wo-0094-pane-survey` in your own worktree under the durable root, cut from `main` at 7eaa906. Commit there, no push. No change to `mesh/`, `tests/`, `scripts/`, `skills/`, `agents/` or `templates/` on that branch.
**DoD (captured):** the import table; the per-tool table with file and line; the two measurement runs with counts and the raw output path; the lost-behaviour list; the cut list; scrub 0 and the two drift checks on the branch; `git log --oneline main..wo-0094-pane-survey`.

## Constraints
Read-only on `docs/decisions/`, `docs/tracker.md`, `docs/work-orders/`, `docs/conventions/`, design docs, `AGENTS.md`, `README.md`. No push. No worktree-destroying git commands. The export is removed by exact path when the order is done. No secrets, session ids or absolute home paths in repo files. Self-report is not evidence: every count comes with the command that produced it.
