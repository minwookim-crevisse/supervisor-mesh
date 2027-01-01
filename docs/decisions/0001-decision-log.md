# Decision Log

> Single owner: the Orchestrator writes this. Others propose via their report file.
> This log OUTRANKS every other doc on conflict. Newest decision wins.

## DEC-0025 — mesh ships the frame and the defaults; each project fills in its own instances
- Date: 2027-01-01
- Status: accepted (operator)
- Context: mesh is to serve other projects as their rules and instruments while they develop under Orca. The question was whether this repo's own knowledge (its incidents, rules and eval cases) ships to them.
- Decision: mesh ships the frame: the work-item state machine, the verify gate, the merge criteria, the schemas and validators, the review procedure of DEC-0022, and P0 to P8 as defaults a project may review. A project's incidents, rules, eval cases and decisions are its own and are not shipped from here. A principle is accepted in a project only with an incident or measurement of that project.
- Consequences: a project fills its graphs by three paths, in this order of cost: capture (mesh records work as it happens, no hand writing), promotion (a finding or ruling seen a second time becomes a rule candidate tied to the records that ground it, accepted only with an enforcement point or marked as judgment), and a small seed at init (verify commands, roles, protected paths). Detail: `docs/designs/mesh-on-orca.md` section 10. This repo's knowledge graph stays a worked example, not a payload.

## DEC-0024 — Agents act on the forge under a separate machine account
- Date: 2026-12-31
- Status: accepted (operator created the account); step 1 of 3 done 2026-12-31 (the account is a write collaborator without admin rights); the `main` rule and the host token swap are not started
- Context: DEC-0021 puts the operator's approval at the merge into `main`. Under one OS user an agent can use any credential on the development host, and on that date the host held only the operator's own token, with admin rights on the repository. So the forge could not tell an agent from the operator.
- Decision: agents push and open requests as a separate machine account that has write access and no admin rights. The operator's account is the only one whose approval lets a change into `main`.
- Consequences: the boundary holds only when three things are true together: the machine account is a collaborator, `main` has a rule the machine account cannot satisfy or bypass by itself, and the operator's token is no longer on the development host. The third step is done last, after the develop flow and the fast gate exist (WO-0082, WO-0053); done first it would stop all shipping. Each step is the operator's own action. Until all three hold, DEC-0017 stays in force (approval typed in the Ship pane).

## DEC-0023 — Principles P1 to P8 accepted
- Date: 2026-12-31
- Status: accepted (operator)
- Context: `docs/conventions/principles.md` listed eight candidate principles, each with what it gives up, evidence from this repo or an adopting project, any outside origin, and its enforcement point. The orchestrator had advised waiting for the WO-0087 prototype before deciding P7; the operator accepted all eight now.
- Decision: P1 to P8 are accepted as written on that date. P1 to P3 are invariants, P4 to P8 defaults.
- Consequences: three accepted principles are not enforced by anything yet (P5, P6, P7), and P3 and P4 are enforced only in single cases. The principles file lists what each is owed; WO-0087 covers P7 and WO-0090 the rest. Until then they bind by instruction only, which P4 itself treats as the weaker form. Under DEC-0022 every one of them is re-checked when its trigger fires.

## DEC-0022 — First principle: knowledge, principles and rules are not permanent
- Date: 2026-12-31
- Status: accepted (operator)
- Context: principles borrowed from outside did not decide real conflicts here; rules bound to one tool broke on each release; a search of a large talk archive showed claims that contradict each other by model generation, by the speaker's context and by the speaker's interest. The operator first expected that learning many talks would raise quality, and concluded that knowledge has to be kept current instead.
- Decision: the first principle of the plugin is that knowledge, principles and rules are not permanent (P0 in `docs/conventions/principles.md`). The method is two loops kept running: the feedback loop from this repo and adopting projects (findings, incidents, eval results, rule-firing records), and pull from the outside talk archive through its MCP server when a decision is open or the archive has changed. The review cadence is itself under review: it starts from the proposal in `docs/designs/knowledge-graph.md` and is adjusted by how often a review changes something.
- Consequences: every principle and rule carries the date it was last checked and what triggers the next check. Only the review procedure changes or retires one; an agent never drops a rule in the middle of a task on the ground that rules are not permanent. Invariants (operator authority, stored formats) are reviewed too, and change only by the operator's decision.

