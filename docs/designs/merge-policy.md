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

Protected zone (high expected pain: likely to matter, hard to change later): stored formats (`mesh/model.py`, the schema fingerprint), authority code (identity, pin, confirm, the operator-event hook), tool interfaces, shipped prose (agents, skills, templates), the version file, the decision log. A pull request that touches it still merges without the operator, but only with (a) a verdict from a fresh agent that did not write the change and (b) for shipped prose, an eval run that is not worse than the base. Every protected-zone change is listed by name in the release digest the operator reads at the merge into `main`.

## Pause and widening
- Auto-merge pauses itself when the nightly full gate is red, or when more than 2 of the last 20 auto-merged pull requests were reverted. It resumes when the gate is green again.
- The scope widens (larger size limit, fewer independent verdicts) per decision category when the eval agreement for that category and the revert rate both hold over a window; it narrows the same way.

## Release digest (the operator's only review)
Generated from records, one page: what changed since the last release by work item, every protected-zone change, gate results with links to evidence, code-quality trend, auto-merge and revert counts, open items.

## What the skill does
`/supervisor-mesh:merge-policy` (operator-only) installs and checks the mechanism in a project: creates `develop`, writes the criteria file and the gate workflow from templates, sets the forge rules it can set, prints the ones only the operator can set, and reports drift between the criteria file and the forge. It carries no rules of conduct in prose.

## Open
- Forge enforcement of "only the operator merges into `main`" needs an agent identity separate from the operator's account. Until then the harness enforces it, as DEC-0017 does today. Adopted as DEC-0024 (2026-12-31): the account is a write collaborator without admin rights; `main` has no rule it cannot satisfy yet and the host still holds the operator's token.
- Projects whose forge minutes are metered need a local gate runner whose result an agent cannot forge; not designed.
- The fast tier needs WO-0053 first: the unit suite takes about ten minutes today, mostly real-time waits.
