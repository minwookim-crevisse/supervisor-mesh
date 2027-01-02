# Transitions without a caller (phase 0, unit 0a of mesh on Orca)

> Status: DRAFT 2027-01-01 by the orchestrator; refusal counts corrected 2027-01-02. Code-side review done 2027-01-02 with unit 0b (WO-0107). Of phase 0, only 0b is built.
> Rests on `docs/designs/mesh-on-orca.md` (sections 4.2, 4.3, 9), DEC-0021, DEC-0024, DEC-0025, and the survey `docs/reports/WO-0094-qa.md` (appendix B lists the 23 behaviours with file and line).
> Counts from a project that has run on mesh since 2026-11 ("adopt1", read-only, 2027-01-01): 143 work items, 908 history rows, 131 verify runs, 82 refusals.

## The rule this table follows
1. A state change is accepted because of evidence mesh produced itself, or it is a plain record. It is never accepted because of who called (P1).
2. Nothing hard to reverse may depend on a signal from inside the development host. Under one OS user any agent can produce that signal. The operator's authority exists in one place: the approval of a request into `main` on the forge (DEC-0021, DEC-0024).
3. A name given by the caller is kept as a record (who said they did it). It is never a key to anything.

## Verbs
| verb | today: who may | after: what is required | kind |
|---|---|---|---|
| `new` | PM | the contract validates and the type is known | evidence |
| `ready` | PM | the contract is complete; the repro fails at the base commit (mesh runs it) | evidence |
| `dispatch` | PM, and one live lead of the role | the item is ready; the order file's hash is recorded; Orca delivers the file | record |
| `start` | own lead, and the lead is live | the item has a recorded order; the caller's name is recorded as the attempt's lead. This is also the acknowledgement of the order | record |
| `submit` | own lead | the commit exists and descends from the attempt's base (git facts) | evidence |
| `verify` | own lead | a verification record mesh ran: every command passed | evidence |
| `fail` | own lead or PM, class limited by caller | a recorded claim with its class; no class is reserved to a caller | record |
| `close` | PM | the item is verified and its close gates hold | evidence |
| `revise`, `reassign`, `split`, `unblock`, `reject`, `ack`, `cancel` | PM | the phase precondition of the row; the change is recorded and shown in the digest | record |
| `reply` | PM, with a proven operator event | a note attached to the item. It carries no authority and unblocks nothing by itself | record |
| `override` | operator (proven event, popup code) | **removed** | |

`override` forced a phase with no evidence, so with rule 1 it has nothing to stand on. Used 0 times in adopt1's 908 history rows (`reply`: 0 as well). An item that cannot pass its check has three honest ways out: fix the check (a reviewed change), cancel it and open a new item, or ship it unverified. The third stays possible and visible: the item is not `verified`, so the release request into `main` lists it, and the operator's approval there covers it knowingly.

## The 23 behaviours
Numbers follow the survey's table. Disposition: **dropped**, **record** (kept without authority), **moved** (to Orca or to the forge), **replaced** (by something mesh produces).
| # | behaviour | disposition | what stands in its place | check |
|---|---|---|---|---|
| 1 | caller identity from the calling pane | record | a self-given name in history | no tool refuses on it |
| 2 | ancestry check of the server process | dropped | | |
| 3 | PM pin | moved | operator authority at the forge | an agent identity cannot merge into `main` (phase 1) |
| 4 | PM handover and re-pin | dropped | there is no pin to hand over | |
| 5 | operator-event recording hook | dropped | operator answers are notes (`reply`); approval is the forge's | |
| 6 | transcript proof of an operator event | dropped | | |
| 7 | confirm popup | moved | forge approval for code; an operator-run command for host-level acts (13) | |
| 8 | reaping confirm directories | dropped | goes with 7 | |
| 9 | role gates in the transition table | replaced | the verb table above; who submitted and who verified are recorded, and an item where both names match is reported | the report lists such items |
| 10 | work-order delivery into a lead's pane | moved | Orca delivers the order file; mesh records its hash | |
| 11 | lead-presence facts for dispatch, start, fail | replaced | acknowledgement: an order with no `start` after a set time is a stall. No presence lookup | a recorded order without `start` appears in the stall list after the limit |
| 12 | `pane_command` | dropped | Orca owns terminals. Guarding one agent typing into another's terminal is an Orca hook, if the live check L6 holds | |
| 13 | operator gate on `companions_install` | moved | the tool only reports what is missing; installing is a command the operator runs | the tool has no install path |
| 14 | `override` | dropped | see the verb table | |
| 15 | `reply` as a proven operator answer | record | a note | |
| 16 | PM session-change detection | dropped | context is the agent CLI's concern | |
| 17 | leads, presence and PM fields in `mesh_status` | replaced | the operator digest (state only) | |
| 18 | stall hints in `mesh_status` | replaced | 11, plus Orca's status event if L3 holds | |
| 19 | liveness watch from transcripts and screen text | replaced | 11, plus Orca's status event if L3 holds | |
| 20 | stall alert: pane marker, attention toggle, PM self-message, Slack | replaced | a line in the digest. Slack only where a project configured it (undecided) | |
| 21 | per-user timer for the watch | dropped | 11 is evaluated on any mesh call and by the digest; an Orca schedule may call it | |
| 22 | deny rules around the hook command | dropped, except one | the deny on writing the state, event and refusal files stays: it protects evidence | the deny rule is still installed |
| 23 | caller's name recorded as the attempt's lead | record | as 1 | |