## DEC-0021 — Branch and merge policy: operator approval only at the merge into main
- Date: 2026-12-31
- Status: accepted (operator); mechanism to be built (WO-0082), prerequisite WO-0053
- Context: every push went to `main` through the Ship session with an operator-typed approval (DEC-0017), more than ten times in one working period; all sessions shared one working tree (three cleanup excusals, deferred orders, hand-made path lists); `main` carried eight unreleased commits under the released version number; `make check` took about ten minutes and ran three times per change.
- Decision: (1) `main` holds releases only. Work happens on one branch per work item, cut from `develop`, each in its own worktree. (2) A work branch reaches `develop` through a pull request that merges automatically when the auto-approve criteria pass; no operator review there. (3) The operator's approval is required, and recognized, only for the merge of `develop` into `main` (a release). DEC-0017 is narrowed to that merge. (4) Gates are tiered: a fast deterministic gate on every pull request, a full gate on `develop` every night, the heavy gate (live end-to-end, full code audit, version bump) before the merge into `main`. (5) The policy ships in the plugin as a skill that installs and checks the mechanism (branch rules, the gate workflow, the criteria file and its evaluator); the criteria live in a machine-readable file, not in prose.
- Consequences: design `docs/designs/merge-policy.md`. Open: with one forge account, a rule "only the operator merges into main" cannot be enforced by the forge against an agent holding the same credential; until a separate agent identity exists it rests on the harness as DEC-0017 does today. The auto-approve scope widens or narrows by the revert rate of auto-merged pull requests and the eval agreement per decision category.

## DEC-0020 — Orca replaces projmux as the pane and orchestration layer; mesh becomes the law and the instruments
- Date: 2026-12-31
- Status: accepted (operator)
- Context: the operator stops using the projmux shell and moves to Orca, which already provides orchestration runs, tasks with dependencies, dispatch, a mailbox, supervised workers, worktrees, terminal read/send and decision gates (read from its CLI help on 2026-12-31; only `status` was run). Much of mesh 0.3.0 is transport and pane handling bound to projmux, and the screen-text code broke on every Claude Code update (2.1.329, 2.1.332, 2.1.354). The operator's goal: a software factory that ships no slop, with the operator out of development but still in context.
- Decision: (1) freeze the projmux-bound work: WO-0057, WO-0058, WO-0069, WO-0074 (closed with its interim report; the scratch project is removed) and WO-0078. (2) Keep tool-independent work: WO-0067, WO-0068, WO-0072, WO-0073. (3) mesh's direction is three layers: principles with an enforcement point each (law), factory metrics computed from records (instruments), and an eval set from past rulings used both to grant autonomy per decision category and to test whether a harness element can be removed (experiment). (4) Every harness element is classified as a product invariant (kept, grown) or a compensation for a model weakness (carries an expiry test). First deliverable: a harness inventory.
- Consequences: nothing ships from the frozen orders. Open check before any Orca adapter: whether an Orca decision gate can be resolved only by a human, whether an agent identity can be pinned, and whether human input is distinguishable from agent input. DEC-0017 (push approval typed by the operator) stays in force.

## DEC-0019 — PM handover to a new agent: one popup code, no re-pin prompt
- Date: 2026-11-28
- Status: accepted (operator), to be built as WO-0057 after WO-0056
- Context: a new PM agent needs four operator steps today (find its uid, type `re-pin <uid>`, have the PM run `mesh_init apply`, type the D113 code). An arena review (two runners and a cross-judge, checked against the code) found that the D110 `re-pin` prompt stops no same-user lead: keys sent with `tmux send-keys` pass the hook's ancestry, PM-count and session checks and the D123 human-origin proof. Only the operator-typed D113 code is a barrier a lead cannot pass alone. The prompt step also fails silently under load and fails closed if any prompt follows it. The D113 popup text is generic and the popup opens on the first client of the pane's session.
- Decision: design `docs/designs/pm-pin.md` (candidate 2, synthesized). The handover happens inside `mesh_init apply` only, when the pinned agent is not Running, exactly one live `role=pm` agent exists and the caller is it; the operator types the D113 code once. The handover popup names what it confirms (new uid and pane, old uid and phase) and opens only on a client whose current pane is the requesting pane. After an unconfirmed handover popup, no handover popup for 10 minutes in that project. Resuming the pinned agent stays the first recommendation and needs no handover.
- Consequences: spec rows D109, D114, D117(1), D120 (human re-pin prompt no longer required) and D113 (subject line, viewing client) are amended when WO-0057 is ordered. DEC-0017 is unchanged: the pin carries no push authority. Until WO-0057 ships, WO-0045 prints the current four steps exactly. Before the order, a live check that tmux can tell the client showing a pane.

