# Work order - mixed plugin versions must not corrupt or misread state (0.3.0)

> Paths: `<repo>` = this repo. Absolute paths travel only in dispatch messages (DEC-0008).
> Common header: same as `docs/work-orders/2026-10-21-verification-skills.md`, EXCEPT write access as stated.
> Operating model: lead + in-process subagent worker + lead review (DEC-0016). No worker pane.

## WO-0062 - schema version discipline (role: backend) - depends: WO-0059 pushed (82e245e)
**Finding (adopt1 PF-019, P1, PM-checked):** after an upgrade to 0.2.2 the lead panes still ran the 0.2.1 MCP server. 0.2.2 had added `Proposal.at` WITHOUT raising `SCHEMA_VERSION` (`mesh/model.py:681`, still 1), so the 0.2.1 strict loader (`mesh/model.py:1020`) refused the file as `state_corrupt`. The guard that already exists (`mesh/store.py:286-301`: a NEWER schema is read non-strictly and never written, `SchemaTooNew`, hint "update the plugin") never fired, because the version was not raised. Note the danger of the other fix: an old server that ignored unknown fields AND wrote the file back would silently drop the new fields.
**Read set:** `mesh/model.py` (Doc and nested dataclasses, `load_doc`, `_dataclass_from_json`, `SCHEMA_VERSION`), `mesh/store.py` (load path, `SchemaTooNew`, write path), every test that names `schema_version` or `SchemaTooNew`, `README.md` section on updating, `skills/init/SKILL.md`, adopt1 PF-019 text (quoted above).
**Write access:** `mesh/model.py`, `mesh/store.py`, `mesh/hints.py` (texts only), `README.md` (the update paragraph only), `skills/init/SKILL.md` (the update/reload text only), NEW `tests/test_mesh_schema_wo0062.py`, existing tests only where they assert the version number (list each), your report `docs/reports/WO-0062-backend.md`.
**Must (RED captured, then GREEN):**
1. Raise `SCHEMA_VERSION` to 2 and add the one migration that reads a version-1 file (with or without `Proposal.at`) into the current model; the file is written as version 2 on the next write. No other behaviour change.
2. A schema fingerprint test: a digest of every field name and type of `Doc` and its nested dataclasses is pinned in the test next to `SCHEMA_VERSION`. Changing any field without raising the version (and updating the pin and adding a migration) fails `make check`. The test message says exactly that.
3. `SchemaTooNew` (a newer file met by an older plugin) is a distinct refusal code and its message names both schema versions and says: restart this pane's Claude session (the MCP server keeps the version it started with), then retry. Reads stay possible, writes refused, as today.
4. `README.md` update paragraph and the init skill's update text: after `claude plugin update`, restart EVERY pane of the project (PM and every lead): `/exit` in the pane, then `projmux agent resume uid:<agent uid>` from a shell (same agent and session, new MCP server); a pane left running keeps the old server.
**DoD (captured):** RED then GREEN per item (a v1 fixture with `at` loads under v2; a v2 file met by a v1 reader gives the new code; the fingerprint test fails on a field added without a bump, shown with a throwaway local edit you revert by file); `make check` exit 0 with the tail; ruff 0; scrub 0; `git diff --stat`; lead review of every file. Load rule for test_mesh_d121/d122 as before.

## Constraints
Read-only on `docs/decisions/`, `docs/tracker.md`, `docs/work-orders/`, `AGENTS.md`, design docs. No commits, no push. No worktree-destroying git commands. No secrets or absolute home paths in repo files. Self-report is not evidence. Worktrees and intermediate patches live under a durable path (for example `~/.cache/supervisor-mesh/worktrees`), never `/tmp` or a session scratchpad (adopt1 PF-020).
