# Work order - prototype: who decides, by procedure instead of by asking (DEC-0020)

> Paths: `<repo>` = this repo. Absolute paths travel only in dispatch messages (DEC-0008).
> Common header: same as `docs/work-orders/2026-10-21-verification-skills.md`, EXCEPT write access as stated.
> Operating model: lead + in-process subagent worker + lead review (DEC-0016). No worker pane.
> Background: `docs/conventions/principles.md` (P7), `docs/designs/knowledge-graph.md`, `docs/designs/harness-inventory.md` (Outside check).

## WO-0087 - throwaway prototype of a two-stage escalation procedure (role: qa) - depends: WO-0085 committed (the eval set on main)
**Question the prototype answers:** when a lead has a recommendation, can a fixed procedure decide whether it stands or goes up, catching the rulings that changed a recommendation without sending most of the others up? It is a prototype: the result decides whether to write a spec, nothing ships from it.
**What is known (PM backtest, 2026-12-31, records only):** of the 41 cases with a recorded recommendation, 37 stood, 3 changed in detail, 1 was overturned. Stage 1 alone (go up when `reversible` is false or the category is security_boundary, stored_format, interface_contract or operating_model) keeps 32 at the lead and sends 9 up, and it passes 3 of the 4 changed ones (R-0008, R-0037, R-0041; it catches R-0039).
**Must:**
1. Stage 1 as a script over `tests/evals/rulings.jsonl`: the rule above, reproduced exactly (32 / 9, and the four changed cases as listed) before anything else.
2. Stage 2 questions, written BEFORE any run and without sight of the answers: a fresh subagent that is given only `docs/conventions/principles.md` and the category definitions (NOT the eval set, the reports, or this order's list of changed cases) writes at most 6 typed yes/no questions that a reviewer can answer from a recommendation and a source tree, each tied to one principle. Freeze them with a sha256 in the evidence before the first run. You may reject a question only for being unanswerable, not for its expected effect.
3. Stage 2 run: for each case stage 1 keeps at the lead, a fresh subagent that did not write the recommendation gets the question, the options, the lead's recommendation and a `git archive <base_commit>` export with no `.git` (as in WO-0080), and answers the frozen questions with one line of reason each. Any yes sends the case up. Two trials per case on the session model; one more trial on a second model (sonnet). Cap 100 runs; stop on a usage limit and report what ran.
4. Report, per condition (stage 1 only; stage 1 + 2 per trial; majority of trials): how many of the 4 changed cases go up, how many of the 37 unchanged go up, round trips left, agreement between trials and between models, tokens and wall time per case. State plainly that 4 positive cases cannot support a rate, and name which question caught which case and why.
5. Leakage and overfit notes: any case whose exported tree already holds the answer is excluded and listed; say whether a question reads as written for one known case.
**Write access:** a prototype branch `prototype/escalation` in your own worktree under the durable root, cut from the commit that holds the eval set: `prototype/escalation/` (scripts, the frozen questions) and your report `docs/reports/WO-0087-qa.md`. Evidence under `~/.local/state/supervisor-mesh-qa/WO-0087/`. Nothing in `mesh/`, `skills/`, `agents/`, `templates/`. No change to the eval set.
**DoD (captured):** stage 1 numbers reproduced; the frozen questions and their hash dated before the first run; the per-case table outside the repo; the summary tables; `git log --oneline main..prototype/escalation`; scrub 0 on the report.

## Constraints
Read-only on `docs/decisions/`, `docs/tracker.md`, `docs/work-orders/`, `docs/conventions/`, `AGENTS.md`, `README.md`, design docs. No push. No worktree-destroying git commands. No secrets, session ids or absolute home paths in repo files. Self-report is not evidence.
