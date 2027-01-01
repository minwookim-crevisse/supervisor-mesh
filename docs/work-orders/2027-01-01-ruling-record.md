# Work order - a ruling recorded when it is made (DEC-0025, unit F2)

> Paths: `<repo>` = this repo. Absolute paths travel only in dispatch messages (DEC-0008).
> Common header: same as `docs/work-orders/2026-10-21-verification-skills.md`, EXCEPT write access as stated.
> Operating model: lead + in-process subagent worker + lead review (DEC-0016). No worker pane.
> Background: `docs/designs/mesh-on-orca.md` sections 10 and 11; `tests/evals/README.md` (the fields of an eval case); `docs/designs/knowledge-graph.md` (Project-side classes: Ruling).

## WO-0101 - ruling record (role: backend) - depends: WO-0098 (landed)
**Why:** this repo's 182 eval cases were dug out of reports and transcripts after the fact, and 15 of the 41 recommendations could not be recovered. A project should get the record at the moment of the decision, for free. The interview (WO-0099) and the promotion query (F3) both stand on it.
**Must:**
1. A project-side file `rulings.jsonl` under the `.mesh` directory, one ruling per line, in the field shape of `tests/evals/README.md` minus the curation fields. Amended 2027-01-01 (ruling on WO-0101-q1): a decision-time record and an eval case are two shapes. `clean`, `unclean_reason` and `eval_priority` are judged when a case is curated, so the record must not carry them, and `order` is optional in the record. The shared validator has two profiles, `record` and `eval`; a record that names an order passes the `eval` profile once the three curation fields are added and nothing else is changed (a test shows this). No placeholder value is written for a field nobody has judged.
2. A command that appends one ruling: question, options, the recommendation in full and who made it, the ruling, who decided, the category, the work item if any. Append-only, under the state lock, ids never reused. The decider and the recommender are recorded as given names (no identity check: `docs/designs/caller-free-transitions.md` rule 3). It imports none of the seven pane and authority modules.
3. A validator for that file that reuses the rules of `scripts/eval_rulings.py` instead of a second copy of them. If sharing needs that script's rules moved into a module, move them and keep the script's output for `tests/evals/rulings.jsonl` byte-identical (captured before and after).
4. The exporter of WO-0098 writes one Ruling node per line and an ON edge to its work item; the `ruling_records_absent` misfit goes away when the file exists.
5. `mesh ledger convert`: `--columns`, `--values` and `--defaults` also accept a file path. JSON text keeps working.
**Write access (own worktree under the durable root, branch `wo-0101-ruling-record` cut from `main` at 72dbc7e; commit there, no push):** new or changed modules under `mesh/` for the above (`mesh/graph.py`, `mesh/ledger.py`, `mesh/cli.py`, a new module for rulings), `scripts/eval_rulings.py` only for Must 3, tests under `tests/`, your report `docs/reports/WO-0101-backend.md`.
**DoD (captured):** RED then GREEN per Must; a ruling appended through the command passes `scripts/eval_rulings.py` rules unchanged; `scripts/eval_rulings.py tests/evals/rulings.jsonl --check-commits` output byte-identical before and after; two appends from two processes at once leave two valid lines (the lock holds); export on a fixture with rulings shows the Ruling nodes and no misfit; `python3 scripts/test_tier.py fast --shards` exit 0 with its tail; scrub 0; `git log --oneline main..wo-0101-ruling-record`.

## Constraints
Read-only on `docs/decisions/`, `docs/tracker.md`, `docs/work-orders/`, `docs/conventions/`, design docs, `AGENTS.md`, `README.md`, `skills/`, `agents/`, `templates/`, `tests/evals/rulings.jsonl`, and on every existing module under `mesh/` not named above. `scripts/audit.sh`, `scripts/test_tier.py`, `Makefile` and `.github/workflows/` are the gate: do not touch them. No push. No worktree-destroying git commands. No secrets, session ids or absolute home paths in repo files. Self-report is not evidence.
