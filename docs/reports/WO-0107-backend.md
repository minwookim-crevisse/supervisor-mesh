# WO-0107 - the core without the pane layer (phase 0, unit 0b) - backend lead report

- Order: `docs/work-orders/2027-01-02-core-seam.md`. PM ruling-1 accepted the shape and D-1/D-2, and set conditions 1-3.
- Branch: `wo-0107-core-seam`, cut from `main` at 759d090. Not pushed.
- Operating model (DEC-0016): fresh in-process worker subagents did the work (design, c1-c3, c4-c8, c9-c12 plus evidence, the Must 6 review). The lead reviewed every file and re-ran the gates.
- One worker stopped on a usage limit after c5 and was resumed after the reset.
- Evidence sits under the backend evidence root for WO-0107, outside the repo. File names are given below.

## 1. The host interface (the data shape, named before any code moved)

`mesh/host.py` is core and imports only `model`. It holds:
- the shared pure helpers from survey C3: `instant`, `CwdRule`, `cwd_matches` and `HostUnavailable`. `projmux.py` re-exports the same objects, and `ProjmuxUnavailable` subclasses `HostUnavailable` but keeps its code;
- the plain records `AgentFact`, `Delivery` and `Observation`. No projmux record type enters the core;
- one `Host` protocol with four capabilities, plus `panes: bool`:

| capability | members |
|---|---|
| who is calling | `resolver(root)`, which returns the caller callable; a production resolver also carries `.proven(store, tool)`. Also `live_session`, `popup()`, `check_handover(...)` and `apply_pin(...)` |
| which leads are present | `lead_facts(root)` and `observe(ctx, doc)`, which returns an `Observation` |
| deliver this order | `deliver(target, source, text, ref)`, which returns a `Delivery`, and `transient(reason)` |
| run this pane command | `pane_command(ctx, caller, args, ...)` |

- **`NullHost` / `NULL_HOST`:**
  - the caller is always `Caller.unknown()`;
  - the lead facts are `NO_FACTS`;
  - there is no popup, so a confirm is refused `confirm_failed`;
  - no pin is written;
  - `deliver` and `pane_command` raise today's missing-adapter error, which the unknown caller never reaches.
- **How the core receives the host:** the core takes it as an argument, `tools.Context.host` (default `NULL_HOST`), through `Context.for_project(root, env, clock, caller, host)`. No core module imports a host.
- **The adapter:** `mesh/host_projmux.py` holds `ProjmuxHost`, `PaneResolver` (the D108 ancestry and D109 pin proof, moved unchanged from `layers.proven_caller`), `caller_from_env`, `projmux_facts`, the hook body (`record_event`) and the three liveness command bodies. It is the only module outside the seven that imports them.
- **The entry points** are `mesh/mcp_server.py` and `mesh/cli.py`.
  - Each does `import mesh.host_projmux as host_projmux`. Only a `ModuleNotFoundError` named `mesh.host_projmux` selects `NULL_HOST`; any other import error still raises (D-4).
  - When the null host is selected, the entry point writes exactly one stderr line (`host.NULL_HOST_NOTICE`, PM condition 2).
  - Departure from the design: a `from mesh import host_projmux` with the file really deleted raises `ImportError`, not `ModuleNotFoundError`. The export run caught this, commit 1b1c19a fixed it, and the fix's tests run the entry point from a copy of `mesh/` with the file deleted.

## 2. Commits (`git log --oneline main..wo-0107-core-seam`, oldest first)