## DEC-0018 — Finding intake: projects report plugin findings (D103 recorded, D136 designed)
- Date: 2026-11-25
- Status: accepted (operator)
- Context: D103 (2026-11-18) lived only in the spec table. It started finding intake as a project file because the MCP tools did not exist and adding them would have delayed 0.2.0; cadence, triage, reply and a data boundary were never designed, and the 2026-11-20 findings came from a transcript under separate ids.
- Decision: design `docs/designs/finding-intake.md` (spec D136). The project's `docs/reports/plugin-feedback.md` is the source of truth, written by its PM only; the plugin side pulls; one ledger `docs/reports/fleet-findings.md`; severity / kind / status axes; local path = file + projmux message, remote path = operator-approved GitHub Issue with a project alias; explicit fleet registry; collection is a repo-own script, not a shipped read-only tool; transcripts only on operator request.
- Consequences: D103's label-based `mesh_fleet_status` tool is dropped; the protocol runs by hand before `mesh_feedback` is built in 0.3.0.

## DEC-0017 — The operator approves a push in the Ship pane
- Date: 2026-11-19
- Status: accepted (operator)
- Context: the operator approved the 0.2.1 push in the PM pane; the PM relayed it; Claude Code's auto-mode classifier in the Ship session refused `git push` because a relayed peer message is not the session user's consent (0.2.0 had passed, so the outcome was not reliable). The operator then pushed by hand.
- Decision: the operator types the push approval in the Ship lead's pane. Ship reports the commit and the exact push command, waits for that approval in its own pane, then pushes (fast-forward only, no force, no tag). No permission allow rule for `git push` is added, so the human confirmation stays enforced by the harness, not only by documents. If a push is still denied, Ship stops and reports.
- Consequences: `agents/role-lead-ship.md` and `agents/pm-orchestrator.md` state it; the PM tells the operator which pane and what to type when a release is ready.

## DEC-0016 — A worker is its lead's in-process subagent (core principle)
- Date: 2026-11-19
- Status: accepted (operator: a core principle of supervisor-mesh)
- Context: the methodology said only "a lead supervises a same-role worker" and never said what a worker is. Leads read projmux's generic guidance ("create agents with projmux, not provider subagents") and diverged: backend and QA used subagents, security and the first designer run made separate panes. Separate panes cost a trust prompt, registration, message round trips (with live size and broker-capacity failures), window slots and manual cleanup, and put the lead's verification one message hop away from the output.
- Decision: a worker is an in-process subagent of its lead's session. The lead briefs it, receives the output directly, verifies it and sends rework to it. A separate projmux agent for a worker is an exception the PM must request in the order (work of many hours, or work the operator must watch). The PM and the role leads stay separate sessions; workers do not. Stated in the role-lead invariant block (template and every shipped lead), `docs/core/methodology.md`, `AGENTS.md`, `templates/AGENTS.md`, `agents/pm-orchestrator.md`, the dispatch header that `work_dispatch` prepends (`mesh/dispatch.py`, spec D126) and the `dispatch` and `run` skills.
- Consequences: projmux's generic "use projmux agents" guidance applies to the PM and to cross-role agents, not to workers. Existing separate worker panes are retired after review.

## DEC-0015 — Companion install on operator approval (supersedes DEC-0003 in part)
- Date: 2026-11-18
- Status: accepted
- Context: the MCP server (0.2.0) should make a new project ready in one pass; the operator asked that pstack, mattpocock-skills and gstack be installable when the MCP server is set up.
- Decision: companions stay unbundled (DEC-0003 kept), but `mesh_init` may install pstack and mattpocock-skills at project scope after an operator approval that names the install (spec D88, D85). gstack is not a Claude plugin: init prints its install command only. mesh never changes user scope.
- Consequences: DEC-0003's "init only detects" no longer holds for these two plugins; other companions are still detect-only. Unpinned marketplace sources are an accepted risk; installed versions are recorded.

