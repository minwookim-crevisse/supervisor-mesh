# Work orders - project view (0.3.0)

> Paths: `<repo>` = this repo. Absolute paths travel only in dispatch messages (DEC-0008).
> Common header: same as `docs/work-orders/2026-10-21-verification-skills.md`, EXCEPT write access as stated.
> Operating model: lead + in-process subagent worker + lead review (DEC-0016). No worker pane.
> Design: `docs/designs/project-view.md` (D135, Q1-Q5, Q9, U3, E4).

## WO-0044 - move `mesh_status` into `mesh/view.py` + `mesh/hints.py` (role: backend) - depends: WO-0043 PASS + WO-0042 commit (both met; base 5105b84, release 0.2.2)
**Read set:** `docs/designs/project-view.md`; spec row D135; `mesh/tools.py` (`mesh_status`), `mesh/identity.py` (`resolve`), `mesh/projmux.py` (`agents`, `live_members`), `mesh/status.py`, `mesh/init.py` (`NEXT`, `AMBIGUOUS`, `AUTHOR_HINT`), the seven test files that name `mesh_status`.
**Write access:** NEW `mesh/view.py`, NEW `mesh/hints.py`, `mesh/tools.py`, `mesh/identity.py`, `mesh/init.py`, NEW `tests/test_mesh_view.py`, your report `docs/reports/WO-0044-backend.md`. Existing tests stay UNCHANGED.
**Must:**
- Before any edit, capture `mesh_status` output at the base commit for a table of fixture states with a fixed clock and the existing projmux fakes: not initialized; no items; items in every phase; pending actions; stalls; overlaps; a role with 0, 1 and 2 live leads; projmux unavailable; caller PM, lead, unlabelled, outside projmux; `metrics` true and false. The captures are the expected values (literals in the test), never recomputed from the new code.
- One snapshot does all I/O; `project_view(snapshot) -> View` is pure (frozen dataclass); `mesh_status` renders it. `identity.resolve` accepts the already-fetched agents; its other callers keep their behavior.
- projmux `agents` is invoked once per `mesh_status`. When that one fetch fails, the output equals today's for the same failure (identity unknown, `projmux: unavailable`, `present: null`, no stalls).
- `hints.py` holds today's texts verbatim. Both Part B wordings stay as they are: unifying them changes output and belongs to WO-0045. No new keys, no new hints.
- Nothing from D127-D130, D137 or A9 in this order.
- Base is 5105b84: `identity.resolve` already carries the WO-0049 rework 2 reasons (`Resolved.reason`, the caller_not_pm `rule`); keep them byte-identical in every captured refusal.
**DoD (captured):** RED first (the one-fetch test fails at the base), then GREEN; byte-identical output for every captured state; `git diff --stat -- tests` shows only the new file; `make check` exit 0 with the tail; `ruff check .` exit 0; scrub 0 hits; the diff stat. Lead review of every file before reporting.
**Then:** qa runs E4 (the existing verify-supervisor-mesh scenarios) on the result; a separate order.

## Constraints
Read-only on `docs/decisions/`, `docs/tracker.md`, `docs/work-orders/`, `AGENTS.md`, `README.md`, design docs. No commits, no push. No worktree-destroying git commands. No secrets or absolute home paths in repo files. Self-report is not evidence.

## WO-0045 - project view step 2: new facts (role: backend) - depends: WO-0044 committed (08ed4ae, pushed)
**Read set:** `docs/designs/project-view.md` (Q3, Q5-Q13, R1-R3, tests U1-U5); `docs/designs/guided-onboarding.md` (D130 stage table); `docs/designs/session-continuity.md` (D127, D128, D129 and their tests); `docs/designs/pm-coordination.md` section D137; `docs/reports/2026-11-20-adoption-feedback.md` row A9; spec rows D135 and D137 in `docs/designs/mcp-server-spec.md`; `mesh/view.py`, `mesh/hints.py`, `mesh/tools.py`, `mesh/identity.py`, `mesh/init.py`, `mesh/projmux.py`, `mesh/metrics.py`, `skills/init/SKILL.md`, `skills/spawn-roles/SKILL.md`, `agents/pm-orchestrator.md`.
**Write access:** `mesh/view.py`, `mesh/hints.py`, `mesh/tools.py`, `mesh/identity.py`, `mesh/init.py`, `mesh/projmux.py`, `mesh/metrics.py`, `mesh/dispatch.py` (only to keep the D93 refusal reason on the pending action), `skills/init/SKILL.md`, `skills/spawn-roles/SKILL.md`, `skills/run/SKILL.md`, `agents/pm-orchestrator.md`, `templates/` files that init copies (only `docs/reference/README.md`), NEW `tests/test_mesh_view_wo0045.py`, existing tests ONLY where a test asserts the exact text this order changes (list each such edit in the report with the reason), your report `docs/reports/WO-0045-backend.md`.
**Must, one vertical slice at a time (RED captured, then GREEN):**
1. D130 stages: `mesh_status` gains `onboarding: {stage, next_hint}` from the stage table, derived from files and the R2 git fact only (no new state). Uninitialized → `stage == "scaffold"` (Q6). `/supervisor-mesh:init` on an initialized project resumes at the first unfinished stage and writes nothing until that stage's own apply. init scaffolds `docs/reference/README.md`. The MCP-tools-absent preflight says `/reload-plugins` first.
2. `next`: at most 3 entries, first = do now, each `{id, text, operator_only, command}` (Q11); every `operator_only` hint has a `command` starting with `/` (U2). Catalogue text in English (Q12). The Part B sentence occurs once in the source tree (unify the two wordings now).
3. Role list from `AGENTS.md` "Roles in this project" through ONE parser shared with spawn-roles (Q10/R1); no `[roles]` in config.
4. D127 `pm_session: {context, since_event, unused_events}` read-only; `Projmux.claude_session` is asked only when a pinned PM exists and is Running; a failure gives `context == "unknown"`, never a refusal (R3). `.mesh/` holds no raw session id. `mesh_metrics` gains `pm_context_resets`.
5. D128: the routine text in `agents/pm-orchestrator.md` ("On a fresh session"), naming exactly `python3 scripts/slack/slack_bridge.py watch` and no configurable watcher; the lead registration hint on a lead stall only when the latest dispatch refusal is the projmux readiness reason (U5; a transient refusal of another kind gives none).
6. A9 inside D128: when the pin points to a PM agent that is offline, the refusal and `next[0]` say resume first (`projmux agent resume uid:<pinned>`), re-pin second. The resume text must also say: resume only after the other PM pane is closed, because two agents on one Claude session were observed (2026-11-21); never suggest resuming while a live agent already runs that session.
7. D129: `mesh_status` shows the age of `docs/handoff.md`; the warning appears only when `context == "reset"` and the file is older than the first event under the current session, or missing.
8. D137: each `leads` row gains `uids` (`[]` none, `null` projmux unavailable); the view gains `pm: {uid, running}`; existing keys keep name and shape (Q3). No new projmux call.
**DoD (captured):** RED then GREEN per slice; every existing test still passes (any changed test listed with reason); `make check` exit 0 with the tail; `ruff check .` exit 0; scrub 0 hits; `git diff --stat`; lead review of every file before reporting. Machine load: if test_mesh_d121/d122 fail in a full run, re-run at lower load and report both (tracked as WO-0053).
**Then:** qa runs E1-E3 of `docs/designs/project-view.md` plus E4 (regression, which also covers WO-0044) in one live run; a separate order.
