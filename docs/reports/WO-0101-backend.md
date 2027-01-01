# WO-0101 backend report: a ruling recorded when it is made (DEC-0025, unit F2)

- **Branch:** `wo-0101-ruling-record`, cut from `main` 72dbc7e, in its own worktree under the durable root. Not pushed.
- **Who did what:** the lead plus one fresh in-process worker (DEC-0016). The worker wrote the code and tests. The lead reviewed the diff, re-ran the byte-identical check and the rulings tests, and re-ran the gates.
- **Evidence:** `~/.local/state/supervisor-mesh-backend/WO-0101/`. Bare file names below are in that directory.
- **PM rulings:** in `pm-rulings.md`, from message WO-0101-q1-ruling-1. Must 1 of the order was amended there.

## Must 3: one set of rules (commit ccac329)
- **What moved:** the eval-case rules of `scripts/eval_rulings.py`, verbatim, into `mesh/rulings.py`:
  - the constants for categories, outcomes, deciders, required and optional fields, the length cap, the id and order patterns and the leak patterns;
  - `load`, `leaks`, `validate_record`, `validate`.
- **What stayed:** the script keeps only what needs a process or prints: `check_commits` (only `mesh/runner.py` may import subprocess inside `mesh/`), the metrics, the render and `main`. It imports the rules from `mesh.rulings` and re-exports them, so `tests/test_eval_rulings.py` runs unchanged.
- **Tests:** a test asserts that each rule name in the script is the module's own object, and that the script holds no second copy.
- **Byte-identical output:** `scripts/eval_rulings.py tests/evals/rulings.jsonl --check-commits` was captured by the lead at 72dbc7e before any change (`lead-eval-before.txt`, rc 0, sha256 4a042dc6…8aee8). The lead re-captured it:
  - after Must 3 (`lead-eval-after-m3.txt`);
  - at the final head (`lead-eval-final.txt`).
  
  Both are `cmp`-identical to the baseline. The worker's captures, including `--json`, match as well.

## Must 5: the ledger maps accept a file path (commit 2a8ca80)
- **The rule:** `mesh ledger convert --columns / --values / --defaults` take an argument as JSON text when its first non-blank character is `{`, and as a file path otherwise. Every map is an object, so nothing is read both ways, and JSON text keeps working. A file whose name starts with `{` is given as `./{...`.
- **Errors:** a path that is unreadable, a directory, not UTF-8 or not JSON is a usage error (exit 2), and nothing is written.
- **Tests:**
  - path and JSON text give the same report and the same CSV;
  - five usage errors are covered.

## Must 1: the record and the eval case are two shapes (commit 2d0edcd; PM ruling A, B)
`validate_record(r, profile=...)` and `validate(records, profile=...)` have two profiles:
- **`eval`:** today's rules, unchanged, and the default. The byte-identical proof above holds for it.
- **`record`:** the five curation fields (`clean`, `unclean_reason`, `clean_check`, `precedent`, `eval_priority`) must be absent, and `order` is optional. Every other rule is the same code.

A test shows that a record naming an order passes `eval` once the curation fields are added and nothing else is changed. Both the clean and the unclean variant pass.

**Fields of a record:**

| field | at decision time |
|---|---|
| id | `R-NNNN`, assigned under the lock |
| order | a work item, `DEC-NNNN` or `D<n>`, if given; otherwise absent |
| base_commit | given, else the project's git HEAD; no commit means the append is refused |
| question | given |
| options | given, or absent |
| lead_recommendation_full | the recommendation in full (at most 1200 characters) |
| lead_recommendation | a short form if given, else a copy of the full text |
| recommendation_source | who made the recommendation, as given |
| recommendation_outcome | given (unchanged, changed_detail, overturned); `no_recommendation` when there is none |
| ruling | {decision, by}; `by` is pm or operator, as given and not checked (caller-free-transitions rule 3) |
| category, reversible | given (no default) |
| source | `.mesh/rulings.jsonl (recorded at decision time)`, plus a locator if given |
| clean, unclean_reason, clean_check, precedent, eval_priority | absent; set only when a ruling is copied into an eval set. The record is never edited |

## Must 2: `mesh ruling record` (commit 0d77bbb)
- **Where it lives:** a CLI subcommand in `mesh/cli.py`, beside `graph` and `ledger`, with the logic in `rulings.append(mesh_dir, ...)`. It is CLI only, with no MCP tool (PM ruling D).
- **Exit codes:**
  - 0 prints the record written.
  - 1 prints the problems and writes nothing.
  - 2 means there is no initialised project or the lock is busy.
- **Writing the line:**
  - The append runs under `Store.locked()`.
  - It is one `O_APPEND` write followed by fsync, in ASCII JSON, so a line separator inside a string cannot split a record.
  - A torn last line gets a newline first.
- **Ids:** an id is 1 + the highest `R-NNNN` found in the raw text, so an edited or unreadable line still holds its id and ids are never reused. The append is refused past R-9999.
- **Refusals:**
  - a recommendation without a recommender or without an outcome, and the reverse;
  - `operating_model` with reversible yes;
  - no base commit;
  - anything the `record` profile rejects. An over-long recommendation is refused with the cap and the actual length, for example "lead_recommendation_full is 1201 characters (at most 1200)".
  
  A missing order never refuses (PM ruling C).
