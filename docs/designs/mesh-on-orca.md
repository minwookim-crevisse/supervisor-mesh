# mesh on Orca (design draft)

> Status: DRAFT 2026-12-31 by the orchestrator. Not reviewed, nothing built.
> Rests on DEC-0020 (Orca replaces projmux as the pane layer), DEC-0021 (operator approval only at the merge into main), DEC-0022 (nothing is permanent) and DEC-0023 (P1 to P8).
> Facts about Orca come from the CLI help and the bundled guides (`orca skills get orchestration`, `orca-cli`, `orca-plugin-authoring` with its `recipes` and `events` references) as installed on this host on that date. Read-only: nothing was created in Orca. A row marked **live** has to be confirmed inside an Orca terminal before anything is built on it.
> Assumed default, not yet a decision: section 3.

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

## 3. What a project gets (assumed default)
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
1. Section 3 (frame and defaults) as the shipping model.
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
