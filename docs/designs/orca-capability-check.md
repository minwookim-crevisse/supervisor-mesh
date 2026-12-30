# Orca capability check for mesh enforcement (DEC-0020)

> Status: first pass 2026-12-31 by the orchestrator. Read-only: CLI help, the bundled orchestration guide (`orca skills get orchestration --full`) and one refused call. Nothing was created in Orca. Orca CLI as installed on this host on that date.

## Questions and answers
| # | question | answer | evidence | confidence |
|---|---|---|---|---|
| 1 | Can an agent identity be pinned so another same-user process cannot claim it? | No, not by the CLI. The caller names itself with `--from <handle>` or the `ORCA_TERMINAL_HANDLE` variable. | The refusal `no_active_sender_terminal` says: pass `--from` with your own terminal's handle, "another pane's handle would act on its mailbox". | read from the CLI's own text, not exercised |
| 2 | Can a decision gate be resolved only by a human? | No evidence of it. `gate-resolve` takes `--id`, `--resolution` and the same self-named `--from`. The guide tells the coordinator agent to answer a worker's question itself when the answer follows from the task, and to ask the user otherwise. That is a convention in prose. | `orca orchestration gate-resolve --help`; guide section "When Orca wakes you". | read, not exercised |
| 3 | Is human input distinguishable from agent input? | Unknown. `terminal send` and `agent send` exist for agents; no provenance field was found in the help or the guide. | absence in the texts read | unknown: needs a run inside an Orca terminal |

## What this means for mesh
- Orca's gate is a coordination device, not an authority boundary. Under the same OS user, a mesh rule of the form "only the operator may approve" cannot rest on an Orca gate or an Orca handle.
- The authority boundary has to come from somewhere a same-user agent cannot reach: separate credentials per role (for example a protected branch and a separate agent identity on the forge), or an out-of-band confirmation channel as D113 was.
- Orca can carry transport, tasks, worktrees and supervision. mesh keeps the record, the verify gate, the principles and the metrics. Identity for mesh's own tools needs a new design; the handle alone is a claim.

## Not done
- No Run, task or gate was created. This session runs outside an Orca terminal (no handle), and Orca has no per-item delete, only `orchestration reset`.
- Question 3 and a live confirmation of 1 and 2 need a session inside an Orca terminal.
