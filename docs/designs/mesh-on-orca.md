# mesh on Orca (design draft)

> Status: DRAFT 2026-12-31 by the orchestrator. Not reviewed, nothing built.
> Rests on DEC-0020 (Orca replaces projmux as the pane layer), DEC-0021 (operator approval only at the merge into main), DEC-0022 (nothing is permanent) and DEC-0023 (P1 to P8).
> Facts about Orca come from the CLI help and the bundled guides (`orca skills get orchestration`, `orca-cli`, `orca-plugin-authoring` with its `recipes` and `events` references) as installed on this host on that date. Read-only: nothing was created in Orca. A row marked **live** has to be confirmed inside an Orca terminal before anything is built on it.
> Section 3 is decided: DEC-0025 (2027-01-01). Unit 0a of phase 0 is drafted in `docs/designs/caller-free-transitions.md`.

## 1. Goal
The operator takes no part in development and still knows the state and the reasons. Nothing reaches `main` without evidence.

## 2. Who owns what
| concern | owner | note |
|---|---|---|
| screen, tabs, chat or terminal surface, panels | Orca | |
| starting an agent: which CLI, model, effort, worktree, first prompt or task spec | Orca | `agent launch`, `orchestration worker-start --spec-file`; no stored role definition was found in the CLI |
| worktrees, messages between agents, schedules, webhooks | Orca | |
| context window, compaction, the tool calls themselves | each agent CLI | three are installed on this host; their config formats differ |
| what a role is: instructions, write scope, gates, which knowledge it may pull | **mesh** | section 4.1 |
| allowed path of a work item, and the evidence each step needs | **mesh** | the procedural graph |
| what happened and why: events, decisions, findings, eval cases | **mesh** | the context graph |
| who may put code on `main` | the forge | DEC-0021; the only place a same-user agent cannot reach |

The pane layer changed once already (projmux to Orca, inside three months). Under P0 it will change again. So the mesh core must not import the pane layer at all: Orca support is an adapter beside the core, and the core has to run from a plain shell.

## 3. What a project gets (DEC-0025)
mesh ships the frame and the defaults. The project fills in its own instances.
- Shipped: the work-item state machine, the verify gate, the merge criteria, the schemas and validators (state, eval cases, knowledge nodes), the review procedure of P0, and P0 to P8 as defaults a project may review.
- The project's own: its incidents, its rules, its eval cases, its decisions.
- Not shipped: this repo's knowledge graph instances. An accepted principle needs an incident or measurement of the project that holds it.

Reason: a project's checks cannot be bought. mesh cannot know another project's domain rules; it can give the frame that ties a rule to its evidence and its enforcement point.

## 4. Components
### 4.1 Role pack
One MCP tool returns, for a role name, the brief an agent of that role starts from: instructions, write scope, the gates it must pass, the tools it should have. The caller writes it to a file and passes it to Orca as the task spec. The same text then reaches any of the agent CLIs, where a CLI-specific agent file reaches one.
- The pack is data in the project (one file per role), validated by a schema, sized by a byte budget (P6: it is agent-read prose, so it carries a cost and an expiry check).
- The Claude-only agent files stay thin and point at the pack.

### 4.2 Work items and evidence
Kept as it is: the state machine, `verify`, the tracker view, the schema guard, the metrics. One change: a transition is accepted because mesh ran the check and recorded its output, never because of who called (P1). Tools stop asking for a caller identity.

### 4.3 Authority
Orca's identity is a name the caller gives itself, and no gate was found that only a human can resolve (`docs/designs/orca-capability-check.md`). So:
- mesh tools carry no authority. Any agent may call them; every call is recorded; a state change needs evidence mesh itself produced.
- Operator authority lives at the forge: agents push branches and open requests with a separate agent identity that cannot merge into `main` (DEC-0021, design `merge-policy.md`).
- Role separation (a lead does not implement, a worker does not pass its own work) becomes a rule that is observed and reported, not a wall. Under one OS user it never was a wall.
- This removes the pin, the confirm popup and the keystroke-origin check. Those were the parts that read screen text and broke on three agent CLI releases.

