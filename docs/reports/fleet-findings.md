# Fleet findings ledger (D136)

> Single owner: the supervisor-mesh PM. One row per plugin finding, keyed by project alias + PF id. Each project's own `docs/reports/plugin-feedback.md` is the source of truth; this ledger tracks triage and the answer. Plugin-level facts only (DEC-0018).
> Axes: severity P0-P3 · kind bug/gap/docs/ux · status new / accepted (D, WO) / duplicate / wont-fix / needs-info / shipped (version).
> Aliases: `pilot` = the 0.1.2 test-bed project; `adopt1` = the first real adoption project (2026-11-20).

| project | PF | sev | kind | finding | status | answer |
|---|---|---|---|---|---|---|
| pilot | PF-001 | P1 | bug | audit invariant passed while checking 0 modules (false PASS) | shipped 0.2.0 (part) | D92 `fail_if_output`; the "zero checked = FAIL" audit template rule is a 0.3.0 follow-up, and the `tsPreCompilationDeps` default and version check have no decision yet |
| pilot | PF-002 | P1 | bug | projmux message sends failed (5) and one size-limit refusal | shipped 0.2.0 | D93 dispatch retry, 4096-byte refusal |
| pilot | PF-003 | P2 | gap | parallel items collided on a shared environment | shipped 0.2.0 (part) | D94 overlap warning only; enforced serialization is a 0.3.0 follow-up |
| pilot | PF-004 | P1 | bug | a finished worker never reached its lead | shipped 0.2.1 | D102, then DEC-0016 / D126 (worker = in-process subagent) |
| pilot | PF-005 | P2 | gap | init added eslint/ts-prune scripts without installing or naming the tools | accepted | 0.3.0 follow-up "init installs the lint devDependencies" |
| pilot | PF-006 | P2 | bug | companion check reported gstack missing | shipped 0.2.0 | gstack detection fix (WO-0022) |
| adopt1 | PF-001 | P0 | bug | init left `[verify]` empty, so nothing could close (A1) | accepted | D131, WO-0042 (lead PASS, live check WO-0043 pending) |
| adopt1 | PF-002 | P1 | bug | verify hash pinned at start, editing commands invalidated ready items (A2) | accepted | D131, WO-0042 |
| adopt1 | PF-003 | P1 | bug | `work_new` accepted an unknown type; 7 items cancelled (A3) | accepted | D132, WO-0042 |
| adopt1 | PF-004 | P1 | ux | spawn-roles put more than 4 panes in one window; raw tmux moves desynced projmux (A4) | accepted | D133, WO-0042 |
| adopt1 | PF-005 | P1 | ux | no guidance on order; PM readied items before any lead existed (A5) | shipped to main 82e245e (0.3.0 pending) | D135 / WO-0045 (onboarding stages) |
| adopt1 | PF-006 | P2 | gap | `.mesh/state.json` tracked but always dirty, no policy (A6) | accepted | D134, WO-0042 |
| adopt1 | PF-007 | P3 | ux | no git author in a fresh repo (A7) | accepted | D134, WO-0042 |
| adopt1 | PF-008 | P3 | ux | plugin installed after the PM pane started needed `/reload-plugins` (A8) | accepted | D135 / WO-0045 |
| adopt1 | PF-009 | P1 | ux | a closed PM pane recreated as a new agent lost pin and context; hint names re-pin only (A9) | shipped to main 82e245e (0.3.0 pending) | D135 / WO-0045 (resume first); handover cut to one popup code by DEC-0019 / WO-0057 |
| adopt1 | PF-010 | P1 | gap | `mesh_status` lists leads by role without their agent uid; the PM searched old transcripts to find the ship uid (2026-11-25) | shipped to main 82e245e (0.3.0 pending) | D137, WO-0045 |
| adopt1 | PF-011 | P2 | ux | dispatch takes three calls (`work_new`, `ready`, `work_dispatch`) and ids are sequential, so a draft was created just to keep numbers aligned (2026-11-25) | accepted | D138, WO-0047; today: any file name through `scope.work_order` |
| adopt1 | PF-012 | P2 | gap | a Ship commit order needs per-file `git hash-object` fingerprints computed and compared by hand; replies need the uid and `--reply-to` assembled by hand; leads asked Ship for commits directly (2026-11-25) | accepted | D139 and D140 text, WO-0047; D140 guard, WO-0048 |
| adopt1 | PF-013 | P1 | gap | no built-in enforcement of PM routing and commit requests; the project wrote its own guard (2026-11-25) | accepted | D140, WO-0048 (threat model adds same-account forgery and the SendMessage tool) |
| adopt1 | PF-014 | P2 | bug | the operator-event hook records subagent hand-backs and task notifications as operator events; cite-time proof still requires origin human (2026-11-26) | accepted | WO-0049 F5 (PM read `mesh/cli.py` `operator_prompt`) |
| adopt1 | PF-015 | P1 | ux | `pane_command` never succeeded: a typed slash prompt and mid-turn prompts are `event_unproven`, a P-id after another prompt is `event_not_bound` (2026-11-26) | shipped 0.2.2 | WO-0049 F1-F3 (PM checked transcript shapes and `mesh/layers.py` `_prompt_text`) |
| adopt1 | PF-016 | P1 | bug | `pane_command` reads Claude Code's dimmed prompt suggestion as a dirty input box (`pane_not_idle`) (2026-11-26) | shipped 0.2.2 | WO-0049 F4 (`mesh/tmux.py` capture without -e) |
| adopt1 | PF-017 | P2 | bug | `work_dispatch` of a long order fails `provider-prewrite-refused` four times while short messages to the same lead deliver (2026-11-27, high load) | accepted | WO-0061: the dispatch result names the refusal reason and offers a short pointer message (order path + item id); load side in WO-0052. The PM saw the same refusal on a long message 2026-11-27 |
| adopt1 | PF-018 | P2 | gap | a PM restart produced a new projmux agent in the same pane; pin lost, tools refused (2026-11-28) | duplicate (PF-009) | WO-0045 resume-first hint (on main), DEC-0019 / WO-0057 one-code handover |
| adopt1 | PF-019 | P1 | bug | after a plugin upgrade, lead panes still run the old MCP server; its strict loader rejects the new optional field (`Proposal.at`) as `state_corrupt` (2026-11-28) | accepted | WO-0062, before the 0.3.0 release: the loader keeps unknown OPTIONAL fields readable or refuses with a clear version-mismatch code naming the plugin versions; the upgrade text says restart every pane. PM checked `mesh/model.py:1020` |
| adopt1 | PF-020 | P1 | gap | mesh never says where worktrees go; leads and workers used the `/tmp` scratchpad and a reboot (systemd-tmpfiles) deleted uncommitted work (2026-11-30) | accepted | WO-0063: durable worktree root in the dispatch header and role-lead texts (never `/tmp` or a scratchpad), `mesh_status` warns on a running item under `/tmp`; patch snapshots for long attempts. Same lesson recorded by the plugin PM on 2026-11-1x |
| adopt1 | PF-021 | P1 | bug | `work_dispatch` blocked the PM 4 h with no answer after four `provider-prewrite-refused` sends (2026-12-02) | accepted | WO-0061 gains a total time bound: return ok:false with the pending action within ~60 s, never block |
| adopt1 | PF-022 | P3 | docs | `work_transition` fail args (cls, reason, evidence shape) not in the tool description (2026-12-02) | accepted | WO-0067: every verb's args carry enums and types in the tool schema |
| adopt1 | PF-023 | P2 | bug | dependent items landed in one commit cannot submit (base = start-time HEAD = the commit) (2026-12-02) | accepted | WO-0068: design first (start with a base commit, or a "lands together" depends mode) |
| adopt1 | PF-024 | P3 | bug | projmux `provider-prewrite-refused` drops messages (escapes, sometimes none) (2026-12-03) | accepted (projmux upstream) | the plugin PM sees the same; mesh side: WO-0061 retry and pointer fallback; report to projmux with PF-025/026/029 |
| adopt1 | PF-025 | P2 | bug | lead-to-PM reports failed three times for three reasons (stale reply route, handoff persist, lease probe) (2026-12-04) | accepted (projmux upstream) | as PF-024 |
| adopt1 | PF-026 | P2 | bug | delivery failures under load again (2026-12-06) | duplicate (PF-025) | as PF-024 |
| adopt1 | PF-027 | P2 | bug | gstack devex-review refused on bun 1.3.12 (2026-12-07) | wont-fix (environment, resolved by the project 2026-12-17) | not a plugin fact |
| adopt1 | PF-028 | P3 | bug | arena runner subagent Write of report.md refused by the harness (2026-12-07) | wont-fix (third-party pstack skill) | runners hand back text, the lead saves it; the plugin PM uses the same pattern |
| adopt1 | PF-029 | P3 | bug | `provider-prewrite-refused` with no backslash or dollar in the body (2026-12-07) | duplicate (PF-024) | as PF-024 |
| adopt1 | PF-030 | P1 | bug | after a restart and a raw pane move, a lead had no registration lease and relaunch was refused (2026-12-17) | accepted | WO-0069: dead or lease-less lead detection in `mesh_status` with the recovery steps; never move panes with raw tmux (the plugin PM reproduced it 2026-12-21: a moved pane becomes "foreign" in projmux); projmux upstream: no command moves an agent between windows |
| adopt1 | PF-031 | P1 | bug | a dead ship pane: resume refused because the agent is still Running (2026-12-17) | accepted | WO-0069, with PF-030 |
| adopt1 | PF-032 | P2 | gap | `tracker_render` copied a deploy URL from a goal into the tracker (2026-12-17) | accepted | WO-0070: render replaces hosts and URLs in goal text with a label |
| adopt1 | PF-033 | P1 | bug | a lead session forked to background; messages showed delivered but never reached the conversation (2026-12-17) | accepted | WO-0071 (liveness): delivered without a transcript entry within N min is a stall signal |
| adopt1 | PF-034 | P1 | gap | state root as config, outside the repo; approval proofs separate from the work record (2026-12-21) | accepted, needs a decision | WO-0072: reverses D134 (state.json tracked) and touches D111; design and DEC first |
| adopt1 | PF-035 | P0 (project) | gap | a lead stopped 3 days on a spend limit and nobody saw it: no cause-independent stall watch (2026-12-21) | accepted | WO-0071: liveness watch for running/verifying items from the lead's last transcript activity, cause text shown, PM and operator alerted; design first (mesh has no daemon today) |
| adopt1 | PF-036 | P2 | gap | role-to-role requests as a recorded queue, PM decides only (2026-12-21) | accepted, needs a decision | folded into WO-0047 (D138-D140 redesign) |
| adopt1 | PF-037 | P2 | gap | enforce roles with per-role credentials instead of command-text guards (2026-12-21) | accepted, needs a decision | folded into WO-0048 (threat model first) |
| adopt1 | PF-038 | P1 | gap | per-agent blocked state as a machine-readable signal (2026-12-21) | accepted | WO-0071, with PF-035 |
| adopt1 | PF-039 | P2 | gap | no state for work held by a decision: a held item stays `running`, the PM has no verb to take it back (2026-12-21) | accepted, needs design | WO-0073: `pause(reason)` / `resume` PM verbs; a new phase changes the state model (formal model DESIGN_SHA256) and the schema (D142 bump); liveness skips paused items |

Migrated 2026-11-25 from the pilot's own file (PF-001..006) and from `docs/reports/2026-11-20-adoption-feedback.md` (A1-A9 → adopt1 PF-001..009). adopt1 PF-010..012 come from that project's PM reply to its operator on 2026-11-25 (read on operator request).