Totals: dropped 10, record 3, moved 4, replaced 6.

## What gets weaker, stated plainly
- A same-user agent can already edit files and call any tool. The identity checks raised the cost of doing so by mistake; they did not stop a determined agent. Removing them removes that friction in both directions.
- In adopt1, 82 refusals were recorded. Read row by row on 2027-01-02 (this corrects the first count, which put 30 under identity): 35 are evidence rules (verification failed 18, dependency unsatisfied 13, contract incomplete 4); 13 are phase rules (`not_in_table`: the caller was the right one, PM or the item's own lead, and the phase was wrong, such as a dispatch on a draft); 18 are identity rules (unknown caller 8, operator event unproven or unbound 6, caller not the pinned PM 4); the other 16 are smaller codes. The evidence rules and the phase rules stay.
- What the 18 identity refusals stopped, from the history that follows each one:
  - unknown caller, 8: in 7 the same verb succeeded afterwards from a labelled caller of the right role (5 within 10 minutes, 2 within an hour); 1 (`ack`) never did. For the 4 `new` refusals the match is "some item was created soon after", which is weak.
  - operator event unproven or unbound, 6: all on `pane_command`, a tool this design drops (behaviour 12).
  - caller not the pinned PM, 4: all on `mesh_init`, the pin this design drops (behaviours 3 and 4).
  - So the sample shows no identity refusal that stopped a wrong action: 7 read as the right action from an unlabelled session, 10 protect things that are being removed, 1 is unexplained. The records cannot show intent; this is what followed, not why.
- After this change the protection against an agent accepting its own unverified work is: the check is run by mesh, the result is recorded, and `main` needs the operator.

## Code-side review (WO-0107, 2027-01-02)
The backend lead compared the 34 rows with the code at 759d090: 30 match. Report: `docs/reports/WO-0107-backend.md` section 6. What 0c has to build or settle, because the code does not do it today:
| point | the code today | consequence for 0c |
|---|---|---|
| order hash (`dispatch`, 10) | mesh sends a pointer message and hashes that message, not the order file (`mesh/dispatch.py`, `mesh/state.py`) | 0c hashes the order file's contents; an edited order is then visible |
| `start` needs a recorded order | no guard reads it: a lead can start an item that was never dispatched | a new guard, and the first evidence rule 0c adds |
| caller's name is never a key (rule 3, 23) | the attempt's lead uid is a key in two places: the PM's `fail` liveness guard and the `parent_run_due` trigger | both need another key before the name becomes a plain record |
| unanswered order (11) | it exists as `dispatch_unanswered`, needs a live lead, default 15 minutes; 20 is the liveness watch's default | reuse it without the presence lookup; one limit, not two |
| `override` | there is no separate operator caller: a PM caller plus the popup stands for the operator | nothing to migrate when it is removed |
| `submit` | the descent check is skipped when the attempt has no base commit | 0c records a base on every `start`, so the check always runs |
| digest; release request listing unverified items | absent | not 0c; the digest is its own unit |

## Open
1. Closed 2027-01-02: all 18 identity refusals in adopt1 were read, see above. Unit 0c may proceed on this point.
2. The time limit for an unacknowledged order (11). The code has 15 minutes for this case and 20 for the liveness watch (the operator's choice). Proposed: 20 for both.
3. Slack in 20.
4. `fail` classes: keep the four, or collapse once no caller is limited to one.
