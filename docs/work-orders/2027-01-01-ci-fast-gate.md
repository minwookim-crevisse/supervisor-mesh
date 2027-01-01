# Work order - the fast gate as a workflow check (DEC-0021, DEC-0024)

> Paths: `<repo>` = this repo. Absolute paths travel only in dispatch messages (DEC-0008).
> Common header: same as `docs/work-orders/2026-10-21-verification-skills.md`, EXCEPT write access as stated.
> Operating model: lead + in-process subagent worker + lead review (DEC-0016). No worker pane.
> Background: `docs/designs/merge-policy.md` (Gates; Forge facts and install order), `docs/reports/WO-0053-backend.md` (the fast tier and its shard runner).

## WO-0096 - fast gate on requests into `develop` and `main` (role: qa) - depends: WO-0053 (landed)
**Why:** the rule on `main` needs a check the agent account cannot post itself. A status an agent sets with its own token is a self-report; a workflow run is not. This is step 2 of the install order.
**Must:**
1. A workflow `.github/workflows/fast-gate.yml`: runs on `pull_request` into `develop` and `main` and on manual dispatch; one job; `permissions: contents: read`; no secrets; actions pinned by commit sha; a job timeout; newer runs of the same request cancel older ones.
2. It runs the fast gate the way `make check-fast` does (`scripts/audit.sh --fast`): tier count check, the fast tier in shards, schema fingerprint, doc and structure drift, lint, scrub.
3. No silent skip (P3). Find out whether `claude plugin validate . --strict` can run on a hosted runner without a login. If it can, install the CLI at a pinned version and run it. If it cannot, that phase prints `SKIPPED: plugin validate (<reason>)` and the last line reads `audit: PASS (skipped: plugin validate)`; the same form for lint when neither `ruff` nor `uvx` exists on a developer host. In the workflow lint is installed at a pinned version and is never skipped.
4. The fast tier on a clean hosted runner: say which tests assume something the runner lacks (the fakes for the pane tools, git identity, a home directory) by running the tier in a clean container or a fresh user-less environment locally as far as that can show it; fix only test setup, never a product file. What cannot be shown locally is listed as "to confirm on the first run".
5. Worker count for the runner's cores, and the wall time you expect there, with the CPU-seconds it rests on.
6. The check's name as the ruleset will require it, stated in the report.
**Write access (own worktree under the durable root, branch `wo-0096-ci-fast-gate` cut from `main` at fe4b1bc; commit there, no push):** `.github/workflows/fast-gate.yml`, `scripts/audit.sh`, `Makefile` if a target changes, test setup under `tests/` only where Must 4 needs it, a test for the skip wording, your report `docs/reports/WO-0096-qa.md`.
**DoD (captured):** `make check-fast` exit 0 on the branch with its output; the audit output in each of the three situations of Must 3 (CLI present, CLI absent, linter absent) produced by changing only PATH in a subshell; RED then GREEN for the skip-wording test; the workflow file checked by a linter for workflow files if one is available through `uvx`, otherwise by reading it against the documentation with the page named; scrub 0; `git log --oneline main..wo-0096-ci-fast-gate`. The first real run on the forge is not part of this order: it needs a pushed branch, which is the operator's approval in the Ship pane.

## Constraints
Read-only on `docs/decisions/`, `docs/tracker.md`, `docs/work-orders/`, `docs/conventions/`, design docs, `AGENTS.md`, `README.md`, `mesh/`, `skills/`, `agents/`, `templates/`. No push, no request opened on the forge, no call that changes repository settings. No worktree-destroying git commands. No secrets, session ids or absolute home paths in repo files. Self-report is not evidence.