## DEC-0014 — One standard minimum layout, built by init and dogfooded here
- Date: 2026-10-19
- Status: accepted
- Context: this repo grew hand-made coordination folders (`docs/work-orders/`, `docs/reports/`, `docs/designs/`, `docs/qa/`, `docs/tracker.md`) that init does not create and AGENTS.md did not list, so a new project would not know where these belong.
- Decision: the layout in design §E1b is the single standard. `mesh init` creates it in every project (WO-0010); this repo follows it now. `docs/qa/` is merged into `docs/reports/`.
- Consequences: AGENTS.md lists the layout; the docs-drift check is extended to verify it; historical reports keep their old path citations (the move is noted in AGENTS.md).

## DEC-0013 — Re-run the eng review on the expanded design
- Date: 2026-10-19
- Status: accepted
- Context: the knowledge-bundle gap analysis widened 0.2.0 scope (state machine, Slack task linkage, role profiles, knowledge writes).
- Decision: the expanded scope goes into `docs/designs/pm-led-onboarding.md` first; `/plan-eng-review` then reviews the whole design again. Earlier ledger answers D2–D6 are carried forward unless the new scope contradicts them; D7/D8 are reopened by DEC-0010.
- Consequences: WO-0009..0015 are not dispatched until that review completes.

## DEC-0012 — First application target is a test project
- Date: 2026-10-19
- Status: accepted
- Context: the requirements say the first supported stack follows the first real application.
- Decision: the stage-1 end-to-end flow is proven on a throwaway test project (not a customer project); stack limited to what that project uses.
- Consequences: rules generalise only after a second project re-applies them (stage 3).

## DEC-0011 — Knowledge lives in an external Git-backed Vault; `mesh` is the only writer of project records
- Date: 2026-10-19
- Status: accepted
- Context: the operator keeps the shared knowledge bundle in Obsidian; cross-project experience must stay comparable without mixing project data into this repo.
- Decision: an external Obsidian Vault, managed as a Git repository. Each project configures its Vault path and project folder in `.mesh/` config. `mesh` writes session, failure and decision records to that folder only after a gate passes, and checks the target file hash before writing so human edits are never overwritten. Common knowledge is promoted only by human review.
- Consequences: agents get Vault read access via `--add-dir`; the Vault path is per machine; this repo's scrub rules are unchanged.

## DEC-0010 — `.mesh/state.json` is the source of truth for work state; stage 1 state machine is plain stdlib code
- Date: 2026-10-19
- Status: accepted (reopens eng-review D7/D8; keeps DEC-0009 stdlib rule)
- Context: attempts, evidence links, retry limits and locks do not fit a hand-edited Markdown table.
- Decision: work items, attempts, transitions and evidence live in `.mesh/state.json`, written only by `mesh`. `docs/tracker.md` becomes a generated, read-only view. The stage-1 state machine is stdlib Python behind a small interface; LangGraph is evaluated in stage 2 (checkpoint / interrupt / resume) and may replace the engine without changing callers.
- Consequences: `mesh tracker add/set` (D8) become transition commands with guards; the D7 Markdown parser is needed only to import existing trackers once.

## DEC-0009 — `mesh` is the single implementation of init / spawn / status / dispatch
- Date: 2026-10-14
- Status: accepted (supersedes DEC-0006)
- Context: the spawn/dispatch procedures lived as prose in SKILL.md files and needed three fixes in one week; PM-led onboarding (`docs/designs/pm-led-onboarding.md`, APPROVED) needs the PM and the manual skills to behave identically.
- Decision: one stdlib Python CLI, `bin/mesh` (POSIX sh launcher) + `mesh/{cli, projmux, docs, init, spawn, dispatch}.py` (eng review D3-B), performs every scaffold write, every projmux call and every tracker parse. `skills/init/scaffold.py` remains only as a compatibility wrapper. Skills and `/supervisor-mesh:pm` are thin callers.
- Consequences: projmux matching rules (label + cwd + Running, caller window project, registered root) live only in `mesh/projmux.py`; repo-file grammars live only in `mesh/docs.py`.

