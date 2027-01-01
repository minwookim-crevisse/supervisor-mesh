# Knowledge graph behind the principles and rules (DEC-0020 follow-up)

> Status: DRAFT 2026-12-31 by the orchestrator. Proposal for the operator; nothing built. Seed rows below are real, taken from material read in the 2026-12-31 session.
> Purpose: every principle and rule of the factory can be traced to why it exists (an outside claim, an incident here, a measurement) and to where it is enforced. The graph is a tool for deciding and auditing. It is NOT loaded into agents' context.

## Why a graph and not more documents
Four long transcripts (about 13k words in three of them) plus this repo's decision log, 59 spec rows, findings ledger and 182 recorded rulings already exceed what a session can hold. Summaries of them would be more prose that later agents copy. A typed graph can be validated and queried; prose cannot.

## Scope rule (what keeps this from becoming slop)
- Only decision-relevant claims are extracted. A transcript is a source, not content to be converted in full. Cap: 15 claims per source.
- An outside claim is a hypothesis. It never becomes a principle by being cited. A principle is `accepted` only with (a) at least one incident or measurement from this repo or an adopting project, and (b) at least one enforcement point, or an explicit `judgment_only` mark with a recorded failure example.
- Full transcripts stay outside the repo (third-party text; this repo is public). The repo holds the claim in our words, a quote of at most 25 words when needed, and the citation.

## Intake rule: pull, not push
A large outside corpus (for example a conference archive of about 1,570 talks) is searched when a decision is open; it is never ingested in bulk.
- Checked 2026-12-31 with four searches on topics chosen because they are contested (so this is not a rate): single agent or many, whether to read generated code, whether the harness is still needed, whether retrieval pipelines are obsolete. Each search returned talks that disagree, across years and also within one conference edition.
- So disagreement comes from three things, not only time: the model generation, the speaker's context, and the speaker's interest. Each is an attribute of the Claim.
- For an open decision: search both sides, record at most 15 claims per source with those attributes, and link opposing claims with CONTRADICTS. A contested question is a candidate for our own measurement, not for a vote.
- A claim older than the model in use is kept as history and is not counted as support until re-checked.

## Classes
| class | what one instance is | key attributes |
|---|---|---|
| Source | a talk, paper, article, or an internal record set | id, kind, title, speaker or author, venue, date, url, transcript_ref (outside the repo), read_by, read_on |
| Claim | one assertion a source makes | id, text (ours), quote (optional, max 25 words), locator (timestamp or section), kind: observation, recommendation, result, definition; evidence: measured, demo, vendor_result, experience, opinion; model_era (which models it was observed on); context (team size, token budget, domain, product kind); interest (does the speaker sell what the claim favours) |
| Incident | something that happened here or in an adopting project | id, date, record (report path, finding id, commit), what_broke, stage_caught (design, order, test, gate, runtime, live_qa, adopter) |
| Measurement | a number we produced | id, what, value, n, limiter, record, date |
| Principle | a decision rule: what wins when two goods conflict | id, statement, beats (what it gives up), tier: invariant, default, operator; status: candidate, accepted, retired |
| Rule | one enforcement point | id, mechanism: code_shape, lint, test, gate, hook, forge_rule, prose; location (path or check name); harness_class: A, B, C; expiry_test (for C) |
| Decision | an entry of the decision log or a spec row | id (DEC-n or D-n), date, decided_by |
| EvalCase | one recorded ruling | id (R-n), category |

## Relations
| relation | from → to | meaning |
|---|---|---|
| STATED_IN | Claim → Source | where the claim comes from; carries the locator |
| SUPPORTS / QUALIFIES / CONTRADICTS | Claim → Claim, Claim → Principle, Measurement → Claim | agreement, a limit on it, or disagreement |
| GROUNDED_IN | Principle → Incident, Principle → Measurement | our own evidence |
| INSPIRED_BY | Principle → Claim | outside origin; never sufficient alone |
| ENFORCED_BY | Principle → Rule | where a machine holds it |
| ESTABLISHED_BY | Principle → Decision, Rule → Decision | who decided, when |
| EXERCISED_BY | Principle → EvalCase, Rule → EvalCase | cases that test it |
| CAUSED | Incident → Rule, Incident → Decision | what an incident produced (the shift-left trail) |
| SUPERSEDES | Decision → Decision, Principle → Principle, Rule → Rule | history |