### 4.4 Observation
Orca reports agent status to plugins (`agent.status.changed`: working, blocked, waiting, done). A stall record can come from that event instead of from screen text and transcript hashes. **live**: whether it fires for agents in WSL, and whether "blocked" covers a usage limit and a resume dialog.

### 4.5 Operator view
One generated digest per project: what moved, what is waiting on the operator, what was decided and why, each line linked to its record. Two carriers, in order of cost:
1. a file generated from the state (works anywhere);
2. an Orca panel plugin showing the same data. **live**.
Waiting items offer three answers: approve, change, later.

### 4.6 Knowledge frame
`knowledge/nodes.jsonl`, `knowledge/edges.jsonl` and a validator in the project (`docs/designs/knowledge-graph.md`), with the review fields of P0. Not loaded into agent context; a tool answers "which rule applies here and why" at the decision point.

### 4.7 Feedback path
Unchanged in purpose (DEC-0018): a project records what blocked it; the plugin's orchestrator pulls it.

## 5. Orca enforcement points
Read from the plugin guide. Each is harness, so each gets a class and, if C, a firing log (P6).
| Orca point | what it can do | possible mesh use | class | open |
|---|---|---|---|---|
| hook `agent.tool.before` | refuse or change a tool call an agent makes; the guide says Claude Code waits for the answer | refuse a write outside the role's scope; refuse a push or merge command from a non-ship role | A for push and merge, C for scope | **live**: other agent CLIs, agents in WSL |
| hook `agent.launch.before` | change the command line or add environment | attach the role name and the role pack path | B | the guide says WSL launches must be left unchanged |
| hook `agent.prompt.before` | rewrite a prompt Orca submits | none planned (rewriting prompts hides what was asked) | | |
| hook `terminal.send` | refuse or change text sent to a terminal | refuse an agent typing into another agent's terminal as if a person had | A | **live**: is a person's typing told apart from an agent's |
| event `agent.status.changed` | working, blocked, waiting, done per pane | stall record (4.4) | B | **live** |
| panel | draw inside Orca | operator digest (4.5) | B | **live** |

Limits read from the same guide:
- A hook that throws or takes over 2 s is passed unless it is declared to fail closed. Every guard here is declared fail closed (P3).
- A plugin that runs code needs an approval tied to a fingerprint. The approval is a command any same-user process can run, so it is a convention, not an authority boundary.
- Plugin workers run on the desktop machine, not inside WSL. A guard that needs the project's state has to reach a WSL path. **live**.

## 6. What is retired
Measured on `main` at 7eaa906: the package is about 10,500 lines; seven modules exist for the pane layer or for the authority model that 4.3 removes.
| module | lines | why |
|---|---|---|
| `liveness.py` | 830 | replaced by the status event (4.4), if the live check holds |
| `projmux.py`, `pane.py`, `tmux.py` | 875 | pane layer |
| `identity.py`, `pin.py`, `confirm.py` | 437 | authority moves to the forge (4.3) |
33 of 44 test files mention the pane layer. These are candidates from a count, not from a reading; each needs one before removal. Nothing is removed while this repo's own team still runs on projmux.

## 7. Open
**Operator decisions**
1. ~~Section 3 (frame and defaults) as the shipping model.~~ Decided: DEC-0025.
2. ~~A separate agent identity on the forge.~~ Decided: DEC-0024 (2026-12-31). Step 1 of 3 is done (write collaborator); the `main` rule and the host token swap are not started.
3. When this repo's own team moves to Orca.

**Live checks (inside an Orca terminal)**
| id | question |
|---|---|
| L1 | can one terminal act under another's handle, and resolve another's gate |
| L2 | does `agent.tool.before` fire for an agent in WSL, and for each installed agent CLI |
| L3 | does `agent.status.changed` fire for WSL panes; which state a usage limit and a resume dialog give |
| L4 | how the mesh MCP server is registered for agents Orca starts (the CLI lists servers but has no add command) |
| L5 | can a plugin worker on the desktop read project state under WSL |
| L6 | is a person's input told apart from an agent's in `terminal.send` and `agent send` |

