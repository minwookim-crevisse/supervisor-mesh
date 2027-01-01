# WO-0053 backend report: fast test tier and slow test tier (DEC-0021)

- Branch `wo-0053-fast-gate`, cut from `main` 7481dd7, in its own worktree under the durable root. No push.
- Operating model: lead plus one in-process worker (DEC-0016). The worker wrote the code. The lead reviewed every changed file and re-ran `make check`.
- Evidence directory: `~/.local/state/supervisor-mesh-qa/WO-0053/`. Bare file names below are in that directory.
- PM rulings Q1-Q3 and D110 are in `pm-rulings.md`.

## Correction to the order (PM ruling a1)
- The order read the 2016 `time.sleep` calls in the 2026-11-30 profile as real-time waits. They are not: they are Python's own polling inside `subprocess.Popen._wait`, that is, the test waiting for a child process to exit.
- The suite is slow because it starts real child processes. At the base, the tests start 2932 processes directly (table below), and each `mesh/cli.py` or `mcp_server.py` child starts more fakes on top of that.
- Removing every timer could therefore not bring the fast tier to 180 s when the tests run one after another.

| process the tests start | count at the base |
|---|---|
| projmux fake | 1215 |
| git | 999 |
| tmux fake | 325 |
| `python mesh/cli.py` | 206 |
| `python -c` | 62 |
| `mesh/confirm.py` helper | 35 |
| `mesh/mcp_server.py` | 27 |
| claude fake | 26 |

- The real timers are small in total:
  - the confirm helper waits: `HOLD_S` 1.5 s and `CODE_WAIT_S` 2 s;
  - the confirm poll: `CONFIRM_POLL_S` 0.05 s;
  - a few tests whose verdict is a real timeout;
  - three fixed sleeps in `test_mesh_d124`.
- These waits were already injectable at the base and needed no change: the pane render poll, the dispatch backoff and the slack clock.
- Details, with file and line for each wait, are in `base-timing.md`.

## What changed
| commit | change |
|---|---|
| c161612 | `tests/_helpers.py` gains the `slow(reason)` marker, for a method or a class. A class marker is inherited by subclasses, and an empty reason raises an error. It also adds `scripts/test_tier.py fast\|slow\|all [--count\|--list\|--files]`, which uses the same discovery as `unittest discover`, so fast + slow = all by construction. Makefile targets `check-fast`, `test-fast`, `test-slow`, `test-tiers`. |
| 428b366 | The confirm-helper tests (`test_mesh_d121`, `test_mesh_d122`, `test_mesh_d124`) are slow tier. Tight confirm timeouts become 30 s where the verdict is not a timeout; where the verdict is a timeout, the timeout keeps its short value. `test_mesh_d124`'s fixed 0.5 / 0.5 / 0.3 s sleeps become "wait for N polls of mesh's injected sleep". |
| 547f9f0 | Tests whose verdict is a real timeout are slow tier (adapters, verify, review_r1, review_w5). Their timeout values are unchanged. |
| b84b4d2 | Environment variables in `mesh/confirm.py` that could lengthen the confirm helper's waits. Dropped by PM ruling Q3 and reverted in b67df5a (no history rewrite). |
| b67df5a | Reverts b84b4d2 and removes its 2 tests. `git diff 7481dd7 -- mesh/` is now 0 lines. |
| fb89226 | Every test that shows the confirm popup is slow tier (PM ruling Q2): 16 tests. They were found by logging every `display-popup` call, with the running test id, over one full fast run (`popup-tests.txt`). |
| e7ee6de | A shard runner for the fast tier, and `scripts/test_costs.json`, a cost table of CPU-s per test file. `scripts/audit.sh` prints wall time and CPU-s for every phase. |
| b98c9ed | The `render_wait_s` config test runs its 1 s wait on a fake clock. |
| dc933fc | The D110 test with the 5 s citation limit is slow tier (PM ruling D110). |

