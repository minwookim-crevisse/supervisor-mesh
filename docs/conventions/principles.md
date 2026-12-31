# Principles

> Status: P0 set by the operator as the first principle (DEC-0022). P1-P8 accepted by the operator 2026-12-31 (DEC-0023). First instance of the knowledge graph (`docs/designs/knowledge-graph.md`).
> Accepted is not the same as enforced. P5, P6 and P7 have no enforcement point yet and are owed one (see the last column and the table at the end). Under P0 each principle is re-checked when its trigger fires.
> A principle says what wins when two goods conflict. Each row names what it gives up, our own evidence, any outside origin (never sufficient alone), and where a machine holds it. "none yet" in the last column means it is still only text.
> Tiers: invariant (no agent judges it; a machine blocks), default (the agent decides and reports), operator (the operator decides).

| id | principle | gives up | tier | our evidence | outside origin | enforced by |
|---|---|---|---|---|---|---|
| P0 | Knowledge, principles and rules are not permanent. Each one carries the date it was last checked and is re-checked when its trigger fires; one that no longer earns its place is retired. (First principle, set by the operator 2026-12-31, DEC-0022.) | stability, and the authority of any source, however senior | operator (only the review procedure changes a principle or rule; no agent drops one in the middle of a task) | the dispatch header kept restating principles that decided nothing; screen-text rules broke on three tool releases; talks in one archive contradict each other across years and within one edition | talks S-03, S-06 (rules written for older models confuse newer ones; guardrails are removed when they stop firing) | none yet: review dates and triggers on every node, checked by the knowledge-graph validator (design) |
| P1 | Evidence beats a report. Done means captured output, and for a fix, a test that fails before it and passes after. | speed of closing | invariant | every order since WO-0044 was checked by running its new tests on the base commit; a lead's "green" from single-test reruns was refused (WO-0080) | none needed | the `verify` gate; order completion conditions; merge-policy C1 and C3 (planned) |
| P2 | The operator's authority travels only through a channel an agent cannot reach. | convenience, fewer steps | invariant | the typed `re-pin` prompt could be forged by any same-user session (arena, DEC-0019); an Orca gate takes a self-named handle (capability check); a menu keystroke installed a plugin for every session on the host (WO-0074) | none needed | the out-of-band code (D113); push approval in the Ship session (DEC-0017); approval only at the merge into main (DEC-0021, forge enforcement pending a separate agent identity) |
| P3 | Fail closed, and say why. A refusal or a failed send names its reason. | silent retries, tidy output | invariant | lost approval events at the 10 s hook timeout; `pm_sent=false` and `sent=False` with no reason (WO-0050, WO-0074) | none needed | fixed `rule` on refusals (D141, tested); `pm_error` on alerts; no general check yet |
| P4 | A lesson becomes a check. Prose is kept only where judgment is needed, with an example of the failure. | the quick fix of adding a sentence | default | a stored field added without a version bump is now caught by a fingerprint test (PF-019, D142) | talks S-02, S-03 (each correction becomes a deterministic check) | the fingerprint test is one case; a rule that a finding closes only with a named check is none yet |
| P5 | Catch a kind of defect at the earliest stage that can catch it. When one is caught late, the check moves earlier. | effort spent on checks before code | default | PF-019 and PF-035 were first caught by an adopting project; WO-0071's alert path was first caught in live QA | talk S-01 (back pressure before a human sees it) | none yet (the stage a defect was first caught in is not recorded) |
| P6 | Every harness element is an invariant, an observation, or a compensation. A compensation is logged each time it acts and is removed when it stops acting or when the eval set scores no worse without it. | the comfort of keeping guardrails | default | screen-text code broke on three Claude Code releases; the dispatch header restates principles on every order and leads still asked 12 questions in two orders | talks S-03, S-06 (older rules confuse newer models; "shims" are logged and removed when they stop firing) | none yet |
| P7 | A lead's recommendation is the default. A decision goes up by expected pain (chance of change times cost of change), not by felt uncertainty. | the safety of asking | default | 37 of 41 recorded recommendations stood unchanged (M-01); a hard-rule router alone would have passed 3 of the 4 that were changed (M-02) | talks S-01, S-04 (expected pain; uncalibrated confidence) | stage 1 only, as a script: a decision goes up when it is not reversible or its category is security_boundary, stored_format, interface_contract or operating_model; not wired into any tool yet. A second stage of typed questions was tried and not adopted (WO-0087) |
| P8 | Make the smallest change that meets the order. Do not add design nobody asked for. | completeness as the agent sees it | default | in the first eval run, most partial answers added seams, fields or tests the ruling did not contain (WO-0080) | talk S-01 (tools that add and do not subtract) | merge-policy C4 size limit (planned) |

## Invariant rules that sit under these (already enforced)
| rule | under | where |
|---|---|---|
| A stored field or stored enum value changes only with a schema version bump and a migration | P3, P4 | `tests/test_mesh_schema_wo0062.py` |
| The liveness pass types nothing, resumes nothing, answers nothing | P2 | argv allowlist and AST tests in `tests/test_mesh_liveness.py` |
| Authority code gains no input for the tests' sake | P2 | PM ruling in WO-0053; no check yet |

## Enforcement owed (accepted, still only text)
| principle | what is owed | where it is tracked |
|---|---|---|
| P5 | record the stage at which each defect was first caught (finding and incident records), and report the share caught late | WO-0090 |
| P6 | log each time a harness element acts, starting with refusal rules, and flag one that has stopped acting | WO-0090 |
| P7 | wire the stage 1 rule into the place where a lead asks; record the lead's recommendation text in every recorded ruling | WO-0090 |
| P3, P4 | a general check, beyond the single cases already tested | WO-0090 |

## Not principles
Borrowed working habits (think first, simplicity, surgical changes, goal-driven) stay in the methodology as habits. They do not decide a conflict, and two orders with them in the header still produced 12 lead questions.

## Reviews (P0)
| date | what | trigger | outcome | evidence |
|---|---|---|---|---|
| 2026-12-31 | P7 enforcement | prototype result | kept; enforcement narrowed to the stage 1 rule; the second stage is not adopted | WO-0087 on branch `prototype/escalation` (fd2409a): on 41 recorded recommendations stage 1 keeps 32 with the lead and sends 9 up; adding 6 frozen questions answered by an independent agent (72 runs, 5.57M tokens) caught no further changed case by majority and sent 4 more unchanged ones up. Limits: 4 changed cases, 2 of them informative; "unchanged" records that the PM agreed, not that the recommendation was right |
| 2026-12-31 | the lint step of `make check` | finding during the same review | changed (owed): the step is skipped without a word when the linter is not installed, which breaks P3 | `scripts/audit.sh` runs the linter only if it is on PATH; it is not on this host; WO-0090 |
