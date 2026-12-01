# Work order - durable worktrees (0.3.0)

> Paths: `<repo>` = this repo. Absolute paths travel only in dispatch messages (DEC-0008).
> Common header: same as `docs/work-orders/2026-10-21-verification-skills.md`, EXCEPT write access as stated.
> Operating model: lead + in-process subagent worker + lead review (DEC-0016). No worker pane.

## WO-0063 - say where worktrees live, warn when one is in /tmp (role: backend) - depends: WO-0064 pushed (aa886dd)
**Finding (adopt1 PF-020, P1):** mesh never says where a lead or worker puts its git worktree. Claude Code names a per-session scratchpad under `/tmp` for temporary files, so leads and workers put worktrees there. On a reboot, systemd-tmpfiles emptied `/tmp` and about 40 minutes of uncommitted work was lost. The plugin's own PM lost scratch evidence the same way earlier.
**Decisions (PM, no guessing):**
- D1 The durable root is `${XDG_CACHE_HOME:-~/.cache}/supervisor-mesh/worktrees/<project dir name>-<first 8 hex of sha256(realpath(root))>`. No config key and no state field (no schema bump). One function computes it; `mesh_init` creates the directory (mode 0700); the dispatch header names it as an absolute path (dispatch messages may carry absolute paths, repo files may not).
- D2 One new header line in `mesh/dispatch.py` HEADER: worktrees and intermediate patches go under that root, never `/tmp` or a session scratchpad; at each GREEN slice of a long attempt, save `git diff` as a patch under `<root>/<item id>/`. The header stays well inside MAX_MESSAGE (4096 bytes): test it with the longest realistic order.
- D3 `mesh_status` gains `worktrees: {root, outside: [...]}` from one `git worktree list --porcelain` in the snapshot (no new projmux call): `outside` lists worktrees of this repo whose path is under `/tmp` (or `$TMPDIR`) or contains `/scratchpad/`; when not empty, `next` gets a hint to move them (`git worktree move`), not operator_only. The git call failing gives `worktrees: null`, never a refusal.
- D4 Same rule in text: `agents/role-lead-*.md` (one line each, in the existing constraints block), `templates/AGENTS.md` Cleanup rules (one line), `skills/dispatch/SKILL.md` constraints line. Also add `docs/reference/` to the templates/AGENTS.md restore order (WO-0045 open item).
- D5 When an item closes, `next` reminds the lead's worktree cleanup (`git worktree remove`, then `git worktree prune`) only if that item's worktree exists under the root; no automatic removal.
**Read set:** `mesh/dispatch.py`, `mesh/view.py`, `mesh/hints.py`, `mesh/init.py`, `mesh/git.py`, `agents/role-lead-*.md`, `templates/AGENTS.md`, `skills/dispatch/SKILL.md`, adopt1 PF-020 (quoted above).
**Write access:** the files in the read set, NEW `tests/test_mesh_worktrees_wo0063.py`, existing tests only where they assert the header text or the mesh_status key list (list each), your report `docs/reports/WO-0063-backend.md`.
**DoD (captured):** RED then GREEN per decision; the header byte size before and after; `make check` exit 0 with the tail; ruff 0; scrub 0; `git diff --stat`; lead review of every file. Load rule for test_mesh_d121/d122 as before.

## Constraints
Read-only on `docs/decisions/`, `docs/tracker.md`, `docs/work-orders/`, `AGENTS.md`, `README.md`, design docs. No commits, no push. No worktree-destroying git commands. No secrets or absolute home paths in repo files. Self-report is not evidence. Your own worktrees follow D1 already.