### The shard runner and PM condition Q1
- **Condition 1, no test file changed for the runner:** holds.
- **Condition 2, deterministic by file:** each shard gets whole files. Files are sorted by their cost in `test_costs.json`, largest first, and each goes to the least-loaded shard.
- **Condition 3, no shared state:** each shard runs with its own fresh `TMPDIR` and `HOME`, removed afterwards.
- **Condition 4, counts:** the runner prints how many tests it discovered and how many the shards ran. It fails when the two differ, when a shard crashes, or when a shard runs zero tests. Each of these paths was exercised.
- **Condition 5, naming a failure:** a failure prints `shard K/N: FAILED <file> <test id>; re-run: scripts/test_tier.py fast --shard K/N`.
- **Condition 6, worker count:** the default is `min(cpu count, 8)`; `MESH_TEST_WORKERS` or `--workers N` overrides it.

### The two gate targets
- **`make check-fast` runs:**
  - plugin validate;
  - the tier check, fast + slow = discovered;
  - the fast tier in shards;
  - the schema fingerprint test;
  - doc and structure drift;
  - ruff, falling back to `uvx ruff`;
  - scrub.
- **It prints** how many tests the slow tier holds and names their files, so a green fast run is not read as full coverage.
- **`make check`** runs the same gates and adds the slow tier, run serially.
- **Lint fallback:** `ruff` is not on the PATH on this host, so lint was silently skipped by the old `make check`. The fallback to `uvx ruff` closes that gap.

## Counts
| | fast | slow | all |
|---|---|---|---|
| base 7481dd7 | — | — | 1032 |
| head dc933fc | 973 | 59 | 1032 |

No test was deleted and none is skipped. The 2 tests added with the env knobs left again with them.

**The slow tier: 59 tests in 12 files.** Every one carries a reason string (`scripts/test_tier.py slow --list`).
- **The real `mesh/confirm.py` helper process:**
  - d121: 15
  - d122: 8
  - d124: 11
- **The confirm popup through the fake tmux (16 tests):**
  - install: 5
  - pane: 1
  - pin: 2
  - security D109: 2
  - security D113: 6
- **A real timeout or a real leftover process:**
  - adapters: 1
  - verify: 2
  - review_r1: 4
  - review_w5: 1
- **The D110 same-transcript-entry test:** 1

## Timing
**Before** (base, files run one at a time, load1 15-70). Total 1195.9 s wall for 1032 tests. A second run took 1868.9 s wall and 1076 CPU-s. Top files:

| file | wall s | tests |
|---|---|---|
| test_mesh_d141 | 306.9 | 64 |
| test_mesh_security_wo0023 | 174.6 | 58 |
| test_mesh_d123 | 115.4 | 20 |
| test_mesh_d122 | 92.1 | 15 |
| test_mesh_view_wo0045 | 58.7 | 69 |
| test_mesh_review_r1 | 44.0 | 55 |

The full table is in `base-timing.md`.

**After** (head dc933fc, fast tier, 8 shards, 973 tests discovered and run in every row). Load1 was sampled every 10 s during each run.

| run | wall s | CPU-s | rc | load1 before → after | highest load1 during |
|---|---|---|---|---|---|
| budget | 91.9 | 476.7 | 0 | 1.17 → 9.77 | 12.18 |
| 1 | 101.5 | 531.1 | 0 | 9.95 → 14.62 | 20.25 |
| 2 | 93.8 | 493.3 | 0 | 14.62 → 13.09 | 16.84 |
| 3 | 87.9 | 467.4 | 0 | 13.09 → 11.63 | 17.12 |
| 4 | 93.8 | 486.1 | 0 | 11.63 → 10.00 | 13.86 |
| 5 | 100.4 | 529.4 | 0 | 10.00 → 9.70 | 15.44 |
| under load (16 busy loops) | 312.3 | 934.8 | 1 | 12.92 → 28.73 | 39.19 |
| `make check-fast` (whole gate) | 188.4 | 826.5 | 0 | 28.73 → 14.70 | — |