## 8. Order of work
Each phase ends in a check; a later phase does not start on an unconfirmed live row.
| phase | content | depends on | check |
|---|---|---|---|
| 0 | core without the pane layer: tools take no caller identity, transitions need mesh-produced evidence, runs from a plain shell | nothing | the full suite passes with the pane modules absent from the import graph |
| 1 | forge boundary (merge policy) | decision 2, fast gate (WO-0053) | an agent identity fails to merge into `main`; the operator succeeds |
| 2 | role pack tool and schema | phase 0 | the same brief starts a worker under two different agent CLIs |
| 3 | Orca adapter: status event, guards, panel | L2, L3, L5, L6 | each guard refuses its case and logs it; a stalled agent is reported |
| 4 | knowledge frame and digest in a project | phase 0 | an adopting project's validator passes on its own instances |

## 9. What the survey found (WO-0094, 2027-01-01)
Report: `docs/reports/WO-0094-qa.md`. It read the code and ran the suite with the seven modules removed. Phase 0 is larger than section 8 says.
| finding | evidence | consequence for the design |
|---|---|---|
| 15 of the 23 other modules reach the seven; `tools` is the hub; 8 core modules reach them only through lazy imports in `layers.proven_caller` | import table from a script | a lazy import is still an edge. Phase 0 needs an adapter module the core never imports; making imports lazy does not meet its check |
| removing only the three authority modules breaks as much as removing all seven: 27 of 40 test files fail to import, 170 tests still run | three exports, one test file at a time | authority is not separable from the pane layer as the code stands (`liveness` imports `pin`, `facts` imports `projmux`). They come out together or not at all |
| an unknown caller is refused on every verb of the transition table | `mesh/state.py`, caller columns | "tools take no caller identity" is a change to the transition table, not a seam. It needs its own design and its own tests before any import is cut |
| the seven writing tools share one check chain: pane identity, process ancestry, pin | `mesh/layers.py` | one place to replace, which is good; everything that writes depends on it, which is the risk |
| `override` and `reply` have no evidence to check by design; without identity they are unprotected | per-tool table | 4.3 gave no successor. Proposed: the override of a failed verify is an operator act at the forge (a mark on the request that the agent account cannot set), and `reply` becomes a plain record with no authority |
| lead-presence facts gate dispatch and start | `role_has_no_lead`, `fact_unavailable` | no successor in this design. Candidates: Orca's status event (3, live), or drop the gate and let the stall record report an unanswered order |
| the `companions_install` consent gate | lost-behaviour list | no successor. It installs at user scope, so it is an operator-only step outside any agent |

**Revised phase 0**, in verifiable units:
| unit | content | check |
|---|---|---|
| 0a | design the caller-free transition table: which verbs need mesh-produced evidence, which become plain records, which move to the forge; a row per lost behaviour (23) saying replaced, moved or dropped | the table is reviewed; every one of the 23 has a disposition |
| 0b | a neutral module for the pure helpers and an adapter module that alone imports the pane layer; the core takes the caller resolver as an argument | the core imports with the seven absent; the count of test files that load rises from 13 to the survey's estimate (21 to 24 of 27) or the gap is explained |
| 0c | the new table behind a config switch, old behaviour the default | both modes pass their own tests; the fast gate stays green |
| 0d | the switch flips for a project that runs on Orca | that project's work items move from a plain shell |

## 10. How a project fills its graphs (DEC-0025)
The three graphs, and who writes each in a project:
| graph | question | written by | what the project supplies | form |
|---|---|---|---|---|
| execution | what runs next | Orca | nothing to mesh. mesh hands Orca an order file and a role brief | Orca runs and tasks |
| context | what happened and why | mesh, as a side effect of work | nothing by hand | history rows, verify runs, refusals, rulings, findings |
| procedure | what paths are allowed | the shipped frame plus the project's own rules | verify commands, hard rules as scripts, role packs, protected paths | files with a schema |