- **Captured run** (`must2/cli-run.txt`, a scratch git project):
  - one append through the command gives rc 0, with base_commit equal to HEAD;
  - the `record` profile finds no problems;
  - with `clean` and `eval_priority` added, `scripts/eval_rulings.py --check-commits` reports "valid: 1 records, every base_commit resolves", rc 0.
- **Concurrency:**
  - **Captured run:** 5 rounds of two processes started at the same instant. Every round gave rc 0,0, and the file ended with 11 lines and 11 distinct ids, with no problems.
  - **Test:** `test_two_processes_at_once_leave_two_valid_lines` holds the lock while both processes start and asserts that nothing is written meanwhile. After release it finds two lines, R-0001 and R-0002, both valid.
  - **Lead re-run:** the lead ran the rulings test module 10 times in a row, all OK (`lead-rulings-x10.txt`).

## Must 4: Ruling nodes in the export (commit f3fe5cb)
- **Nodes:** one node `Ruling:R-NNNN` per rulings line, carrying category, question, options, recommendation, recommended_by, ruling and decided_by. `order` is present only when the ruling names one (PM ruling D).
- **The ON relation** now allows Ruling → WorkItem besides Refusal → WorkItem.
- **Edges and misfits, by order** (PM ruling C):

| the ruling's order | ON edge | misfit |
|---|---|---|
| an existing work item | yes | none |
| `DEC-NNNN` or `D<n>` | no | none |
| anything else | no | `ruling_item_unknown` |
| absent | no | none |

- **Unreadable lines:** a line that cannot make a node, or that repeats an id, is counted under `ruling_line_unreadable`.
- **The `ruling_records_absent` misfit:** when `rulings.jsonl` exists, it is gone. When the file is missing, the output is exactly the WO-0098 output: the fixture export is `cmp`-identical before and after (`must4/f1-cmp.txt`).
- **Captured run** (`must4/export-run.txt`):
  - the F1 fixture plus four rulings appended through the CLI exports 4 Ruling nodes and one ON edge from a ruling;
  - `ruling_item_unknown` is 1, and `ruling_records_absent` is not listed;
  - `graph validate` gives rc 0.

## RED then GREEN
| Must | RED | GREEN |
|---|---|---|
| 3 | `must3/red.txt`, ImportError | `must3/green.txt` |
| 5 | `must5/red.txt`, rc 2 where 1 was expected | `must5/green.txt` |
| 1 | `must1/red.txt`, 7 errors | `must1/green.txt` |
| 2 | `must2/red.txt`, 11 errors | `must2/green.txt` |
| 4 | `must4/red.txt`, 4 failures | `must4/green.txt` |

## Import isolation
- **The module:** `mesh/rulings.py` loads none of projmux, pane, tmux, liveness, identity, pin and confirm. A subprocess `sys.modules` test asserts this, in the same style as `tests/test_mesh_graph.py`.
- **Open for the PM: the command process.** Must 2 says the command imports none of the seven modules.
  - Run through `mesh/cli.py`, the process still loads six of them (identity, liveness, pane, pin, projmux, tmux), through cli.py's existing top-level imports. `mesh graph export` from WO-0098 is in the same position.
  - This order did not change it, because it needs cli.py's imports made lazy, or a separate entry point such as `python3 -m mesh.rulings`.
  - Lead recommendation: accept the module-level guarantee, as for WO-0098, and take one small follow-up that makes cli.py import per subcommand. That follow-up would then cover `graph`, `ledger` and `ruling` with one test.

## Other notes
- Whether a project commits `.mesh/rulings.jsonl` or ignores it is not decided here. The shipped `.mesh/.gitignore` template was not touched.
- A ruling whose order has the work-item form but is not in the state file is recorded, following PM ruling C. It shows up only as the export misfit.

## Gates (lead, at head 4c27d8d)
- `python3 scripts/test_tier.py fast --shards`: rc 0. `tier fast: discovered 1093, ran 1093 across 8 shards, 87.3 s wall, 440.3 CPU-s`, at load1 4 before the start (`lead-gates.txt`).
- `uvx ruff check .`: rc 0. `bash scripts/scrub.sh`: 0 hits, rc 0.
- `make check` was not run, because it calls the claude CLI (order). The gate files were not touched.

## Commits (`git log --oneline main..wo-0101-ruling-record`, plus this report's commit)
```
4c27d8d test(rulings): build the home-path fixture at run time so the scrub gate passes (WO-0101)
f3fe5cb feat(graph): one Ruling node per rulings line, ON edge to its work item (WO-0101 Must 4)
0d77bbb feat(rulings): mesh ruling record appends one ruling under the state lock (WO-0101 Must 2)
2d0edcd feat(rulings): record and eval validator profiles (WO-0101 Must 1)
2a8ca80 feat(ledger): convert map options take JSON text or a file path (WO-0101 Must 5)
ccac329 refactor(rulings): eval-case rules move to mesh/rulings.py; eval_rulings.py applies them (WO-0101 Must 3)
```
