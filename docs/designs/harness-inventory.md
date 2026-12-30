# Harness inventory (DEC-0020, WO-0079)

> Status: DRAFT 2026-12-31 by the orchestrator. First pass from the tree at ed6eb98; sizes measured, classes proposed, no element removed yet.
> Purpose: decide, element by element, what the factory keeps, grows or retires. A harness element that only makes up for a model weakness is a cost that grows as models improve.

## Classes
| class | test | ages with the model? | rule |
|---|---|---|---|
| A invariant | would we keep it for a trusted senior human? (authority, stored formats, product rules) | no | keep, grow, make deterministic |
| B observation | does it tell the agent or the operator something it cannot see from inside one session? (other agents' state, time, liveness) | no, it ages with the architecture | keep while the architecture needs it |
| C compensation | everything else: reminders, procedures, restated principles, parsing of a tool's screen | yes | carries an expiry test; removed when the test passes without it |

A mechanism does not decide the class. A hook that blocks a forbidden act is A; a hook that re-injects advice is C.

## Layers (where to spend effort, most trusted first)
1. Code shape: APIs and structure that make the wrong thing impossible.
2. Deterministic checks: types, lints, tests, fingerprints.
3. Verification: runtime evidence and formal models.
4. Prose: only what needs judgment.

## Inventory
| element | layer | class | cost (measured) | note |
|---|---|---|---|---|
| Work-item state machine and `verify` gate | 1 | A | - | the core; keep |
| Schema fingerprint test (D142) | 2 | A | - | born from an incident, deterministic |
| Refusals carry a fixed `rule` (D141) | 1 | A | - | keep |
| Read-only proof of the liveness pass (argv allowlist + AST test) | 2 | A | - | pattern to generalize |
| TLA+ model with a pinned design hash | 3 | A | drift risk between model and code | add states only after the design settles |
| Push only after the operator types in the Ship session (DEC-0017) | harness-enforced | A | 1 operator step per push | keep |
| Operator-event hook (UserPromptSubmit) | hook | A | 10 s timeout, lost events under load | authority record; must not fail silently |
| Out-of-band confirmation code (D113) | 1 | A | 1 operator step | the only barrier a same-user agent cannot pass |
| Liveness watch | 2 | B | a timer, 830 lines | Orca's supervised workers may replace it |
| `mesh_status` view, lead uids, handoff age | 1 | B | - | the base for an operator digest |
| Screen-text parsing: idle box, dialogs, limits, typed-text render (`mesh/tmux.py`, `mesh/pane.py`, liveness classifier) | 2 | C | broke on three Claude Code releases | retire with the pane layer (DEC-0020) |
| projmux transport, identity by pane, pin and re-pin | 1 | A in purpose, bound to one tool | about 950 lines | re-found on Orca after the three capability checks |
| Dispatch header | 4 | C | 1263 bytes on every order | restates principles; candidate for removal by eval |
| Role-lead files (6) and the template | 4 | C mostly | about 27 KB | near-identical; one line each is A (constraints) |
| PM orchestrator file | 4 | mixed | 7 KB | routing rules A, procedures C |
| Skills: init, run, dispatch, spawn-roles, slack-setup, gc, add-agent | 4 | C mostly | about 40 KB | procedures; Orca covers spawn and dispatch |
| Methodology (the four work principles and gates) | 4 | C for the borrowed principles, A for the gates | 10 KB | 12 lead questions in two orders show the principles did not decide anything |
| Spec table (59 decision rows) and 403 decision-number mentions in code | 4 | mixed | read by every lead | provenance is useful; as steering it is unenforced text |
| GC scripts (doc drift, structure) and scrub | 2 | A | - | keep |
| `make check` | 2 | A | about 10 min, mostly real-time sleeps; run 3 times per change | reuse one pass per tree hash; remove sleeps (WO-0053) |
| verify-supervisor-mesh skill | 3 | C in its screen parsing, A in its oracles | 127 tests, breaks on UI text changes | shrink to the oracles |

Totals: about 94 KB of shipped and repo prose is loaded by agents in some role; most of it is class C.

## Expiry test (class C)
On each new model or Claude Code release, and before any element is rewritten: run the eval set with the element removed. Unchanged or better results: delete it. Worse: keep it and record which cases needed it. The eval set is the recorded rulings (about 40 question and answer pairs in the lead reports) plus the incidents in the findings ledger.

## Next
1. Build the eval set and run the first agreement measurement.
2. Run the expiry test on the dispatch header and the role-lead files first (largest, most repeated).
3. Write the principles document: at most 8 principles, each with its incident and its enforcement point, and the expected-pain rule for what goes to the operator.