| sha | cut |
|---|---|
| 0983d7d | c1 neutral host helpers (survey C3) |
| f980507 | c2 view imports neither pin nor projmux (survey C2) |
| bd1924b | c3 host skeleton; Context takes the host (C5a) |
| bb9472b | c4 order delivery behind the host (C5b) |
| 46a093e | c5 lead facts and the prover behind the host (C5c) |
| 1557a8f | c6 the caller and its proof behind the host (C5d) |
| c84c1ac | c7 mesh_status pane reads behind `host.observe` (C5e) |
| 144be4f | c8 pane command, popup and pin behind the host (C5f) |
| 84f9cb6 | import order and an unused test import (ruff; found by the lead at c8) |
| 73c322f | c9 the hook and liveness bodies move to the adapter (survey C4) |
| 43d3bb9 | c9b the entry points choose the host, guarded (D-4) |
| 7dcc1b2 | c10 test_mesh_view loads without the pane layer (T1) |
| 6bafbe6 | c11 D116 tmux-target tests move to test_mesh_pane (T2) |
| 2405a25 | c12 D97 proposal test moves to test_mesh_pane (T3) |
| 1b1c19a | c9b fix: the guard catches the adapter file really absent |
| 2c1c060 | the d123 hook check reads the moved hook body |

- The fast tier exited 0 after every commit (`c<N>-fast.txt`).
- Every cut with a new seam has a RED run (`c<N>-red.txt`, rc 1) before its GREEN run.

How the survey's cuts were used:
- C2, C3 and T1-T3 were followed as written.
- C5 became the adapter, because a lazy import would still count as an edge.
- C4 was done by moving the cli bodies into the adapter.
- C1 was left out: liveness sits behind the adapter, so the cut was not needed.

## 3. DoD evidence

### The survey's import script on the branch head (unmodified script; `lead-final-imports.txt`, rc 0)
- **Core to the seven: 0 edges**, lazy edges included. The core is every module except the seven, `host_projmux`, `cli` and `mcp_server`.
- There are 28 non-seven modules. Exactly one reaches the seven directly: `host_projmux`, with 6 pairs (identity, liveness, pane, pin and projmux at line 19; projmux at 35; tmux at 37).
- `cli` and `mcp_server` reach the seven only via `host_projmux`.
- At baseline there were 17 core-to-seven pairs in cli, facts, layers (lazy), status, tools and view (`baseline-imports.txt`).

