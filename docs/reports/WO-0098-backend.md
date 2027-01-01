# WO-0098 backend report: a project's graph from its own records, and the rule ledger (DEC-0025)

- **Branch:** `wo-0098-project-graph`, cut from `main` fe4b1bc, in its own worktree under the durable root. Nothing pushed.
- **Operating model:** one lead and one fresh in-process worker (DEC-0016). The worker wrote all code and tests. The lead:
  - reviewed every changed file;
  - sent one rework item;
  - re-ran the real-data check and the gates.
- **Evidence:** `~/.local/state/supervisor-mesh-backend/WO-0098/`. Bare file names below are in that directory.
- **Privacy:** the adopting project's records were copied there and read only there. This report gives counts and defect kinds only, as the order requires.

## Unit F1: exporter and validator (commits 0ed3cc3, 8027c36)
**Module:** `mesh/graph.py`.
- **Export:** `export(mesh_dir, out_dir)` reads `state.json` through `Store.read()`, the real codec including the v1 to v2 migration, with no write. It also reads `refusals.jsonl` line by line and counts the directories under `runs/`. It writes `<out_dir>/knowledge/nodes.jsonl` and `edges.jsonl`.
- **Validate:** `validate(knowledge_dir)` returns every problem it finds. An empty list means the graph is valid.

| class | id | from |
|---|---|---|
| WorkItem | `WorkItem:<item id>` | one item of the state file |
| Run | `Run:<item id>/<attempt id>` | one evidence record on an attempt (verification or merged kind) |
| Refusal | `Refusal:<line number>` | one line of the refusal log (append-only, so line numbers are stable) |
| Rule | `Rule:<refusal code>` | one per refusal code seen |

**Relations:**

| relation | from | to |
|---|---|---|
| VERIFIES | Run | WorkItem |
| DEPENDS_ON | WorkItem | WorkItem |
| FIRED | Refusal | Rule |
| ON | Refusal | WorkItem |

**Output format:** one JSON object per line, with sorted keys. Nodes are sorted by id and edges by (from, rel, to).

**The validator checks:**
- the exact attribute set and the JSON types per class;
- id = `<class>:<key>`, and the Run result is pass or fail;
- no duplicate id and no duplicate edge;
- every relation is known, with no dangling end and the right class at each end;
- the sort order.

**Import isolation:** `mesh.graph` imports only `layers`, `model` and `store`. `tests/test_mesh_graph.py` imports it in a subprocess and asserts that no module named projmux, pane, tmux, liveness, identity, pin or confirm is loaded.

**CLI entry:** `mesh/cli.py`, as `mesh graph export --mesh-dir DIR --out DIR` and `mesh graph validate DIR`.
- These are hand-added subcommands beside `event` and `liveness`, not `tools.REGISTRY` entries.
- Registry tools are MCP tools. They act on the live project store with a caller identity and refusals. These commands are offline and read-only, take explicit paths, and work on copies.
- Adding them to the registry would also have meant editing `mesh/tools.py`, which is read-only for this order.
- **Exit codes:** 0 ok, 1 invalid, 2 unusable input. An output path inside the input counts as unusable input.

**Lead rework R1 (commit 8027c36):**
- **Defect:** `export --out X` wrote to `X/knowledge/`, but `validate X` read `X/` and failed with "nodes.jsonl: missing". The docstring and the help text also disagreed.
- **Fix:** `validate DIR` now takes the same DIR as `--out`.
- **Test:** a new CLI test runs export and then validate on the same directory. It is RED at ca13137 (`r1/red.txt`) and GREEN after (`r1/green.txt`).

### Misfits (the design's classes against the records, exported as they are, not bent)
| kind | count on the copy | meaning |
|---|---|---|
| run_logs_unlinked | 131 | Run log directories. The evidence record holds no run id, so no directory can be linked to a Run node. |
| failed_verifications_as_refusals | 18 | A failed verification leaves no evidence record, only a `verification_failed` refusal (exported as a Refusal) and a log directory. |
| rule_attributes_absent | 16 | A Rule built from a refusal code carries only the code. Mechanism, location, harness class and the ledger columns are not in the records. |
| ruling_records_absent | 0 | There is no source for Ruling nodes until unit F2. |
| depends_on_non_item, refusal_item_unknown, refusal_line_unreadable, override_evidence, legacy_rows_not_exported | 0 each | Handled and tested on fixtures; none occur in the copy. |

### F1 on the copy (`f1/realdata-2.txt`, verbatim commands)
The source counts were taken with jq, python and find on the copy, independently of the exporter. The lead repeated them with a separate python count (`lead-export.txt`).

| class | source count, and how it was counted | nodes |
|---|---|---|
| WorkItem | 143: the entries of `items` in the state file | 143 |
| Run | 108: attempts that carry an evidence record whose kind is not override | 108 |
| Refusal | 82: refusal-log lines that are JSON objects with a code | 82 |
| Rule | 16: distinct codes in the refusal log | 16 |

