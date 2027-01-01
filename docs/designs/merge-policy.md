# Branch and merge policy (DEC-0021, WO-0082)

> Status: DRAFT 2026-12-31 by the orchestrator. Decided by the operator: approval only at the merge into `main`; no operator review on `develop`; auto-approve by criteria; ships as a plugin skill. The criteria and thresholds below are proposed defaults.

## Branches
| branch | holds | who merges | gate |
|---|---|---|---|
| `main` | releases only; equals what installed projects run | the operator approves the merge of `develop` | heavy gate + release digest |
| `develop` | integrated, auto-approved work | automatic when the criteria pass | fast gate per pull request; full gate nightly |
| `wo-<id>-<slug>` | one work item, one worktree under the durable root | its author pushes and opens the pull request | none to push |

## Gates
| gate | when | contents | budget |
|---|---|---|---|
| fast | every pull request head commit | lint, types, schema fingerprint, scrub, doc and structure drift, unit tests of the fast tier | 3 minutes |
| full | `develop`, nightly and on demand | every test including the slow tier, code-quality metrics with their trend | none |
| heavy | before `develop` merges into `main` | live end-to-end run, full code audit, version bump, release digest | none |

A gate result is bound to the commit it ran on and is reused, never re-run, for the same commit.

## Auto-approve criteria (all must hold; evaluated by a script, not by a reader)
| # | criterion | check |
|---|---|---|
| C1 | fast gate green on the head commit | gate record for that commit |
| C2 | one work item per pull request, and the item is in `verifying` | item id in the branch name and in the state file |
| C3 | proof of change: for a `feature` or `bug` item, at least one test added or changed by the pull request fails on the merge base and passes on the head | the evaluator runs those tests on both commits |
| C4 | size: at most 400 changed lines outside tests and generated files | diff stat |
| C5 | the branch contains the current `develop` head | merge-base equals `develop` |
| C6 | no file of another item's declared scope is touched | scopes in the state file |
| C7 | protected zone untouched, or an independent verdict exists | see below |
| C8 | auto-merge is not paused | pause flag |
| C9 | a pull request that touches authority code also passed the slow tier on its head commit (the fast tier leaves out tests that need a real process, the confirm popup among them) | gate record for that commit |

Protected zone (high expected pain: likely to matter, hard to change later): stored formats (`mesh/model.py`, the schema fingerprint), authority code (identity, pin, confirm, the operator-event hook), the gate itself (`scripts/audit.sh`, `scripts/test_tier.py`, `scripts/test_costs.json`, the `slow` marker helper, `Makefile`, `.github/workflows/`; added 2027-01-01: a request into `develop` needs no approval, so without this an agent could weaken the gate in the same request that has to pass it), tool interfaces, shipped prose (agents, skills, templates), the version file, the decision log. A pull request that touches it still merges without the operator, but only with (a) a verdict from a fresh agent that did not write the change and (b) for shipped prose, an eval run that is not worse than the base. Every protected-zone change is listed by name in the release digest the operator reads at the merge into `main`.

## Pause and widening
- Auto-merge pauses itself when the nightly full gate is red, or when more than 2 of the last 20 auto-merged pull requests were reverted. It resumes when the gate is green again.
- The scope widens (larger size limit, fewer independent verdicts) per decision category when the eval agreement for that category and the revert rate both hold over a window; it narrows the same way.

## Release digest (the operator's only review)
Generated from records, one page: what changed since the last release by work item, every protected-zone change, gate results with links to evidence, code-quality trend, auto-merge and revert counts, open items.

## What the skill does
`/supervisor-mesh:merge-policy` (operator-only) installs and checks the mechanism in a project: creates `develop`, writes the criteria file and the gate workflow from templates, sets the forge rules it can set, prints the ones only the operator can set, and reports drift between the criteria file and the forge. It carries no rules of conduct in prose.

## Forge facts (checked 2027-01-01 against the forge's documentation and this repo's live settings)
For a public repository owned by a personal account, with the agent account as a collaborator.
| fact | source | consequence |
|---|---|---|
| a pull request author cannot approve their own request; an approval counts only from someone with write permission or a code owner | documentation | with one required approval on `main`, a request opened by the agent account needs the operator |
| a collaborator can push, open, merge and close requests and turn on auto-merge; only the owner can invite collaborators, allow auto-merge for the repository, define code owners, and merge into a protected branch without an approval | documentation | the agent account may merge a request once the operator approved it. The approval is the operator's act, not the click |
| "dismiss stale approvals when new commits are pushed" and "require approval of the most recent reviewable push" exist | documentation | the agent cannot add commits after the approval and merge them |
| bypass actors are roles, teams and apps, not single users; this repo's existing ruleset is active with an empty bypass list | documentation; live setting | the bypass list for `main` holds the admin role in "pull requests only" mode, so the operator opens a request too but needs no second approver. The agent account has the write role and is not on it |
| a ruleset can require named status checks and pin their source | documentation | the fast gate has to be a check the agent account cannot post itself: a workflow run, not a status the agent sets |
| a fine-grained token cannot write to a repository its account only collaborates on; a classic token with the `repo` scope can | documentation | the agent account uses a classic token. It is given no `workflow` scope, so it cannot change workflow files |
| workflows here have read-only default permissions and may not approve requests; auto-merge is off for the repository | live settings | keep the first two; the owner turns auto-merge on when `develop` exists |
| one free machine account is allowed beside a personal account, for automated tasks only | terms of service | the agent account is used for nothing else |
Not stated in the pages read, to confirm at install: whether "require review from code owners" works with a single owner on a personal repository.

**Install order (each step is the operator's own act)**
1. Done 2026-12-31: the agent account is a write collaborator.
2. Done 2027-01-01: the fast gate runs as a workflow on requests into `develop` and `main` (WO-0096). First run green in 61 s; check name `fast gate`.
3. `develop` exists; its rule requires a request and the fast-gate check, no approval.
4. The `main` rule: a request, one approval, stale approvals dismissed, approval of the last push, the fast-gate check, no force push, no deletion; bypass as above.
5. Last: the development host holds the agent account's token and no longer the operator's.

## Open
- Forge enforcement of "only the operator merges into `main`" needs an agent identity separate from the operator's account. Until then the harness enforces it, as DEC-0017 does today. Adopted as DEC-0024 (2026-12-31): the account is a write collaborator without admin rights; `main` has no rule it cannot satisfy yet and the host still holds the operator's token.
- Projects whose forge minutes are metered need a local gate runner whose result an agent cannot forge; not designed.
- The fast tier needs WO-0053 first: the unit suite takes about ten minutes today, mostly real-time waits.
