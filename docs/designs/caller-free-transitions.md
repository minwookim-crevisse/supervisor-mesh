# Transitions without a caller (phase 0, unit 0a of mesh on Orca)

> Status: DRAFT 2027-01-01 by the orchestrator. Not reviewed, nothing built.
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
- In adopt1, 82 refusals were recorded. By refusal code, 35 were evidence rules (verification failed 18, dependency unsatisfied 13, contract incomplete 4) and 30 were identity rules (not in table 13, unknown caller 8, event unproven 5, caller not PM 4); the other 17 are smaller codes not classified here. The evidence rules stay. Whether the 30 identity refusals stopped a wrong action or only a right action from the wrong pane is not known from the counts; a sample should be read before 0c.
- After this change the protection against an agent accepting its own unverified work is: the check is run by mesh, the result is recorded, and `main` needs the operator.

## Open
1. Read a sample of the 30 identity refusals in adopt1: wrong action, or right action from the wrong place.
2. The time limit for an unacknowledged order (11). Starting guess 20 minutes, the value the operator chose for the stall watch.
3. Slack in 20.
4. `fail` classes: keep the four, or collapse once no caller is limited to one.