## Project-side classes (generated from a project's own records; DEC-0025)
These exist only in a project's graph. A script writes them from the state file, the verify runs and the refusal log; nobody types them.
| class | what one instance is | key attributes |
|---|---|---|
| WorkItem | one work item | id, type, role, phase, created, closed |
| Run | one verification run mesh executed | id, item, commit, result, at |
| Refusal | one refused call | id, code, item, at |
| Ruling | one recorded decision of the operator or the PM (the project's EvalCase) | id, category, question, options, recommendation, ruling, decided_by |

| relation | from → to | meaning |
|---|---|---|
| VERIFIES | Run → WorkItem | the run that judged it |
| DEPENDS_ON | WorkItem → WorkItem | order of work |
| FIRED | Refusal → Rule | which rule refused (one Rule node per refusal code) |
| ON | Refusal → WorkItem, Ruling → WorkItem | what it was about |
A project's `Rule` node also carries the ledger columns of `docs/designs/mesh-on-orca.md` section 11.

## Queries the graph must answer (each becomes a check or a report)
1. Principles with INSPIRED_BY but no GROUNDED_IN: borrowed, not yet earned.
2. Accepted principles with no ENFORCED_BY and no `judgment_only`: unenforced text.
3. Rules with no principle: harness with no stated reason; first candidates for the expiry test.
4. Incidents with no CAUSED edge: a lesson that changed nothing.
5. Class C rules whose expiry test has not run since the last model or tool release.
6. Claims whose evidence is `vendor_result` or `demo` and whose model_era is older than the model in use.
7. For one principle: the full trail (claims, incidents, decision, rules, eval cases).
8. Principles and rules whose check is due: a trigger fired or the date passed.
9. Reviews by kind and how many changed something (the basis for adjusting the cadence).

## Review: nothing in the graph is permanent (P0, DEC-0022)
Every Principle and Rule carries `checked_on`, `checked_against` (model and tool versions, archive version) and `next_check` (a trigger or a date). Claims are not re-checked one by one; they age by `model_era`.

Triggers (event first, date as a backstop)
| trigger | what is re-checked | how it is detected |
|---|---|---|
| a new model, coding-tool or pane-tool release | class C rules and anything bound to that tool | version recorded in `checked_against` differs from the one in use |
| a rule has not acted for a set period | that rule (candidate for removal) | rule-firing records (refusal log first) |
| an incident or adopter finding contradicts a principle, or shows it was not enough | that principle | CAUSED edge added without a rule |
| the eval agreement of a decision category moves | the principle behind that category, and its tier | eval run compared with the last one |
| the outside archive changed | principles that are candidates or contested: rerun their saved searches, both sides | the archive's corpus version differs from the one stored (on 2026-12-31 it began 4d0a9dd2) |
| date backstop | anything not checked since | proposed start: candidate 30 days, accepted 90 days, invariant 180 days |

A review ends in one of four recorded outcomes: kept (with the new date), changed, retired, or demoted to a habit. The reason and the evidence are recorded as edges.

The cadence is reviewed too. Each review records whether it changed anything. If few reviews of a kind change anything, its interval lengthens; if most do, it shortens. The intervals above are a starting guess, not a measurement.

Two guards
- Churn: a principle or rule changes only through a review with a recorded outcome, never in the middle of a task.
- Volume: a review that adds text must say what it removes.

## Storage and build
- Files: `knowledge/nodes.jsonl` and `knowledge/edges.jsonl`, one object per line, stable ids, sorted. A stdlib validator checks the schema, dangling edges, the caps and the acceptance rule; the queries above are subcommands. Same pattern as `tests/evals/rulings.jsonl`. No graph database: a few hundred records, and the plugin stays stdlib-only.
- Extraction: the structure (which claim, which locator, which edges) is proposed by an agent and checked by a second one against the source passage; wording is written only from the cited passage. Internal classes (Decision, EvalCase, Incident from the findings ledger) are generated by script from the existing files, never retyped.
- Not shipped. This is repo-own knowledge. What ships to projects is the accepted principles and their rules.

## Seed (real rows, to judge whether the shape fits)
Sources
| id | kind | title | venue, date |
|---|---|---|---|
| S-01 | talk | 12 Rules for a Software Factory That Doesn't Ship Slop | AI Engineer, 2026-11-23 |
| S-02 | talk | All Code Is Slop (Except Mine) | AI Engineer, 2026-11-14 |
| S-03 | interview | Poteto's secret to quality AI Code | Syntax, 2026-12-16 |
| S-04 | talk | Make Your AI Agents Predictable With Graph Engineering | AI Engineer New York 2026 |
| S-05 | internal | Recorded rulings eval set (182 cases) | this repo, 2026-12-31 |
| S-06 | talk | Is the Agent Harness Dead? | AI Engineer New York 2026 |
| S-07 | talk | On Engineering AI Systems that Endure The Bitter Lesson | AI Engineer World's Fair 2025 |

Claims
| id | source | text | evidence |
|---|---|---|---|
| C-01 | S-02 | Each correction of an agent should become a deterministic check, not another line of rules prose | experience |
| C-02 | S-03 | Rules and skills written for older models confuse newer ones | experience |
| C-03 | S-01 | Slop is producing with less effort than the consumer must spend to understand it | definition |
| C-04 | S-01 | Planning depth should follow expected pain: chance of change times cost of change | recommendation |
| C-05 | S-02 | Automating an inner loop that produces slop only produces more slop | experience |
| C-06 | S-04 | "Escalate when uncertain" rests on uncalibrated self-confidence | demo |
| C-07 | S-04 | Compiled step graphs raised pass rate from 53.3% to 67.4% on 27 tasks | vendor_result, model_era: earlier Sonnet |
| C-08 | S-04 | Storing allowed routes next to taken routes shows branches never exercised | demo |
| C-09 | S-06 | On newer models the harness adds no coding skill but changes cost per task | cited studies, not read by us; interest: builds a harness product |
| C-10 | S-06 | Guardrails that patch model behaviour are logged on each use and removed when they stop firing | experience |
| C-11 | S-06 | For work models do not yet do well, prompts and guardrails are added back | experience |
| C-12 | S-07 | Keep the system decoupled from models and inference strategies; invest in specification, tools and evals | argument; interest: maintains a framework built on this view |

Incidents and measurements
| id | what | record |
|---|---|---|
| I-01 | a release added a stored field without a schema bump; older servers called the file corrupt; caught by an adopter | finding PF-019, D142 |
| I-02 | a lead sat three days on a spend limit with its item running; nobody saw it | finding PF-035, D143 |
| I-03 | uncommitted work under /tmp was deleted at reboot | finding PF-020, WO-0063 |
| I-04 | the screen-text code broke on three Claude Code releases | WO-0050, WO-0060, WO-0074 reports |
| M-01 | 37 of 41 lead recommendations stood unchanged | WO-0080 report; limiter: only asked questions are recorded |
| M-02 | a hard-rule router auto-accepts 32 of 41 but passes 3 of the 4 rulings that changed the recommendation | PM backtest 2026-12-31, n = 41 |
| M-03 | a second stage of 6 frozen typed questions (3 trials, 2 models, 72 runs, 5.57M tokens) caught no further changed case by majority and sent 4 more unchanged ones up | WO-0087, branch prototype/escalation fd2409a; limiter: 2 informative positives, and the label is "the PM agreed", not "the recommendation was right" |

Principle candidates
| id | statement | inspired by | grounded in | enforced by | status |
|---|---|---|---|---|---|
| P-01 | A lesson becomes a check; prose only where judgment is needed | C-01 | I-01 (now a fingerprint test) | schema fingerprint test (A) | candidate, has both |
| P-02 | Every harness element is an invariant, an observation, or a compensation with an expiry test | C-02 | I-04 | none yet | candidate, unenforced |
| P-03 | Escalate by expected pain, not by felt uncertainty | C-04, C-06 | M-01, M-02 | none yet | candidate, unenforced |
| P-04 | Stored formats are guarded by version | none | I-01 | fingerprint test, D142 | accepted |
| P-05 | Important state is machine-readable | none | I-02 | liveness rows (B) | accepted, live check incomplete |

Reading the seed with the queries: P-02 and P-03 show up in query 2 (no enforcement), C-07 in query 6 (vendor result on an older model), and no principle rests on outside claims alone.

## Open for the operator
- Whether to build it now (one order: schema, validator, generators for the internal classes, first extraction of S-01 to S-04) or after the principles document.
- Where the source transcripts live durably (today: a state directory outside the repo on one machine).
