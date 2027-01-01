# Work order - a project's graph from its own records (DEC-0025)

> Paths: `<repo>` = this repo. Absolute paths travel only in dispatch messages (DEC-0008).
> Common header: same as `docs/work-orders/2026-10-21-verification-skills.md`, EXCEPT write access as stated.
> Operating model: lead + in-process subagent worker + lead review (DEC-0016). No worker pane.
> Background: `docs/designs/mesh-on-orca.md` sections 10 and 11; `docs/designs/knowledge-graph.md` sections Classes, Relations, Project-side classes, Storage and build.

## WO-0098 - exporter and rule ledger (role: backend)
**Why:** a project that has run on mesh already holds its history. Its first graph should be an export of that, and its rules should sit in one ledger a validator can read. Two units, each with its own check and its own commit.

**Unit F1 - exporter. Must:**
1. A new module that reads a project's state file, its verify-run records and its refusal log and writes `knowledge/nodes.jsonl` and `knowledge/edges.jsonl` under a directory the caller names: classes WorkItem, Run, Refusal, one Rule node per refusal code; relations VERIFIES, DEPENDS_ON, FIRED, ON. Stable ids, sorted output, the same input gives byte-identical output.
2. A validator: schema per class, no dangling edge, no duplicate id.
3. It only reads its input. It imports none of `projmux`, `pane`, `tmux`, `liveness`, `identity`, `pin`, `confirm` (a test asserts this by importing the module in a subprocess and checking the loaded module names).
4. A CLI entry for both. Say in the report which existing entry point you attached it to and why.
5. Where the design's classes do not fit the records, do not bend the data: export what is there and list the misfit.

**Unit F4 - rule ledger. Must:**
1. The ledger as data: the columns of section 11, one row per rule, in a file format you choose and justify (it has to be readable as a table by a person and parsed without a third-party library).
2. A validator: required columns, allowed values, unique ids never reused, a row with no `grounded_in` or no `enforced_at` fails, `procedure` passes and is counted in the summary line.
3. A converter from a markdown table ledger with a header row to that format, with a column map given as an argument. Rows that do not fit are listed with the defect, never dropped silently and never guessed.

**Real-data check (both units).** Copy the adopting project's records to your evidence directory and run there. Read the source paths from the dispatch message. Never write into that project, never run a git command in it that changes anything. No rule text, item title, name or path from that project goes into a repo file, a test or your report: counts and defect kinds only. Tests use fixtures you write.
**Write access (own worktree under the durable root, branch `wo-0098-project-graph` cut from `main` at fe4b1bc; commit there, no push):** the new module or modules under `mesh/`, the CLI entry, tests under `tests/`, your report `docs/reports/WO-0098-backend.md`.
**DoD (captured):** RED then GREEN per unit; F1 on the copy: validator exit 0, node counts per class equal to the counts of the source records (state the source counts and how you counted them), a second run byte-identical; F4 on the copy of that project's ledger: the count converted, the count rejected, the rejected rows by defect kind; `python3 scripts/test_tier.py fast --shards` exit 0 with its tail; scrub 0; `git log --oneline main..wo-0098-project-graph`.

## Constraints
Read-only on `docs/decisions/`, `docs/tracker.md`, `docs/work-orders/`, `docs/conventions/`, design docs, `AGENTS.md`, `README.md`, `skills/`, `agents/`, `templates/`, and on every existing module under `mesh/` except the CLI entry. No push. No worktree-destroying git commands. No secrets, session ids or absolute home paths in repo files. Self-report is not evidence.
