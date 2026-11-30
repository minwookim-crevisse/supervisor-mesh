# WO-0062: schema version discipline (adopt1 PF-019) (backend)

Verdict: **PASS, commit-ready** (lead-verified 2026-11-30, base 82e245e). Worker: one in-process subagent (DEC-0016). Nothing committed; commit and push are Ship's.

## PM rulings (WO-0062-a1)
- **Write set:** `mesh/engine.py` is added for the one `SchemaTooNew` raise only, plus a test that a `work_*` verb's error carries the restart text.
- **Code rename (accepted):** the refusal code is renamed `schema_too_new` → **`schema_newer_than_plugin`**. The init skill keeps the sentence that panes on a server older than 0.3.0 show `schema_too_new`.
- **Fingerprint scope (accepted):** the fingerprint covers the enum values the state file stores, as well as the fields.

## Spec-change note for the PM (refusal-code tables)
- The error code `schema_too_new` is now `schema_newer_than_plugin`. It means a `state.json` newer than this MCP server: reads continue, writes are refused, and the message names both schema versions and says to restart the pane.
- `SCHEMA_VERSION` is now 2. Version 1 migrates to 2 on read and is written as 2 on the next write.

## Change
1. **Version 2 and the migration** (`mesh/model.py`, `mesh/store.py`):
   - `SCHEMA_VERSION = 2`, with a comment on when it must be raised.
   - `MIGRATIONS = {1: _v1_to_v2}` and `migrate(raw, version)` run before the strict load. `_v1_to_v2` only renumbers, because version 1 (0.2.2) already held `Proposal.at`.
   - A version-1 file without `at` loads with `at = None`, which counts as expired (WO-0049).
   - A version with no migration step is still `state_corrupt`. A read never writes.
2. **Fingerprint** (`tests/test_mesh_schema_wo0062.py`):
   - The sha256 is over the canonical JSON of every dataclass field (name and type spelling, in order), found recursively from `Doc` through the type hints, plus the sorted values of every enum the model stores. That covers 26 types.
   - Pinned: `PINNED_SCHEMA_VERSION = 2`, `PINNED_FINGERPRINT = bea0bb88…3a54e7`. It is stable under `PYTHONHASHSEED` 1 and 2.
   - A second test checks `sorted(MIGRATIONS) == range(1, SCHEMA_VERSION)`.
   - The failure message tells the developer to raise `SCHEMA_VERSION`, add the migration and update the pin.
3. **`SchemaTooNew`** (`mesh/model.py`, `mesh/store.py`, `mesh/engine.py`, `mesh/hints.py`):
   - There is one constructor, `store.schema_too_new(found)`, used at all three raise sites: the non-strict read, `Txn.commit`, and `Engine._run`.
   - The message, for a version-3 file:

     > `state.json schema 3 is newer than this MCP server's schema 2 (it was written by a newer plugin; this server only reads it): restart this pane's Claude session (the MCP server keeps the version it started with), then retry: `/exit` in the pane, then `projmux agent resume uid:<agent uid>` from a shell; if this project's plugin itself is older, run `claude plugin update` first`

   - The hint is `hints.SCHEMA_RESTART`. Reads stay possible and writes are refused, as before.
4. **Update text** (`README.md` install step 3, `skills/init/SKILL.md` Preflight): after `claude plugin update`, restart EVERY pane, the PM and every lead: `/exit` in the pane, then `projmux agent resume uid:<agent uid>` from a shell. A pane left running keeps the old server.

`git diff --stat`: README.md 2, mesh/engine.py 5, mesh/hints.py 16, mesh/model.py 11, mesh/store.py 38, skills/init/SKILL.md 1. New: `tests/test_mesh_schema_wo0062.py` (16 tests). No existing test was edited: `test_mesh_store` refers to `SCHEMA_VERSION` by name.

## Evidence
| check | result | exit |
|---|---|---|
| RED, all items (worker log `~/.local/state/supervisor-mesh-qa/WO-0062/tdd-log.md`) | `Ran 15 tests`, `FAILED (failures=11, errors=1)`: `1 != 2`, no `MIGRATIONS`, `'schema_too_new' != 'schema_newer_than_plugin'`, README without `/exit` | 1 |
| GREEN, items 1-4 | `Ran 15 tests`, `OK` | 0 |
| fingerprint proof: throwaway `throwaway_proof: int = 0` on `Counters` | `FAILED (failures=1)`, digest `3eba20…` != pinned `bea0bb…`, with the bump message. Reverted by an edit; `cmp` with the pre-edit copy (kept under `~/.cache/supervisor-mesh/worktrees/`, since deleted) shows the files identical | 1 |
| RED, a1 (engine path) | `Ran 6 tests`, `FAILED (failures=2)`: `'schema 3' not found in 'state.json was written by a newer plugin…'` | 1 |
| GREEN, a1 | `Ran 16 tests`, `OK` | 0 |
| worker `make check` runs 1 and 2 | `Ran 862` / `Ran 863`, `OK`, `audit: PASS` | 0 / 0 |
| lead: `test_mesh_schema_wo0062` + `test_mesh_store` | `OK` | 0 |
| lead `make check` (load avg about 2-4; log `.../WO-0062/lead-make-check.log`) | `Ran 863 tests in 568.135s`, `OK`, `no doc drift`, `no structure drift`, `scrub: 0 hits`, `audit: PASS` | 0 |
| lead: `uvx ruff check .` | `All checks passed!` | 0 |
| lead: `scripts/scrub.sh` | `scrub: 0 hits` | 0 |

## Lead review (every file)
- **Raise sites:** no `SchemaTooNew(` is constructed outside `store.schema_too_new` (lead grep); the class definition is the only other match.
- **`engine.py`:** the import becomes `from .store import Store, schema_too_new`, and the unused `SchemaTooNew` import is removed (ruff F401).
- **Migration:** it is a pure dict step, and the strict load still runs after it, so an unknown field in a version-1 file is still corrupt (tested).
- **Upgrade effect:** the first 0.3.0 write makes the file version 2. From then on, a pane still on 0.2.x reads it non-strictly and refuses writes with the old `schema_too_new` text until it restarts. That is the intended mixed-version behaviour, and the README and init skill tell the operator to restart every pane.
- **Fixture:** the version-1 fixture of the live verifier (`.claude/skills/verify-supervisor-mesh/tests/test_mcp.py`) now loads through the migration, with no edit.

## Commit path list (WO-0062)
`mesh/model.py`, `mesh/store.py`, `mesh/engine.py`, `mesh/hints.py`, `README.md`, `skills/init/SKILL.md`, `tests/test_mesh_schema_wo0062.py`, `docs/reports/WO-0062-backend.md`.

Not part of this list, and not touched by backend: the PM's `docs/reports/fleet-findings.md`, `docs/tracker.md`, `docs/work-orders/*` and `docs/handoff.md`, and QA's `docs/reports/WO-0060-qa.md`.