- **Budget, by the PM's rule: not verified.** The rule is that the 180 s budget counts only while load1 stays below 8. During the budget run load1 went from 1.17 up to 12.18, and at the start the host was otherwise idle. The added load is the run's own 8 shards. The run took 91.9 s wall, 476.7 CPU-s.
- **4-core estimate** (not measured): the fast tier needs about 470-530 CPU-s at low load. On 4 dedicated cores that is roughly 120-135 s wall. The floor is the longest single file, `test_mesh_security_wo0023`, at about 55-90 s.
- **Full `make check` by the lead at dc933fc's parent b98c9ed, load1 25-30:**
  - rc 0, `audit: PASS`, 635.0 s total, 1194.0 CPU-s;
  - fast tier 256.8 s, slow tier serial 358.6 s;
  - `tests: fast 974 + slow 58 = 1032, discovered 1032` (`lead-make-check.txt`).
  - dc933fc adds one marker line to one test and nothing else. That moves one test between tiers without changing the total, and `make check-fast` at dc933fc is rc 0.

## Flake proof
- **Five back-to-back runs:** at dc933fc all 5 ran 973 tests, rc 0.
- **Run under load:** rc 1. One test failed: `test_slack_regression_01.ShouldFixTests.test_r10_blank_optional_keys_use_defaults`, giving `[slack_bridge error] conversations.history: TimeoutError (transient; still polling)` where `[]` was expected. The likely cause is the bridge's real HTTP timeout against the fake server (`templates/slack/slack_bridge.py`, `timeout=TIMEOUT`). It had passed in every earlier run, including the two loaded runs at the previous heads. **Open for the PM:** mark it slow, or accept it as a flake that appears only under heavy load.
- **Earlier proof at b98c9ed:** 4 of 5 runs were green. Run 4 and both loaded runs failed on the D110 test alone, which is now slow tier. One loaded run also failed the `render_wait_s` config test, fixed in b98c9ed. Files: `fast-run*.txt`, `fast-run-loaded*.txt`.
- **Busy-loop cleanup:** the busy-loop PIDs are recorded (`quiet-loaded.pids.txt`). Only those PIDs were killed, and "still alive: 0" is logged.

## Lead review of the changed tests (weakened assertions)
I read every diff in `tests/`, `scripts/`, `Makefile` and `scripts/audit.sh`. No test was deleted, no assertion was removed and no test is skipped.

| change | verdict |
|---|---|
| Confirm timeouts of 1-3 s become 30 s where the verdict is `tampered`, `second_writer`, `popup_gone`, `no_answer` or `unavailable` | Same claim. Each verdict is distinct from a timeout, so a regression into waiting would still fail. |
| d121 `RefusedAsBefore` keeps `assertLess(elapsed, 5)` with a 30 s timeout | Stronger. It now proves mesh does not wait out the timeout, which a 1 s timeout could not prove. |
| d124: the "returns at once" check `assertLess(elapsed, T)`, with T raised from 3 to 30 | Same claim relative to T: mesh returns before the timeout. The absolute bound is looser. |
| d121: the helper argv assertion `"8"` becomes `str(GENEROUS_S)` | Same claim. The test now passes a different timeout, and the assertion follows it. |
| d124: fixed sleeps become poll counts | Same claim, and deterministic: "10 mesh polls" is now counted, not assumed from 0.5 s. |
| Verdicts that are a timeout: d122 `timeout_s=1`; D113 "never", whose config is set back to 2 s | Unchanged. |
| pane `render_wait_s`: fake clock, both poll bounds kept | Stronger. It adds `clock.t >= 1.0`, which proves the configured 1 s bounded the wait, not the default 15 s. |
| d122 `assertTrue(out.ok, ...)` | The message now carries the refusal. The assertion is unchanged. |