The flow runs one way round: execution leaves a trace in the context graph, repeated traces are promoted into the procedure graph, and the procedure constrains the next execution. The outside talk this follows distils a procedure from successful runs; here promotion also starts from failures and rulings, and it is gated.

**Three intake paths**
| path | when | what enters | what it costs the operator |
|---|---|---|---|
| capture | during work | every transition, verify run and refusal; every ruling as question, options, the lead's recommendation in full, the ruling and who made it | nothing |
| promotion | when the same finding, refusal code or ruling category appears a second time with no rule behind it | a rule candidate with links to the records that ground it; it is accepted only with an enforcement point (a script or a check) or marked `judgment_only`; it gets a class (A, B or C) and review fields | a line in the digest to accept or decline |
| interview | at init, then whenever a parked question becomes answerable | facts the agent found, confirmed on one screen; the project's own rules, asked with cases and written into the rule ledger (section 11). No principles are asked for; P0 to P8 apply as defaults | short rounds of at most seven questions, each with a recommended answer |

Review (P0) then runs on the project's own triggers: a rule that stopped firing, an incident that contradicts a rule, a new tool or model release.

**What an adopting project already holds** (adopt1, read-only, 2027-01-01): 143 work items, 908 history rows, 131 verify runs, 82 refusals, 106 reports. Capture already works. What is missing is the typed record of rulings and the promotion step. So the first graph of a project is an export of what it already recorded, not something written by hand.

**Order of work** (each ends in a check; none needs Orca)
| unit | content | check |
|---|---|---|
| F1 | an exporter from the state file, verify runs and refusals to `knowledge/nodes.jsonl` and `knowledge/edges.jsonl`, and the validator | run on a copy of adopt1's records outside its repo: the validator passes and the node counts equal the source counts |
| F2 | a ruling record written at decision time, in the shape of `tests/evals/rulings.jsonl` | a ruling made through the tool validates as an eval case without editing |
| F3 | the promotion query: findings, refusal codes and ruling categories seen at least twice with no rule | on adopt1's export it returns a list a person can read in one screen |
| F4 | the rule ledger of section 11: schema, validator, and a view as a table | a row with no grounding or no `enforced_at` fails; a copy of adopt1's own ledger converts, and the rows that do not fit are listed by defect |
| F5 | the interview of section 11: question bank, which questions are answerable now, parked questions with their trigger | on a fresh scratch project round 0 fills the detected facts and round 1 asks at most seven questions; a question whose prerequisite is missing is parked, not asked |

## 11. The interview and the rule ledger (proposed by the operator 2027-01-01; design draft)
Section 10 first left a project's own rules to promotion alone. That was a gap. adopt1 wrote a rule ledger of 116 rows by hand, and 53 of them are definitions (how a value is determined). A definition is known before any incident, so it can never arrive by "seen twice". It has to be asked.

**What adopt1 shows** (read-only, 2027-01-01, counts only)
- Its ledger converged on eight columns with no guidance from mesh: id, rule, kind, where it is enforced, what happens on violation, grounding, when needed, current state. 110 of 116 rows have that shape. Kinds: definition 53, constraint 35, guardrail 13, display 9. The ledger is dated six weeks after init; the rules were first spread over about 290 decision entries.
- The init checklist has ten blanks. Five are still open six weeks later. Each of the five waited on something that did not exist at init (the code skeleton, an id the operator would supply later).
So the form is the ledger, shipped from the first day, and the interview must not be one sitting.

