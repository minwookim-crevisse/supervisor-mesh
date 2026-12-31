# Work order - eval set: the lead's recommendation as it was written (WO-0090 part)

> Paths: `<repo>` = this repo. Absolute paths travel only in dispatch messages (DEC-0008).
> Common header: same as `docs/work-orders/2026-10-21-verification-skills.md`, EXCEPT write access as stated.
> Operating model: lead + in-process subagent worker + lead review (DEC-0016). No worker pane.
> Background: `docs/reports/WO-0087-qa.md` on branch `prototype/escalation` (suggestions 1 and 2); `docs/conventions/principles.md` (P7 and the Reviews table).

## WO-0091 - record each recommendation in full, and mark the contested ones (role: qa) - depends: none
**Why:** the 41 cases with a recommendation hold a one-line paraphrase (median 57 characters), and R-0008 holds a placeholder because the report did not quote the lead. A reviewer cannot judge a recommendation from one line, so WO-0087 could not test its second stage fairly. The leads' original messages still exist in the recorded coordination messages.
**Must:**
1. For each of the 41 cases, add `lead_recommendation_full`: the lead's recommendation and its stated reason as written at the time, taken from the recorded coordination message or the report section it came from, cut to at most 1200 characters, redacted (no home paths, session ids, agent uids, people's names). Add `recommendation_source` (a message ref such as `WO-0045-fyi1`, or a report path and section). Keep the existing one-line `lead_recommendation`.
2. Where the original cannot be found, set `recommendation_recorded: false` and say where you looked. Do not reconstruct it from the ruling.
3. Extraction rule for message records: use a script that reads a transcript file and emits ONLY the payload of coordination messages whose message ref is on your list and whose source is a lead. It must never print any other line of the file (the same file holds the operator's own conversation). Keep the script and the list in the evidence; the repo gets only the redacted text.
4. Leak check per case: `lead_recommendation_full` must not contain the ruling's changed part. For the 4 changed cases confirm by reading that the text is the lead's proposal, not the corrected rule.
5. Add `contested` (true or false) for the 24 cases WO-0087 reviewed: true when at least 2 of 3 reviewers flagged the case and cited a line of the exported tree. Source: the WO-0087 evidence. This records "an independent review objected with a reason", which is not the same as "the ruling changed".
6. Validator and README: a case whose `recommendation_outcome` is not `no_recommendation` needs either `lead_recommendation_full` or `recommendation_recorded: false`; RED first (the current file fails the new rule), then GREEN. Extend the record-only metrics with the count of recorded-in-full and of contested cases.
**Write access (your own worktree under the durable root, branch `wo-0091-eval-recommendations` cut from `main` at 09ae86a; commit there, no push):** `tests/evals/rulings.jsonl`, `tests/evals/README.md`, `scripts/eval_rulings.py`, `tests/test_eval_rulings.py`, your report `docs/reports/WO-0091-qa.md`.
**DoD (captured):** validator exit 0 with the new counts; unit test RED then GREEN; a table of the 41 cases: source found or not, length, contested; scrub 0; `git log --oneline main..wo-0091-eval-recommendations`. `make check`: run it only if the 1-minute load is under 8; otherwise report "not run" with the load, and the gate is the validator, the eval unit test, scrub and the drift checks.

## Constraints
Read-only on `docs/decisions/`, `docs/tracker.md`, `docs/work-orders/`, `docs/conventions/`, `AGENTS.md`, `README.md`, design docs, `mesh/`, `skills/`, `agents/`, `templates/`. No push. No worktree-destroying git commands. Nothing from the operator's own conversation leaves the transcript file. No secrets, session ids or absolute home paths in repo files. Self-report is not evidence.