`mesh/` is unchanged from the base (0-line diff). `scripts/test_tier.py` imports `subprocess`; the check that only `mesh/runner.py` may do so covers `mesh/` only, and it passes.

## Product findings (for WO-0052, not fixed here)
1. **The confirm helper's own waits refuse under load.** `CODE_WAIT_S` 2 s and `HOLD_S` 1.5 s in `mesh/confirm.py` produced 4 wrong verdicts in one slow-tier run at load1 41 → 61 (`helper-wait-failures.md`):
   - d122 F12: `no_code` where `tampered` was expected;
   - d124 `popup_returns_failed`: `no_code` where `unavailable` was expected;
   - d124 `answer_before_popup`: `no_code`;
   - d122 case fold `/CONFIG`: refused.
   
   The final slow-tier runs at load 14-30 were green. Until WO-0052, slow-tier verdicts can still depend on host load.
2. **The 5 s citation limit can refuse a real operator event under load.** The limit is `CITE_SKEW_S` in `mesh/layers.py`. The D110 test failed with `event_unproven` three times, at load1 31 → 21, 17 → 51 and 23 → 39, and passed when run alone. The `mesh/cli.py` hook child took more than 5 s to record an entry stamped "now".
3. **Processes per mesh call (option B, recorded only and not built):**
   - `cli event record`: 3 children;
   - `cli mesh_status`: 5;
   - `cli work_new`: 2;
   - MCP server initialize plus one `mesh_status`: 8.
   
   Each fake is another Python interpreter, at about 0.15 CPU-s. `import mesh.cli` costs 0.6-0.7 CPU-s per CLI child. Running the fakes in-process, or making the import cheaper, would remove most of the suite's cost (`spawns-per-call.txt`).

## Gates (lead re-run)
- **`make check`:** rc 0, `audit: PASS`, at b98c9ed (`lead-make-check.txt`).
- **`make check-fast`:** rc 0 at dc933fc (`make-check-fast-2.txt`).
- **`uvx ruff check .`:** rc 0. **`bash scripts/scrub.sh`:** 0 hits.
- **Load rule for the helper tests:** test_mesh_d121 and test_mesh_d122 did not fail in the lead's full run, so no separate re-run was needed.

## Commit list (`git log --oneline main..wo-0053-fast-gate`, plus this report's commit)
```
dc933fc test: the D110 same-transcript-entry test is slow tier: its mesh/cli.py child must record within CITE_SKEW_S of the stamp in real time (WO-0053, PM ruling)
b98c9ed test: the render_wait_s config test runs its 1 s wait on a fake clock (WO-0053)
e7ee6de test: shard runner for the fast tier, balanced by a measured cost table; audit prints CPU-s (WO-0053, PM ruling Q1)
fb89226 test: every test that shows the confirm popup is slow tier (WO-0053, PM ruling Q2)
b67df5a revert(mesh): drop the confirm helper env knobs and their tests (WO-0053, PM ruling Q3)
b84b4d2 fix(mesh): confirm helper waits can be lengthened (never shortened) by env for tests on a loaded host (WO-0053)
547f9f0 test: real-timeout runner, verify, repro and prepare tests are slow tier (WO-0053)
428b366 test: confirm-helper tests are slow tier with generous timeouts; poll counts instead of fixed sleeps (WO-0053)
c161612 test: slow-tier marker and tier runner; make check-fast, test-fast/slow/tiers; audit.sh phase wall times (WO-0053)
```

## Open
- **The slack bridge test that failed under load:** mark it slow, or accept it as a flake.
- **The budget:** not verified by the load rule. If the PM wants a run that counts under the rule, it must run with fewer workers, or the rule must exclude the run's own load.
- **The cost table** in `test_costs.json` was measured at load 47-71. Its values are inflated but proportional. Only the balance of the shards depends on it, not any verdict.