**The rule ledger** (one row = one `Rule` node of `docs/designs/knowledge-graph.md`, with the project-side attributes below)
| column | values | note |
|---|---|---|
| id | `BR-<area>-<n>` | never reused; a removed rule stays, marked removed |
| statement | one sentence | |
| kind | definition, constraint, guardrail, display | how a value is determined; a state that must not exist; who may not do what; shown, not blocked |
| enforced_at | function, action_check, store, query, test, gate, hook, forge_rule, procedure | `procedure` means nothing checks it. It is allowed and counted |
| on_violation | refuse, exception (accepted, counted, shown), show | |
| grounded_in | a decision, an incident, a source document with its locator, or an interview answer | required |
| case | one input that must pass and one that must be refused, or `judgment_only` | the case becomes the test. A row taken over from an existing ledger may have none; the validator counts such rows |
| status | proposed, accepted, removed | the decision |
| enforcement_state | planned, claimed (recorded as built, not seen), confirmed (seen in code or in a check) | whether the rule is actually held. Separate from the decision: the first conversion of adopt1's ledger (WO-0098) rejected 106 of 116 rows on a single status column that mixed the two |
| class, review trigger | A, B or C; what reopens it | P0 |

**Interview rules**
1. Facts are found by the agent and shown for confirmation. They are never asked.
2. A question is asked only when it can be answered. Otherwise it is parked with the event that reopens it.
3. Every question carries a recommended answer, worded so that "yes" accepts it.
4. A rule is asked for with a case. No case: `judgment_only`, or parked.
5. Every answer is stored as a ruling (unit F2). An answer that yields a rule also becomes a ledger row.
6. "Not decided yet" is a valid answer. Nothing is invented to fill a blank.
7. A round has at most seven questions. The interview is over when no answerable question is left.

**Rounds**
| round | when | content | lands in |
|---|---|---|---|
| 0 detect | init | stack, test and build commands, existing checks, layout, documents that look like rules, paths that look protected | config, shown on one screen |
| 1 frame | init | what must never happen (production data, money, messages to outside people, deletion, secrets); what done means; what the operator keeps and what is delegated; where the domain's rules live today; what went wrong before | guardrail rows, protected paths, verify commands, escalation categories, sources, incidents |
| 2 domain | when the first work item of an area is drafted | the agent drafts rows from the sources, by kind; the operator confirms or corrects a table and adds the cases | ledger rows |
| 3 promotion | a pattern shows a second time | one question | a ledger row or a recorded "no" |
| 4 review | a review trigger fires (P0) | "still true?" | status, or removal |

**Round 1 question bank (draft for the operator, 2027-01-02).** Seven questions. Each has a default the agent proposes from round 0, and a place the answer lands. Worded so that "yes" accepts the default.
| # | question | default the agent proposes | lands in |
|---|---|---|---|
| 1 | What must never happen without you? | the list round 0 found: writes to a production store, payments, messages to people outside, deletion of data, secrets in files | guardrail rows (`on_violation` refuse), protected paths |
| 2 | What does "done" mean for a piece of work here? | the commands round 0 found (tests, lint, type check, build), all exit 0 | the verify commands |
| 3 | Which decisions do you keep, and which may the agents take? | you keep: scope, money, anything under question 1, a reversal of an earlier decision of yours. Everything else is taken and shown | escalation categories, the digest |
| 4 | Where do the rules of this domain live today? | the documents round 0 found that read like rules, by name | sources for round 2 |
| 5 | What questions must the finished system answer? Five to fifteen. | a list drafted from the sources | acceptance cases; the scope of round 2 |
| 6 | What went wrong before, here or in a project like it? | none assumed | incident records, the first promotion candidates |
| 7 | Who or what is the authority when a rule is unclear? | you | `grounded_in` for later rows, the route of a parked question |
Question 5 comes from adopt1: it wrote such a list in its sixth week, after about 280 decisions, and its rule ledger followed the same day. Asked in the first week the list would have bounded which rules were needed. Its own open-question file is organised by the event that raised each group of questions (a decision, a requirements round, a data-model answer, a security gate, the first real-data load), which is the parked-question rule of this section seen from the other side.

**Who runs it.** The project's PM agent, with the interview skill of the companion plugin when it is installed, and the plain form otherwise. mesh supplies which questions are open and answerable, stores the answers and validates the ledger. mesh does not conduct the conversation.