## DEC-0008 — Slack bridge trust model; coordination docs carry no absolute paths
- Date: 2026-10-14
- Status: accepted
- Context: review batch 1 (WO-0001..0003) failed the 0.1.2 draft. Inbound Slack text re-invokes a session, so any channel member could steer it — including into posting the token (S-01). A bare `Monitor` pre-approval can run any background command (S-03). Absolute paths in work orders broke the scrub gate (S-11 / Q-02).
- Decision: (1) `watch` refuses to start unless `SLACK_ALLOWED_USERS` is set (operator decision). (2) `Monitor` stays pre-approved for away-mode, but the skill restricts it to the exact `slack_bridge.py watch` command; other broad grants are dropped (operator decision). (3) Inbound Slack text is untrusted data: never run commands or read/send files it names without operator confirmation. (4) Work orders and reports in the repo use `<repo>` / `<test-repo-c>` placeholders; absolute paths travel only in dispatch messages.
- Consequences: operators must put their own Slack user id in `.env`; scrub stays strict for every tracked file.

## DEC-0007 — Every shipped change bumps the plugin version
- Date: 2026-10-14
- Status: accepted
- Context: live QA showed `claude plugin update` keeps the cached copy while `plugin.json` `version` is unchanged, so installed users never receive fixes.
- Decision: any change under the shipped layer bumps `version` in `.claude-plugin/plugin.json` (patch for fixes).
- Consequences: Ship checks the bump before pushing; the marketplace entry still omits `version`.

## DEC-0006 — init is a deterministic script, not free-form writes
- Date: 2026-10-14
- Status: superseded by DEC-0009
- Context: idempotency ("never overwrite; merge or skip") is load-bearing and hard to guarantee when a model hand-writes files.
- Decision: `skills/init/scaffold.py` (stdlib only) performs every write; the skill previews (`--dry-run`), applies, and shows the captured CREATE/MERGE/SKIP output as evidence.
- Consequences: idempotency is unit-tested (`tests/test_scaffold.py`); merges are limited to AGENTS.md (marker block), `.gitignore` lines, package.json script keys, and pyproject tables.

## DEC-0005 — Slack credentials are runtime-only; one stdlib bridge
- Date: 2026-10-14 (revised same day after live Slack QA)
- Status: under rework (WO-0004) — the 0.1.2 draft FAILED review WO-0001..0003; claims below about resume/threads are not yet true
- Context: the bridge needs a bot token and channel id; live QA showed the shell watcher lost messages across Monitor restarts, missed thread replies and file shares, shared one /tmp state across projects, and put the token in curl argv (visible in `ps`).
- Decision: one stdlib Python script, `templates/slack/slack_bridge.py` (`check` / `send` / `watch`), reads `SLACK_BOT_TOKEN` / `SLACK_CHANNEL_ID` from the project's local `.env` at runtime and sends the token only as an HTTP header. The watcher keeps per-project+channel state, resumes after restarts (capped backlog), follows threads and pagination, and tags every line with the sender id.
- Consequences: `tests/test_slack.py` runs the real script against a stateful mock Slack API; `scripts/scrub.sh` fails on any token literal.

## DEC-0004 — Recursion guard for the dogfood harness
- Date: 2026-10-14
- Status: accepted
- Context: `templates/` and `docs/core/` intentionally contain `<...>` placeholders and forbidden-name example strings.
- Decision: repo GC and lint exclude `templates/` and `docs/core/`.
- Consequences: those directories are covered instead by component tests (manifest/skill/agent checks) and the scrub gate.

## DEC-0003 — Third-party skills are companions, never bundled
- Date: 2026-10-14
- Status: accepted; superseded in part by DEC-0015 (install on operator approval)
- Context: bundling spec/review/discipline skills from other plugins risks forks, drift and license issues.
- Decision: README documents them as companion plugins; `init` only detects and points to them.
- Consequences: this plugin implements only harness-specific wiring and the spec → scaffold hand-off.

## DEC-0002 — Project-added roles live in the project
- Date: 2026-10-14
- Status: accepted
- Context: roles added inside the installed plugin would be lost on plugin update.
- Decision: `add-agent` stamps `templates/agents/role-lead.md` into `<project>/.claude/agents/`; spawn-roles/dispatch discover plugin and project agents.
- Consequences: every role lead inherits the invariant block byte-for-byte (`tests/test_components.py`).

## DEC-0001 — One repo = marketplace + plugin
- Date: 2026-10-14
- Status: accepted
- Context: simplest distribution for a single plugin.
- Decision: `.claude-plugin/marketplace.json` lists one plugin with `source: "./"`; the marketplace entry omits `version` pre-release.
- Consequences: `claude plugin marketplace add <owner>/supervisor-mesh` then `claude plugin install supervisor-mesh@supervisor-mesh`.
