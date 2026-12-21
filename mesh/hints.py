"""The hint catalogue (D135): the next-step texts mesh prints, in one place, in English (Q12: the PM translates). The
CLI init prints its lines with a `# ` prefix added at output (Q7); `mesh_init` returns them in `next`; `mesh_status`
returns `next` entries `{id, text, operator_only, command}` built from the `Hint`s below (Q11). The Part B sentence
(`PART_B`) exists once, here (WO-0045 unified the CLI and `mesh_init` wordings).
"""

from __future__ import annotations

from dataclasses import dataclass

# ---------------------------------------------------------------- CLI init (mesh/init.py prints these as they are)
AMBIGUOUS = "STACK AMBIGUOUS — no single package.json / pyproject.toml found. Rerun with --stack ts|python|none."
PART_B = "fill docs/harness/part-b-checklist.md: ask the operator one question per blank, never invent a value"
CLI_NEXT = (  # the CLI prints it as `# <CLI_NEXT>`
    f"next: put background docs in docs/reference/, {PART_B}, then /supervisor-mesh:spawn-roles and give one goal: "
    "/supervisor-mesh:run <goal>"
)
AUTHOR_HINT = (  # D134 (A7): read-only; init never sets a git identity
    '# hint: git user.name is not set for this project; set it before the first commit: git config user.name "<name>"'
)

# ---------------------------------------------------------------- the PM label (mesh_init `next`, caller_not_pm detail)
PM_LABEL_HINT = (
    "label the PM pane (D82): start it with `projmux create claude --project <name> --label role=pm`; "
    "until then every pm tool is refused and the operator-event hook records nothing"
)

# ---------------------------------------------------------------- mesh_init `next`
STACK_AMBIGUOUS = (
    "the stack is ambiguous (no single package.json / pyproject.toml): ask the operator ts | python | none"
)
COMPANIONS_MISSING = (
    "missing companions: the operator names `companions_install` (the whole plan) or one plugin name in a "
    "prompt in the PM pane; then call companions_install with that prompt's event id"
)


def show_plan(plan_id: str) -> str:
    return f"show these rows to the operator, then call mesh_init with apply=true and plan_id={plan_id}"


# ---------------------------------------------------------------- D130 onboarding stages (`mesh_status.onboarding`)
@dataclass(frozen=True, slots=True)
class Hint:
    """One catalogue entry (Q5, Q11): `operator_only` hints are typed by the operator (a `/` command, U2); the PM
    never tries them itself. `{detail}` in the text is filled by the view."""

    id: str
    text: str
    operator_only: bool = False
    command: str | None = None

    def render(self, detail: str = "", **fields: str) -> str:
        return self.text.format(detail=detail, **fields)


STAGE_HINTS = {
    "scaffold": Hint(
        "onboarding.scaffold",
        "run `/supervisor-mesh:init` in the PM pane: the PM shows the preview, then the operator types `apply`",
        True,
        "/supervisor-mesh:init",
    ),
    "reference": Hint(
        "onboarding.reference",
        "ask the operator to put background docs in docs/reference/ (any file besides README.md), then say `done`",
    ),
    "understand": Hint(
        "onboarding.understand",
        "read docs/reference/ and write docs/reference/SUMMARY.md (domain summary and open questions); show it to "
        "the operator",
    ),
    "stack": Hint(
        "onboarding.stack",
        "ask the operator ONE question: stack ts, python or none (recommend one from the references), then run "
        "mesh_init with that stack (dry run, then apply)",
    ),
    "part_b": Hint("onboarding.part_b", "Part B is open ({detail}): " + PART_B),
    "roles": Hint(
        "onboarding.roles",
        "the operator runs `/supervisor-mesh:spawn-roles` (no live lead for: {detail}) and answers the folder-trust "
        "prompt in each new pane",
        True,
        "/supervisor-mesh:spawn-roles",
    ),
    "roles_missing": Hint(
        "onboarding.roles_missing",
        "AGENTS.md lists no role: ask the operator for the role list and write it there, one `- <role>: <what it "
        "owns>` line each",
    ),
    "first_commit": Hint(
        "onboarding.first_commit",
        "ask the Ship lead to commit the harness files (AGENTS.md and .mesh/state.json at least); the push happens "
        "only when the operator types it in the Ship pane",
    ),
    "first_goal": Hint(
        "onboarding.first_goal",
        "give ONE goal: `/supervisor-mesh:run <goal>` (an example from docs/reference/)",
        True,
        "/supervisor-mesh:run",
    ),
}


# ---------------------------------------------------------------- D102 stalls as `next` entries
STALL_HINTS = {
    "worker_done": Hint("stall.worker_done", "{detail}: its worker finished; nudge the lead to read the report"),
    "lead_quiet": Hint("stall.lead_quiet", "{detail}: the lead has been quiet; nudge it with a projmux message"),
    "lead_absent": Hint(
        "stall.lead_absent", "{detail}: no live lead of that role; ask the operator to spawn it, or fail the item"
    ),
    "dispatch_unsent": Hint("stall.dispatch_unsent", "{detail}: the order was not delivered; call work_dispatch again"),
    "dispatch_unanswered": Hint(
        "stall.dispatch_unanswered", "{detail}: the order was delivered but never started; nudge the lead"
    ),
}


