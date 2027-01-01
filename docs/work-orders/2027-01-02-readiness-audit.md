# Work order - run an outside readiness audit on a copy of this repo

> Paths: `<repo>` = this repo. Absolute paths travel only in dispatch messages (DEC-0008).
> Common header: same as `docs/work-orders/2026-10-21-verification-skills.md`, EXCEPT write access as stated.
> Operating model: lead + in-process subagent worker + lead review (DEC-0016). No worker pane.
> Background: tracker row WO-0103 (the candidates taken from this tool's description). The operator asked for one trial run, 2027-01-02.

## WO-0104 - readiness audit trial (role: qa)
**Why:** the tool claims to measure, by running things, whether a repository is ready for delegated work: a clean install and test, planted faults the tests should catch, a replay of every command the instruction files name. We want its level and its top findings for this repo, and a judgement of which of its checks are worth building into mesh. It is a trial of the tool as much as an audit of us.
**Must:**
1. The tool: the `software-factory/agent-readiness` folder of the coding tool vendor's public cookbook repository, at the commit named in the dispatch message. Clone it into its own directory under your evidence root, check the commit out, record `git rev-parse HEAD`. It is third-party code: before running it, read its skill file and the entry script far enough to say what it executes, what it writes and what it sends over the network, and put that in the report. If anything there would write outside the audited copy and its own temp folder, or send repository content anywhere, stop and tell the PM.
2. The target: a fresh `git clone` of this repo at the commit named in the dispatch message, under your evidence root. Never the shared tree, never a worktree of it.
3. Run, in this order, from the target copy: the read-only probe; then the full sealed audit in a clean container at the default permission tier. Allowed: pulling the container images it pins. Not allowed: the host mode flag, passing the environment through, the tier that reads requests and checks on the forge, any registry credential, any answer to its "is this machine disposable" question (that question is the operator's; if it is asked, stop and tell the PM), any `claude` command in your pane.
4. Keep its reports (markdown, JSON, HTML) in the evidence root. Nothing it wrote goes into this repo.
5. The report, in our words: the level for the repo and each component; the top three things it says hold the repo back, each judged by you as a real gap, a limit of this machine, or an artefact of the tool not knowing this kind of repo, with the evidence; every check's verdict in one table; planted faults: how many planted, how many caught, and which test files caught them; what its instruction replay found in `AGENTS.md`, the README and the skills; its informational signals (always-loaded instruction words, inline suppressions, flaky reruns); wall time per stage and disk used.
6. A short section "worth building into mesh": for each of the tracker's candidates (a) to (e) and anything else you saw, say whether this run supports it, with the number that does. No recommendation without a number from the run.
**Write access (own worktree under the durable root, branch `wo-0104-readiness-audit` cut from `main` at 5b9046c; commit there, no push):** your report `docs/reports/WO-0104-qa.md` only.
**DoD (captured):** the two recorded commits; the probe output; the audit's exit code and its seal verification output; the three report files listed with sizes; `docker ps -a` before and after showing no container of the audit left running; the target copy's `git status` after the run (what the tool wrote); scrub 0 on your report; `git log --oneline main..wo-0104-readiness-audit`.
**Stop conditions:** a usage limit; the disposable-machine question; any prompt for credentials; more than 90 minutes of audit wall time (then report what finished).

## Constraints
Read-only on everything in this repo except your report file. No push. No worktree-destroying git commands. No secrets, session ids or absolute home paths in repo files (the tool's reports hold absolute paths: quote numbers and verdicts, not paths). Self-report is not evidence.