- **Edges:** DEPENDS_ON 97 (the source holds 97 depends entries), ON 69 (69 refusals name an item), FIRED 82, VERIFIES 108.
- **Validator:** `{"ok": true, "errors": []}`, rc 0. The lead re-ran it at head 8027c36 on a fresh output directory: also rc 0.
- **Byte-identical runs:** the worker's out1, out2 and out3 and the lead's lead-out2 are byte-identical (`cmp` rc 0, equal sha256).
- **Copies unchanged:** `sha256sum -c` over the 144 copied files gives rc 0, and no new file appeared in the copy.
- **Open for the PM: what a Run node counts.** The design's "131 verify runs" counts log directories. The DoD compares Run nodes with source records, and those are the 108 evidence records.
  - 108 records plus 18 failed verifications = 126, which matches the 126 directories with a single log.
  - The other 5 directories have a different layout. They are possibly repro or precheck runs; this is not verified.
  - We recommend Run = evidence record. Log directories as nodes would need their own class, because they carry no item, commit or result.

## Unit F4: rule ledger (commit ca13137)
**Module:** `mesh/ledger.py`.
- **CLI:** `mesh ledger validate FILE [--previous FILE]` and `mesh ledger convert --from MD --to CSV --columns JSON [--values JSON]`.
- **Format: CSV** (RFC 4180, UTF-8). The header is exactly `id, statement, kind, enforced_at, on_violation, grounded_in, case, status, class, review_trigger`. The list cell `enforced_at` separates values with `;`.
- **Why CSV:** a person reads it as a table in a spreadsheet, in a code host's file view or with `column -t`. The stdlib `csv` module quotes commas, pipes and quotes in a statement without loss. A markdown table would need hand-written pipe escaping to be parsed back.

**Validator:**
- The header must be exact.
- These cells must not be empty: id, statement, kind, enforced_at, grounded_in, status. So a row with no `grounded_in` or no `enforced_at` fails.
- Values must be in the section-11 sets.
- Ids must match `BR-<area>-<n>` and be unique.
- With `--previous`, a deleted id fails, and so does a removed id that comes back.
- `procedure` passes and is counted in the summary line `ledger: N rows, P procedure, R removed, E errors`.

**Converter:**
- The column map (source header to ledger column) is an argument. So is an optional value map (column to {source value: ledger value}).
- A value with no mapping is kept verbatim and then validated, never guessed.
- Every row of every table counts. Each rejected row is listed with its line number and its defect kinds; none is dropped.

### F4 on the copy of the adopting project's ledger (`f4/realdata.txt`, `f4/convert.json`)
- **Totals:** 116 rows, 3 converted and 113 rejected. The lead checked the total independently: 144 table lines − 14 header lines − 14 separator lines = 116.
- **The converted file validates:** `ledger: 3 rows, 0 procedure, 0 removed, 0 errors`, rc 0.
- **Defects** (a row can have more than one):

| defect | rows |
|---|---|
| not_allowed:status | 106 |
| not_allowed:enforced_at | 34 |
| missing:kind | 6 |
| missing:enforced_at | 6 |
| missing:status | 6 |

- **Rejected rows by defect set:**
  - status only: 73
  - enforced_at and status: 33
  - a three-column table lacking kind, enforced_at and status: 6
  - enforced_at only: 1
- One source column, the "when needed" column, has no ledger column and is reported as unmapped.

**Open for the PM:**
1. **Status values.** The source's current-state column mostly holds release tags or "existing" rather than proposed, confirmed or removed. Only the unambiguous "confirmed" word was mapped, so status dominates the rejections. This is left for a ruling or for the interview, not guessed.
2. **Enforcement values.**
   - The worker mapped the source words for "action" to `action_check` and "DB" to `store`, as a judgment; this needs confirming.
   - Two source words were left unmapped: a generic "check", which could mean test or gate, and "generator", which has no allowed value.
3. **The `case` column.** No source row has one, and the validator treats `case` as optional. Section 11 gives it a value (`judgment_only` when there is no case). Should it be required?

The PM answered all three in R2 below; the numbers above are the first run, before R2.

## Rework R2: PM rulings on the ledger (commit 54537c2)
**Rulings** (message WO-0098-r2-1, recorded in `pm-rulings-r2.md`):
- F1 is accepted as is.
- A Run node stays one evidence record, and `run_logs_unlinked` stays a reported misfit.
- The ledger schema was wrong, not the mapping: one status column mixed the decision with whether the rule is actually enforced.
- mesh ships no value map for any project; the maps stay caller arguments.
- `case` is optional.

**Changes:**
- **`status`** now allows proposed, accepted or removed.
- **`enforcement_state`** is a new required column, placed right after `status`, allowing planned, claimed or confirmed:
  - claimed: recorded as built, not seen;
  - confirmed: seen in code or in a check.
