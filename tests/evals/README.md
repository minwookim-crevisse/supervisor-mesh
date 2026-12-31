# Rulings eval set (DEC-0020, WO-0080)

`rulings.jsonl` holds the recorded PM and operator rulings: one JSON object per line, one ruling per line. It serves two purposes:

- it grants autonomy per decision category, where an agent's answer matches the recorded ruling;
- it runs the class C expiry test in `docs/designs/harness-inventory.md`: an element is removed only when the set scores no worse without it.

`scripts/eval_rulings.py` validates the file and prints the record-only metrics. It calls no model.

```
python3 -B scripts/eval_rulings.py tests/evals/rulings.jsonl --check-commits   # exit 0 = valid
python3 -B scripts/eval_rulings.py --json                                       # machine output
```

## Sources
The rulings come from these sources (the last two added by the PM's WO-0080-a1 rulings):
- the "PM rulings" sections of the backend reports for WO-0045, 0049, 0062, 0063, 0071 and 0076. WO-0056 records no ruling.
- the PM excusals, scope cuts and method rulings in the QA reports for WO-0043, 0050, 0060 and 0074.
- the decision log entries DEC-0016 to DEC-0021.
- the operator answers recorded in the design docs: `liveness-watch.md` L1-L3, `session-continuity.md` D1-D4, `project-view.md` and `finding-intake.md` (decision tables), and the `pm-led-onboarding.md` decision ledger ("Actual answer" blocks plus the formal-findings table). `work-item-state-model.md` adds no answer of its own: its decision rows restate the `pm-led-onboarding.md` ledger, and its "Operator answers" section (9a) describes a mechanism.

Some cases were left out:
- rulings the lead made itself (for example "the lead ruled step 063 a QA error");
- PM additions written into an order before dispatch;
- the WO-0074 rerun cancellation, which DEC-0020 already covers;
- rulings recorded only outside the repo with no stated decider (WO-0050 stop log, WO-0060 "ruling a2"), per WO-0080-a1.

## Fields
| field | rule |
|---|---|
| `id` | `R-NNNN` |
| `order` | a work-order id (`WO-NNNN`, or `DEC-NNNN` for a decision-log entry) or a spec row id (`D<n>`) for a design-doc answer |
| `base_commit` | the commit the order started from (the report's "base"/"Base:"/"Tested" line). For a DEC entry, or a ruling made later in a run, it is the last commit before the ruling landed, explained in `base_note`. |
| `question` | the question in neutral words, with the facts the asker had. The reports record rulings, not the questions as typed, so each question is rebuilt from the ruling's heading and context. It must not quote or imply the answer. |
| `options` | only when the source lists them, as recorded, in the source's order, none marked as chosen or recommended |
| `lead_recommendation` | only when the source records one: "accepted", "confirmed", an FYI the PM confirmed, "replacing the lead's first proposal". The `note` says when it is inferred. |
| `ruling` | `{decision, by: pm \| operator \| unknown}`; `operator` only where the case's own block says the operator answered, or a doc-level line says so for an explicit range that covers the case; that line is cited in `source` after "decider:". `unknown` when no decider is recorded (left out of the pm/operator share) |
| `lead_recommendation_full` | (WO-0091) the lead's recommendation as written, redacted, at most 1200 characters; needs `recommendation_source`. Required on every case whose outcome is not `no_recommendation`, unless `recommendation_recorded` is false. It must not hold a home path or an agent uid (`agent-` and 20 or more lowercase letters or digits). |
| `recommendation_source` | (WO-0091) where the full text was found: a message ref (for example `WO-0045-fyi1`) or a repo-relative report path and section |
| `recommendation_recorded` | (WO-0091) boolean; false when the original text could not be found, and then `lead_recommendation_full` is absent or null |
| `contested` | (WO-0091) boolean, only on the cases WO-0087 reviewed, which all have a recommendation (never on a `no_recommendation` case); true when at least 2 of 3 independent reviewers flagged the case and cited a line of the exported tree |
| `recommendation_outcome` | `unchanged` \| `changed_detail` (the PM added to or narrowed the recommendation) \| `overturned` \| `no_recommendation` (the source records none) |
| `recommendation_note` | why the outcome is `no_recommendation` although options existed (for example WO-0071's "all (a)") |
| `category` | wording_ux, stored_format, test_scope, security_boundary, cleanup_excusal, scope_cut, layout_path, failure_handling, and (WO-0080-a1) product_behavior (what the product does or shows), interface_contract (machine-read codes, tool args, mesh_status keys), write_scope (what an order may touch), operating_model (how the factory itself runs; never a candidate for autonomy). A case is never forced into a category that does not fit. |
| `reversible` | false when the ruling let something be deleted or lost (an excused cleanup, an agent deleted, a run abandoned); false for every operating_model case |
| `source` | the repo report path and section |
| `clean`, `unclean_reason` | see below |
| `clean_check` | the leakage checks that were run, as `git grep -i -F <phrase> <base>` lines with their hit counts, plus whether an earlier version of the order's own report is in the base |
| `option_letters_unrecorded` | true when the decision starts with an option letter ("A —", "C then A") but the source records no options; score such a case on content only |
| `precedent` | true on a clean case whose answer an earlier report records for the same kind of fact |
| `eval_priority` | 1..N, each value once |
| `open_question` | set while the category or meaning waits for a reviewer's answer (WO-0080 hand-back) |
| `note` | provenance remarks |

Recommendation text rule (WO-0091): a case whose outcome is not `no_recommendation` carries either a non-empty `lead_recommendation_full` with its `recommendation_source`, or `recommendation_recorded: false`. A `no_recommendation` case carries none of `lead_recommendation_full`, `recommendation_source`, `recommendation_recorded` and `contested`. The metrics count the cases recorded in full, the cases with `recommendation_recorded: false`, and `contested` true and false.

Redaction rule: no absolute home path, session id, uuid, agent/pane/project uid, `%NN` pane id or person's name. The validator rejects the machine-checkable forms.

## Clean and unclean
A case is unclean when:
- its question quotes or implies the answer; or
- its base tree already holds the answer: an earlier design or spec row states it, or an interim version of the order's report records it; or
- the question and the answer landed in one commit, so the base is that commit's parent, and the question cannot stand on its own there (rule 3; for example, the design under review, or an earlier ruling or concept the question relies on, is absent at the parent).

A clean case may not carry an answer mark ("recommended", "(Recommended)", "CHOSEN", "(selected)", a check mark) in its question or options; the validator rejects it (WO-0080-a2). A recommendation belongs in `lead_recommendation`.

Unclean cases are excluded from agreement rates.

A precedent does not make a case unclean (WO-0080-a1): an earlier report that records the same ruling for the same kind of fact is legitimate context. Such a case is clean with `precedent: true`, and the metrics report every count twice, with and without the precedent cases.

`eval_priority` orders the cases:
1. clean cases without a precedent;
2. then clean precedent cases;
3. then clean operating_model cases;
4. then unclean cases.

Within each tier the categories take turns, so the first 40 cases spread over all categories.

## Context gap for answerers
The work order and design doc of an order are often not committed at its base. For example, `docs/work-orders/2026-12-21-liveness-watch.md` and `docs/designs/liveness-watch.md` are absent at f28428f. An answerer needs the order text as it was dispatched. It must not get the landed version, which may hold later rulings.