### The export with the seven and the adapter deleted
- **Modules** (`lead-export-modules.txt`, the lead's own run at 2c1c060): `python3 -c "import mesh.<m>"` exits 0 for **27 of 27** modules, cli and mcp_server included. At baseline 6 of 26 failed.
- **Load table** (`final-load-table.txt`; the baseline's method and classifier, export at 1b1c19a; the only later commit changes a lazy import inside a test):
  - Of the 44 files that existed at baseline, **38 load and 6 fail to import**: adapters, d122, d141, liveness, pane, pin. **This matches the prediction on record.** Each of the 6 imports a pane module, or the adapter, at module level.
  - The new `tests/test_mesh_host.py` also fails to import: line 14 imports projmux to test the C3 re-export. Counting it, 38 of 45 files load.
  - Against the survey's set: 34 of its 40 files load, against 13 of 40 at baseline, so 21 of its 27 import failures are recovered.
  - 19 loaded files fail in their bodies (tests that reach the adapter, a pane module or a CLI child process at run time). Each is listed in the table with its run counts and, where the classifier found one, the missing module.
- **Null host over MCP** (`lead-nullhost-stdout.txt` / `lead-nullhost-stderr.txt`, the lead's own run; the worker's is `final-nullhost-mcp.txt`):
  - The server exits 0 and writes one stderr line: `supervisor-mesh: no pane layer (the projmux adapter is absent): null host, reads answer and every write is refused`.
  - `tools/list` returns 11 tools.
  - `work_list` answers `{"ok":true,"items":[]}`.
  - `work_new` is refused with `reason: unknown_caller`, `rule: unknown_caller` and the message `the caller has no role label (D82): no verbs`. This is the existing refusal, with no new code.

### With everything present
- **Fast tier:** `python3 scripts/test_tier.py fast --shards`, rc 0, **1124**.
- **Slow tier:** rc 0, **59**. Both counts are from the lead's run, `lead-final-tiers.txt`.
- **Against main** (fast 1093, slow 59; `test-id-diff.txt`):
  - fast: 1093 + 31 new = 1124. The new tests are all in `tests/test_mesh_host.py`: 23 from c1-c8, 2 from c9, 6 from c9b.
  - slow: 59 = 59.
  - No test was deleted, no assertion was weakened, and no test changed tier.
- **Test moves** (`test-moves.txt`). The class source is byte-identical, and all four tests are fast before and after.

| from | to | count | class |
|---|---|---|---|
| tests/test_mesh_security_wo0023.py | tests/test_mesh_pane.py | 3 | D116TmuxTargetTests |
| tests/test_mesh_review_w5.py | tests/test_mesh_pane.py | 1 | D97ProposalApprovalNamesTheIdTests |

- **Fast-tier wall time, back to back on the same machine** (`timing.txt`): main 132.8 s for 1093 tests; branch 129.6 s for 1124 tests. Load average was 10-16, so the difference is noise.
- **Cost table:**
  - `scripts/test_costs.json` was not edited.
  - The per-file costs for test_mesh_pane (+4), test_mesh_security_wo0023 (-3) and test_mesh_review_w5 (-1) are now slightly off.
  - `test_mesh_host.py` uses `_default`.
- **Lint:** `ruff check .` (ruff 0.17.8, run offline through `uvx`) exits 0.
- **Scrub:** `bash scripts/scrub.sh` reports `scrub: 0 hits`, rc 0.
- **subprocess:** only `mesh/runner.py` imports it.

### D-2 evidence (`d2-grep.txt`)
- `grep -rn "Context(" mesh/` has 0 hits on both main and the branch.
- `Context` is built only by `cls(...)` inside `Context.for_project`. Its callers are `cli` and `mcp_server` (main: cli.py:322 and mcp_server.py:164).
- The only other construction is a `dataclasses.replace` copy in `layers.once_per_request`.

## 4. PM conditions

1. **Pin and popup are pass-throughs: holds.**
   - `ProjmuxHost.live_session` is `pmx.claude_session`.
   - `apply_pin` is `pin.apply`.
   - `check_handover` calls `pin.check_handover`, handing pin's token and text to the core's `prove`.
   - `popup()` is the pane lookup and `Tmux.popup` closure that was `tools._pm_popup`. It moved out of the core into the adapter.
   - `host.py` holds only the protocol signatures and the NullHost stubs.
   - Deleting the four methods in 0c touches `host.py` (the Protocol and NullHost), `host_projmux.py` and these call sites in `tools.py`: `Context.for_project`, `event_prover` (both `live_session`), `_pin_check`, `_pin` and `_confirm`.
   - Core code that was already on main stays where it was: `layers.confirm`, `layers.transcript_prover` and `layers.session_proof` each take a callable.
2. **One stderr line when the null host is selected: holds.** Nothing is written to stdout, state or status. D-1 holds too: without the adapter, `mesh event record` records nothing and exits 0, and `mesh liveness` exits 2, each after that one line.
3. **Behaviour that moved** (`moved-read-order.txt`). Every item is a read, and no test depends on the order.
   - **The named change:** `mesh_status` now reads the state document before the projmux agents fetch.
     - Before, in `mesh/tools.py` at 1557a8f: line 504 `agents = ctx.pmx.agents()`, then line 513 `doc = ctx.store.read().doc`.
     - After: `mesh/tools.py` `doc = ctx.store.read().doc`, then `obs = ctx.host.observe(ctx, doc)`, which runs `agents = self.pmx.agents()` in `host_projmux.py`.
   - Also moved:
     - The fallback `ctx.caller()` now runs after the doc read and the observation. It is used only when the context's caller is not the projmux pane caller.
     - The D143 liveness rows (config, `event_lines`, one `ctx.clock()`) and `liveness_units` (a stat) are now read inside `observe`, before the companions, launcher, events and stalls reads. Before, they were the last fields read.

## 5. Behaviour differences that exist only where the adapter is absent (accepted by the lead)

- **Direct Context (D-2):** a `Context` built without `for_project` gets the null host. It gets no transcript prover and writes no pin; before, it built a real `Projmux`. No module under `mesh/` does this (see the D-2 evidence above).
- **`_adapters`:** it now fails only without a root, so an unknown caller under the null host reaches its `unknown_caller` refusal.
  - Under the null host with an injected PM caller (a test-only path), `work_dispatch` records the pending dispatch action, then raises the same missing-adapter error.
  - `replay_dispatches` with no open sends returns `[]`, and `recover` calls it only when `host.panes`.
- **Proof check:** `layers.proven_caller` now keys on the resolver's `.proven`. A bare `identity.PaneCaller` would no longer be proven. None is built: every production resolver is a `PaneResolver`.
- **Under the null host:**
  - `liveness_units` is None rather than a stat;
  - `mesh_status` shows `"projmux": "unavailable"`, as a context without projmux does today.

## 6. Must 6 - the draft table in `docs/designs/caller-free-transitions.md` against the code (main 759d090)

This is a read-only review. The design was not edited. The full list is in `must6-table-review.md` in the evidence root. Of the 34 rows, 30 match.

**Contradicted:**
1. **Row #10, work-order delivery.** Mesh never delivers the order itself. It sends a pointer message (id, message-ref, path of the order file) via `projmux send` (mesh/dispatch.py:50-68, mesh/tools.py:739). The recorded hash is `text_sha256` of that pointer message, not the order file's contents (mesh/state.py:1021-1032, mesh/tools.py:681). An edit to the order file's body does not change it.
2. **Row #23, "the caller's name ... never a key".** The attempt records the projmux agent uid that identity resolves from the calling pane (mesh/state.py:1035-1042). The code already keys on it in two places:
   - the PM's `fail` liveness check (mesh/facts.py:65, 71-76; guard `lead_absent_or_dead`, mesh/state.py:1102);
   - the `parent_run_due` trigger (mesh/state.py:1346).
3. **doc:61 counts all 13 `not_in_table` refusals as identity rules.** That code is the single answer for any verb x actor x phase miss (mesh/state.py:379-401), so a right caller in the wrong phase gets it too. `caller_not_pm` is a tool-level code outside the table (mesh/model.py:407).
4. **Open 2 / #11, the stall limit.** "Delivered, never started" already exists as D102 `dispatch_unanswered` (mesh/status.py:143-146). It needs a live lead's projmux activity, and its default is 15 minutes (`stall_minutes`, mesh/model.py:853). 20 minutes is the D143 liveness default (mesh/model.py:874).
5. **`override`.** There is no operator caller kind: a PM caller maps to the `operator` actor (mesh/state.py:343-345), and the popup is asked only of a PM (mesh/tools.py:277-280).
6. **`submit`.** The descent check is skipped when the attempt recorded no base commit (mesh/state.py:936-937).

**Behaviour not in the code:**
- In the "today" column: none. All 23 behaviours exist, each with file:line in the review.
- In the proposal column, six things are not there yet:
  - `start` requiring a recorded order. No guard on the `start` row reads pending actions (mesh/state.py:178-181), so a lead can start a never-dispatched item.
  - dispatch recording the order file's hash;
  - the digest;
  - the release request listing unverified items;
  - "no class is reserved to a caller";
  - the #11 stall without a presence lookup.

## 7. Notes for the PM

- **Cost table:** `scripts/test_costs.json` entries for test_mesh_pane, test_mesh_security_wo0023, test_mesh_review_w5 and the new test_mesh_host would need a QA remeasure if the shard balance matters. The fast-tier wall time did not get worse.
- **d123 hook check:** after c9, `tests/test_mesh_d123.py`'s hook check inspected a 6-line wrapper, so it held trivially. Commit 2c1c060 points it at the moved body, `host_projmux.record_event`, with the assertions unchanged. A grep of every source-text check in `tests/` found no other check aimed at a moved function.
- **Out of scope, untouched:** the transition table's caller columns, the pin, the popup, the hook, and any config switch. No cut needed any of them.