- **`case`** may be empty, `judgment_only` or free text. Rows without a case are counted and never fail. The summary line is now `ledger: N rows, P procedure, C no case, R removed, E errors`.
- **Defaults:** `convert(..., defaults=)` and `--defaults JSON` take a caller map from ledger column to a constant. A default fills a cell only when it is still empty after the column and value maps. A malformed defaults map is a usage error (exit 2).
- **Lists:** every member of an `enforced_at` list is mapped. When two source members map to the same value, that value is written once, in source order. This happened in 7 cells on the copy. The validator still rejects a value repeated inside a cell.
- **RED then GREEN:** `r2/red.txt` is rc 1, with the new column missing; `r2/green.txt` is rc 0.

**Real-data rerun** (`r2/realdata.txt`, verbatim commands). The maps exist only in the evidence directory: `r2/columns.json`, `r2/values.json`, `r2/defaults.json`.
- **`enforcement_state`** comes from the source's current-state column, which has 9 distinct values over the 110 rows that have it:
  - a release tag → planned: 66 rows;
  - "existing", with or without a note → claimed: 36 rows;
  - the confirmed word → confirmed: 4 rows.
- **Left unmapped as unclear, so those rows are rejected:**
  - 3 cells that combine two states (existing or confirmed, plus a release tag);
  - 1 cell holding only a month.
- **`status`:** the constant default `accepted`, because no table row marks a rule as removed.
- **`enforced_at`:** mapped by the PM's list.

| | count |
|---|---|
| total rows | 116 |
| converted | 106 |
| rejected | 10 |
| rejected: the three-column table (missing kind, enforced_at, enforcement_state) | 6 |
| rejected: not_allowed:enforcement_state (the 4 unclear cells above) | 4 |
| procedure rows in the converted ledger | 10 |
| rows with no case | 106 |
| enforcement_state planned / claimed / confirmed | 66 / 36 / 4 |
| status accepted | 106 |

- **The converted ledger validates:** `ledger: 106 rows, 10 procedure, 106 no case, 0 removed, 0 errors`, rc 0.
- **The lead re-ran the conversion** at 54537c2 with the same maps. The output is byte-identical to the worker's, and the totals and defects are the same (`lead-r2/`).
- **Copies unchanged:** `sha256sum -c` over the copies gives rc 0.
- **Against the PM's prediction:** the PM predicted 110 converted and 6 rejected. The difference is exactly the 4 unclear cells. They were not tuned toward the prediction.

**Open for the PM:**
1. **The 4 unclear state cells:** how to map the mixed cells and the month-only cell.
2. **Repeated list members:** is writing a repeated mapped member once acceptable?

## Lead review
- **Files:** every file in `git diff main` was read: `mesh/graph.py`, `mesh/ledger.py`, the CLI additions in `mesh/cli.py`, and both test files. No other existing `mesh/` module changed.
- **Privacy scan over the whole branch diff:**
  - 0 characters in the adopting project's script;
  - 0 of its 16 rule-area codes;
  - 0 words of 7 or more characters from its item records;
  - no project name and no path.
  
  One fixture area code that also occurs in the adopter's ids was renamed by the worker before the F4 commit.
- **RED before GREEN for each unit:** `f1/red.txt` and `f4/red.txt` (rc 1, module missing), `f1/green.txt` and `f4/green.txt`, and `r1/red.txt` / `r1/green.txt` for the rework.
- **Privacy scan repeated at 54537c2:**
  - 0 characters in the adopting project's script;
  - 0 rule-area codes;
  - 0 of the source keys from the caller's column and value maps appear in the diff.

## Gates (lead)
- At head 54537c2 (R2): `python3 scripts/test_tier.py fast --shards` rc 0. `tier fast: discovered 1056, ran 1056 across 8 shards, 113.3 s wall, 602.4 CPU-s` at load1 7 before the start (`lead-r2/fast-shards.txt`). `uvx ruff check .` rc 0, `bash scripts/scrub.sh` 0 hits.
- At head 8027c36 (before R2):
- `python3 scripts/test_tier.py fast --shards`: rc 0. `tier fast: discovered 1051, ran 1051 across 8 shards, 94.1 s wall, 481.2 CPU-s` at load1 9 (`lead-fast-shards.txt`). The 42 new tests (test_mesh_graph, test_mesh_ledger) are all fast tier.
- `uvx ruff check .`: All checks passed, rc 0.
- `bash scripts/scrub.sh`: 0 hits, rc 0.
- `make check` was not run, because it calls the claude CLI (order).

## Commits (`git log --oneline main..wo-0098-project-graph`, plus this report's commit)
```
54537c2 feat(ledger): status split into decision and enforcement_state; case optional and counted (WO-0098 R2)
d8cae2c docs: WO-0098 backend report - project graph exporter and rule ledger, real-data counts, open rulings
8027c36 fix(graph): mesh graph validate takes the directory export wrote to (WO-0098 R1)
ca13137 feat(ledger): the rule ledger as data, its validator and a markdown converter (WO-0098 F4)
0ed3cc3 feat(graph): export a project's graph from its own records, with a validator (WO-0098 F1)
```