# ---------------------------------------------------------------- A9 (in D128): the pin is on an offline PM agent
PM_RESUME = Hint(  # rulings a3 / a3-2: the caller's own uid only in `mesh_status` (a refusal stays uid-free)
    "pm.resume",
    "the pinned PM agent{pinned} is offline. First, resume it (it keeps the PM's context): close the other PM pane, "
    "then run `projmux agent resume uid:{agent}`; resume only after the other PM pane is closed (two agents on one "
    "Claude session were observed on 2026-11-21), never while a live agent already runs that session. Second, only "
    "if it cannot be resumed, re-pin to {own_ref}: 1. type `re-pin {own}` in this pane; 2. right after it, with no "
    "other prompt in between, ask the PM to run mesh_init apply; 3. type the popup code",
)
PM_RESUME_UID_NOTE = "your agent uid is in mesh_status next"  # the refusal's last words (a3-2)


def pm_resume_status(pinned: str, own: str | None) -> dict:
    """The `next` fields of PM_RESUME: the real uids (the caller's own, when it is a role=pm pane)."""
    own_ref = f"this agent (uid {own})" if own else "the new PM agent"
    return {"pinned": f" {pinned}", "agent": pinned, "own_ref": own_ref, "own": own or "<the new PM agent's uid>"}


def pm_resume_refusal() -> str:
    """The same steps for a refusal: no agent uid (WO-0049 rework 2), ending with PM_RESUME_UID_NOTE."""
    fields = {"pinned": "", "agent": "<pinned uid>", "own_ref": "this agent", "own": "<your agent uid>"}
    return f"{PM_RESUME.render(**fields)}; {PM_RESUME_UID_NOTE}"


# D128 (Q5): a lead whose projmux registration broke; only for the readiness-timeout refusal
LEAD_REGISTRATION = Hint(
    "stall.lead_registration", "in that pane: /exit, then projmux agent resume uid:{agent}{window}", True, "/exit"
)


# ---------------------------------------------------------------- WO-0063 (PF-020): worktrees a reboot can lose
WORKTREES_MAIN_OUTSIDE = Hint(  # PM ruling a2 Q2, verbatim
    "worktrees.main_outside",
    "this project's clone is under a temporary directory and a reboot can delete uncommitted work: clone or move it "
    "to a durable path",
)
WORKTREES_ROOT_OUTSIDE = Hint(
    "worktrees.root_outside",
    "the durable worktree root {root} is under /tmp, TMPDIR or a session scratchpad, so a reboot can empty it: point "
    "XDG_CACHE_HOME (or HOME) of the MCP server at a disk path, restart the pane, then run mesh_init (dry run, then "
    "apply) to create the new root",
)
WORKTREES_OUTSIDE = Hint(
    "worktrees.outside",
    "worktrees a reboot can empty (under /tmp, TMPDIR or a scratchpad): {detail}; ask the owning lead to commit or "
    "save a patch, then move each with `git worktree move <path> {root}/<item id>/wt`",
)
WORKTREE_CLEANUP = Hint(
    "worktrees.cleanup",
    "{detail} is closed and its worktree is still registered: ask its lead to run `git worktree remove {path}`, then "
    "`git worktree prune`",
)


# ---------------------------------------------------------------- D143 liveness watch: alert texts, the install step
LIVENESS_RECOVERY = {  # by cause; the operator recovers a stalled lead, the watch never does
    "usage_limit": "the account usage limit: the operator waits for the reset or runs /login or /usage-credits there",
    "spend_limit": "the spend limit: the operator asks the account admin to raise it, then sends a prompt there",
    "dialog": "a dialog (resume, trust, permission or a menu) waits in the pane: the operator answers it",
    "idle_prompt": "the lead sits at an empty prompt: nudge it with a projmux message, or the operator looks at it",
    "no_session": "the session gets nothing (PF-033): the operator restarts it, /exit then `projmux agent resume`",
    "pane_dead": "the pane is gone: the operator resumes or respawns the lead",
    "unknown": "the cause is not recognised: the operator looks at the pane",
    "watch_blind": "the watch cannot read this lead (projmux or tmux failing): the operator checks projmux",
}
LIVENESS_INSTALL = Hint(
    "liveness.install",
    "no liveness timer for this project (D143): the operator runs `.mesh/bin/mesh liveness install` in a shell at the "
    "project root, reads the two units it prints, then reruns it with --yes (the step is in /supervisor-mesh:init); "
    "the PM never runs it",
    True,
    "/supervisor-mesh:init",
)


def catalogue() -> tuple[Hint, ...]:
    """Every `Hint` (U2: unique ids; an operator_only hint names its `/` command)."""
    return (
        *STAGE_HINTS.values(),
        *STALL_HINTS.values(),
        LEAD_REGISTRATION,
        PM_RESUME,
        WORKTREES_MAIN_OUTSIDE,
        WORKTREES_ROOT_OUTSIDE,
        WORKTREES_OUTSIDE,
        WORKTREE_CLEANUP,
        LIVENESS_INSTALL,
    )


# ---------------------------------------------------------------- WO-0062 (PF-019): a newer state.json than this server
SCHEMA_RESTART = (
    "restart this pane's Claude session (the MCP server keeps the version it started with), then retry: `/exit` in "
    "the pane, then `projmux agent resume uid:<agent uid>` from a shell; if this project's plugin itself is older, "
    "run `claude plugin update` first"
)


def schema_newer(found: int, supported: int) -> str:
    """The SchemaTooNew message: both schema versions and the restart. Reads go on; every write is refused."""
    return (
        f"state.json schema {found} is newer than this MCP server's schema {supported} (it was written by a newer "
        f"plugin; this server only reads it): {SCHEMA_RESTART}"
    )
