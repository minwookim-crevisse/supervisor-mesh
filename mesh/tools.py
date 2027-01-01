"""The eleven MVP tools and the one registry both front doors read. `REGISTRY` is the single list: `tools/list` and
`call` are generated from it, and every input schema is derived from the args dataclasses (`model.json_schema`) and,
for `work_transition`, from the transition table. No JSON-RPC here and no wire types: a tool takes PARSED args and
returns a plain dict; `call` turns refusals and errors into one error shape.

All eleven are real: `mesh_status`, `mesh_metrics` (the D90 counters, `mesh/metrics.py`), `work_list`, `work_show`,
`work_new`, `work_dispatch`, `work_transition`, `pane_command` (projmux / tmux adapters), `mesh_init` (scaffold +
.mesh/ bootstrap + legacy import, `mesh/init.py`), `tracker_render` (`mesh/tracker.py`) and `companions_install`
(D88, `mesh/companions.py`).

Access ('any', 'pm', 'per table') is documentation. ENFORCEMENT is the table for every verb (who may do what from which
phase: one source) and `read_only` for the tools that never write. An UNKNOWN caller reads; every verb is refused and
recorded (D82). Identity comes from the calling projmux pane (`identity`) only.
"""

from __future__ import annotations

import os
from dataclasses import MISSING, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal, Mapping

from . import (
    actions,
    companions,
    dispatch,
    facts,
    git,
    hints,
    identity,
    init,
    layers,
    liveness,
    metrics,
    pane,
    pin,
    projmux,
    state,
    status,
    tracker,
    verify,
    view,
)
from .engine import Engine
from .host import NO_ADAPTER, NULL_HOST, AgentFact, Host
from .model import (
    ITEM_ID_PATTERN,
    ROLE_PATTERN,
    Caller,
    CallerKind,
    Config,
    DispatchSend,
    InvalidArgs,
    Item,
    LivenessConfig,
    MeshError,
    NewArgs,
    NotInitialized,
    Phase,
    RefusalCode,
    Refused,
    Request,
    UnknownItem,
    Verb,
    from_json,
    item_json,
    json_schema,
)
from .projmux import Agent, Projmux, ProjmuxUnavailable
from .store import Store
from .tmux import Tmux, TmuxFailed, valid_pane_id

ToolRefused = layers.RefusedError  # one refusal type for every tool (D95)
ToolResult = layers.ToolResult
once_per_request = layers.once_per_request


class UnknownTool(KeyError):  # noqa: N818
    pass


# tool-level refusal codes outside the transition table (pane_command's are `pane.CODES`)
TOOL_CODES = frozenset(
    {RefusalCode.CONFIRM_FAILED, RefusalCode.RE_PIN_REFUSED, RefusalCode.OUTSIDE_ROOT, RefusalCode.WORK_ORDER_MISSING}
)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- the caller (D82)
def caller_from_env(
    env: Mapping[str, str], root: str | Path | None = None, pmx: Projmux | None = None
) -> Callable[[], Caller]:
    """Who is calling, resolved by the returned callable from the calling projmux pane (`identity`, D82). There is NO
    environment override: no variable makes a caller PM or a lead. Without a project root every caller is UNKNOWN.
    Tests inject `Context.caller` in process, or put a fake projmux on PATH for a child process."""
    if root is None:
        return Caller.unknown
    resolver = pmx or Projmux(env)
    return identity.PaneCaller(env, root, resolver)


@dataclass
class Context:
    """What a tool may touch: the store, the engine, the caller (the calling pane, or injected in process), the clock
    and the adapters. Built once per server process. `root` is the project root; `env` is the server's environment
    (handed to projmux / tmux only, never echoed)."""

    store: Store
    engine: Engine
    caller: Callable[[], Caller]
    clock: Callable[[], str] = utc_now
    root: Path | None = None
    env: Mapping[str, str] = field(default_factory=dict)
    host: Host = NULL_HOST  # chosen by the entry point; the core never imports one (WO-0107)
    # the production caller (the calling pane), kept across `layers.once_per_request` so `mesh_status` can resolve it
    # from the agents answer it already fetched (D135); None for an injected caller
    pane_caller: identity.PaneCaller | None = None

    def __post_init__(self) -> None:
        if self.pane_caller is None and isinstance(self.caller, identity.PaneCaller):
            self.pane_caller = self.caller

    # WO-0107 interim: the projmux host's adapters, None for a host without them (the null host). The later cuts
    # move each use behind a host capability and drop these two.
    @property
    def pmx(self) -> Projmux | None:
        return getattr(self.host, "pmx", None)

    @property
    def tmux(self) -> Tmux | None:
        return getattr(self.host, "tmux", None)

    @classmethod
    def for_project(
        cls,
        root: Path,
        env: Mapping[str, str],
        clock: Callable[[], str] = utc_now,
        caller: Callable[[], Caller] | None = None,
        host: Host = NULL_HOST,
    ) -> "Context":
        """`caller` is the in-process injection point (tests); a front door leaves it None: the host's resolver (the
        calling pane, for the projmux host). `host` is chosen by the entry point (WO-0107)."""
        root = Path(root)
        store = Store(root / ".mesh")
        provider = facts.chain(host.lead_facts(root), facts.git_facts(root, env, store.read_config))
        live_session = host.live_session
        prover = layers.transcript_prover(root, env, live_session) if live_session is not None else None
        engine = Engine(store, facts=provider, prover=prover)
        who = caller or host.resolver(root)
        return cls(store, engine, who, clock, root, dict(env), host)


# ---------------------------------------------------------------- args of the tools that are not verbs
_ID = {"pattern": ITEM_ID_PATTERN}


@dataclass(frozen=True, slots=True)
class NoToolArgs:
    pass


@dataclass(frozen=True, slots=True)
class StatusArgs:
    metrics: bool = field(default=False, metadata={"doc": "also return the D90 counters (as mesh_metrics)"})


@dataclass(frozen=True, slots=True)
class ListArgs:
    phase: Phase | None = None
    role: str | None = field(default=None, metadata={"pattern": ROLE_PATTERN})


@dataclass(frozen=True, slots=True)
class ShowArgs:
    item_id: str = field(metadata=_ID)


@dataclass(frozen=True, slots=True)
class TransitionArgs:
    item_id: str = field(metadata=_ID)
    verb: str = field(metadata={"doc": "a section-4 verb; the enum is derived from the transition table"})
    args: Mapping[str, Any] = field(default_factory=dict, metadata={"doc": "per-verb arguments"})


@dataclass(frozen=True, slots=True)
class DispatchArgs:
    item_id: str = field(metadata=_ID)


@dataclass(frozen=True, slots=True)
class InitArgs:
    stack: Literal["auto", "ts", "python", "none"] = "auto"
    apply: bool = False
    plan_id: str | None = None


@dataclass(frozen=True, slots=True)
class RenderArgs:
    dry_run: bool = False


@dataclass(frozen=True, slots=True)
class PaneCommandArgs:
    role: str = field(metadata={"pattern": ROLE_PATTERN, "doc": "the target lead's role label"})
    command: str = field(metadata={"doc": "one line starting with '/', typed literally"})
    event_id: str | None = field(
        default=None, metadata={"doc": "the hook-recorded operator event that names or approves the command"}
    )
    propose: bool = field(default=False, metadata={"doc": "store the exact text as a proposal; types nothing"})
    item_id: str | None = field(default=None, metadata={**_ID, "doc": "the receipt also joins this item's history"})


@dataclass(frozen=True, slots=True)
class InstallArgs:
    event_id: str
    only: Literal["pstack", "mattpocock-skills"] | None = None


# ---------------------------------------------------------------- the registry
@dataclass(frozen=True, slots=True)
class Tool:
    name: str
    description: str
    args: type
    fn: Callable[[Context, Any], dict]
    access: Literal["any", "pm", "per table"]
    read_only: bool = False
    schema_hook: Callable[[dict, Config], dict] | None = None
    run: Callable[[Context, Mapping[str, Any] | None], layers.ToolResult] | None = None  # fn wrapped by the layers

    def input_schema(self, cfg: Config | None = None) -> dict:
        """`cfg`: the project config `tools/list` read (the defaults without one)."""
        schema = json_schema(self.args)
        return self.schema_hook(schema, cfg or Config()) if self.schema_hook else schema


REGISTRY: dict[str, Tool] = {}


def tool(name: str, description: str, args: type, access: str, *, read_only: bool = False, schema_hook=None):
    def register(fn):
        REGISTRY[name] = Tool(
            name, description, args, fn, access, read_only, schema_hook, layers.tool_layer(name, args, fn, read_only)
        )
        return fn

    return register


def _transition_schema(schema: dict, cfg: Config) -> dict:
    """The verb enum and the per-verb args text come from the table: no second list to keep in step."""
    verbs = list(state.surface_verbs(state.WORK_TRANSITION))
    schema["properties"]["verb"]["enum"] = verbs
    parts = []
    for verb in verbs:
        actors = sorted({r.actor.value for r in state.TABLE if r.verb.value == verb and r.via == state.WORK_TRANSITION})
        shown = ", ".join(
            f.name + ("" if f.default is MISSING and f.default_factory is MISSING else "?")
            for f in fields(state.args_type(Verb(verb)))
        )
        parts.append(f"{verb} [{' | '.join(actors)}] {{{shown}}}")
    schema["properties"]["args"]["description"] = "per verb: " + "; ".join(parts)
    return schema


# ---------------------------------------------------------------- results
def _summary(item: Item) -> dict:
    attempt = item.current_attempt
    return {
        "id": item.id,
        "phase": item.phase.value,
        "role": item.contract.role,
        "type": item.contract.type,
        "version": item.version,
        "goal": item.contract.goal,
        "attempt": attempt.id if attempt else None,
    }


def _phase_name(phase: Phase | None) -> str | None:
    return phase.value if phase else None


def _apply(ctx: Context, verb: Verb, args: Any, item_id: str | None) -> dict:
    """One verb through the engine's one path. A refusal is raised as ToolRefused (already recorded). An operator
    override needs the D113 code first."""
    if verb is Verb.OVERRIDE and ctx.caller().kind is CallerKind.PM:
        _confirm(ctx, ctx.caller(), verb.value, item_id)
    out = ctx.engine.execute(Request(verb, ctx.caller(), args, ctx.clock(), item_id))
    if isinstance(out, Refused):
        raise ToolRefused(out.refusal)
    item = out.doc.items[out.item_id]
    first = out.changes[0] if out.changes else None
    return {
        "row": out.row_id,
        "item_id": out.item_id,
        "from": _phase_name(first.from_phase) if first else item.phase.value,
        "to": item.phase.value,
        "noop": out.noop,
        "changes": [
            {"item_id": c.item_id, "from": _phase_name(c.from_phase), "to": c.to_phase.value} for c in out.changes
        ],
        "item": item_json(item),
    }


# ---------------------------------------------------------------- the tools
class PlanChanged(MeshError):  # noqa: N818
    code = "plan_changed"


PLUGIN_ROOT = Path(__file__).resolve().parents[1]


def _pm_only(ctx: Context, subject: str, caller: Caller) -> None:
    """The pm tools outside the transition table. A refusal is recorded when .mesh/ exists (before mesh_init there
    is nowhere to record it); an UNKNOWN caller is told how to become the PM (D82)."""
    if caller.kind is CallerKind.PM:
        return
    hint = caller.why or hints.PM_LABEL_HINT
    detail = f"{subject} is a PM tool" + (f"; {hint}" if caller.kind is CallerKind.UNKNOWN else "")
    rule = layers.caller_rule(caller)  # D141: why the caller is not the PM
    _refuse(ctx, subject, RefusalCode.CALLER_NOT_PM, layers.with_rule(detail, rule), caller, rule)


def _refuse(ctx: Context, subject: str, code: RefusalCode, detail: str, caller: Caller, rule: str | None = None):
    layers.refuse(ctx.store, layers.tool_refusal(subject, code, detail, ctx.clock(), caller, rule=rule))


def _rows(rows) -> list[dict]:
    return [
        {
            "action": r.action,
            "path": r.path,
            **({"note": r.note} if r.note else {}),
            **({"outside": True} if r.outside else {}),  # WO-0063: the durable worktree root
        }
        for r in rows
    ]


@tool(
    "mesh_init",
    "Scaffold the 4-pillar harness and bootstrap .mesh/ (state, config, launcher, the PM-pane operator-event hook in "
    ".claude/settings.json) and import an existing docs/tracker.md once as legacy rows. Two separate calls: without "
    "apply it writes nothing and returns the plan and its plan_id (any caller); show it to the operator, then call "
    "again with apply=true and that plan_id (PM only). Never overwrites a file.",
    InitArgs,
    "pm",
)
def mesh_init(ctx: Context, args: InitArgs) -> dict:
    root = _root(ctx)
    caller = ctx.caller()
    repin = None
    if args.apply:
        _pm_only(ctx, "mesh_init", caller)
        if not args.plan_id:
            raise InvalidArgs("apply needs the plan_id of the dry run the operator saw")
        repin = _pin_check(ctx, caller)
    try:
        wt = git.durable_root(root, ctx.env)
        wt_root = (wt, git.durable_root_display(root, ctx.env)) if wt is not None else None
        result = init.mesh_init(
            root, PLUGIN_ROOT, args.stack, args.apply, args.plan_id, env=ctx.env, worktree_root=wt_root
        )
    except init.PlanChanged as exc:
        raise PlanChanged(str(exc), hint="run mesh_init without apply and show the new plan") from None
    except init.OutsideRoot as exc:
        raise OutsideRoot(str(exc), hint="replace the symlink with a real file or directory in the project") from None
    if result.applied:
        _pin(ctx, caller, repin)
    have = companions.present(_home(ctx.env), root)
    install = companions.plan_for(have)
    nxt = []
    if caller.kind is not CallerKind.PM:
        nxt.append(hints.PM_LABEL_HINT)
    if result.exit_code == 3:
        nxt.append(hints.STACK_AMBIGUOUS)
    elif not result.applied:
        nxt.append(hints.show_plan(result.plan_id))
    else:
        nxt.append(hints.PART_B)
    nxt.extend(result.hints)  # D134: no git author for this project (read-only; init sets none)
    if install["steps"]:
        nxt.append(hints.COMPANIONS_MISSING)
    return {
        "applied": result.applied,
        "stack": result.stack,
        "exit_code": result.exit_code,
        "plan_id": result.plan_id,
        "rows": _rows(result.rows),
        "summary": result.summary(),
        "legacy_import": result.legacy,
        "companions": have,
        "install_plan": install,
        "next": nxt,
    }


class OutsideRoot(MeshError):  # noqa: N818
    code = RefusalCode.OUTSIDE_ROOT.value


def _pin_check(ctx: Context, caller: Caller):
    """D109 / D114 at mesh_init apply (`pin.check_handover`): None, or the pending re-pin to apply. This supplies the
    effects: the refusal, the operator binding of the re-pin event, projmux's agents answer and the D113 code."""

    def refuse(code: RefusalCode, detail: str, rule: str | None = None):
        _refuse(ctx, "mesh_init", code, detail, caller, rule)

    def prove(rp) -> None:
        event = layers.resolve_event(ctx.store, rp.event_id, event_prover(ctx))  # D123: may prove the candidate
        bound = layers.bind_event(
            ctx.store.read().doc, event, fresh=False, tokens=(pin.RE_PIN,), unbound=pin.RE_PIN_UNBOUND_WHY
        )
        if isinstance(bound, layers.Unbound):
            refuse(bound.code, bound.detail)

    return pin.check_handover(
        ctx.store,
        caller.agent_uid,
        refuse=refuse,
        prove=prove,
        agents=lambda: _root_and_pmx(ctx)[1].agents(),
        confirm=lambda: _confirm(ctx, caller, "mesh_init"),
    )


def _pin(ctx: Context, caller: Caller, repin) -> None:
    """mesh_init apply pins the PM (D109): the first apply, a pre-D109 state.json, or a checked re-pin (`pin.apply`)."""
    if caller.kind is not CallerKind.PM or not caller.agent_uid or not ctx.store.initialized():
        return
    with ctx.store.locked() as txn:
        doc = pin.apply(ctx.store, txn.doc, caller.agent_uid, repin)
        if doc is not None:
            txn.commit(doc)


def event_prover(ctx: Context) -> layers.Prover | None:
    """D123: the cite-time transcript proof for this project, over the host's live session (None without a root or
    without a live session, as under the null host: a candidate stays unproven)."""
    live_session = ctx.host.live_session
    if ctx.root is None or live_session is None:
        return None
    return layers.transcript_prover(ctx.root, ctx.env, live_session)


def _pm_popup(ctx: Context) -> Callable[[list[str], Mapping[str, str], float], bool]:
    """The D113 popup on the PM pane's tmux client (the caller's own pane, as projmux reports it)."""

    def popup(argv: list[str], env: Mapping[str, str], timeout_s: float) -> bool:
        pane_uid = ctx.env.get(identity.PANE_VAR)
        if not pane_uid or ctx.pmx is None:
            return False
        try:
            tmux_id = next((p.tmux_id for p in ctx.pmx.panes() if p.uid == pane_uid), None)
            if not valid_pane_id(tmux_id):  # D116
                return False
            return (ctx.tmux or Tmux(ctx.env)).popup(tmux_id, argv, env, timeout_s)
        except (ProjmuxUnavailable, TmuxFailed):
            return False

    return popup


def _confirm(ctx: Context, caller: Caller, subject: str, item_id: str | None = None) -> None:
    """D113: refused unless the operator types the one-time popup code."""
    why = layers.confirm(_pm_popup(ctx), config_or_defaults(ctx).confirm_timeout_s)
    if why is not None:
        layers.refuse(
            ctx.store,
            layers.tool_refusal(
                subject,
                RefusalCode.CONFIRM_FAILED,
                f"the operator did not confirm the one-time code in the PM pane's popup ({why}); "
                "ask them to retry (D113)",
                ctx.clock(),
                caller,
                item_id,
            ),
        )


def _root(ctx: Context) -> Path:
    if ctx.root is None:
        raise MeshError("this context has no project root")
    return ctx.root


@tool(
    "mesh_status",
    "Items by state, live leads (role, presence and agent uids), pending actions, your identity, which D87 companion "
    "plugins are installed, the hook launcher's health (ok | missing | stale | not_executable) and the last recorded "
    "operator event (id, seq), scope overlaps between active items (D94) and stalls with who to nudge (D102); with "
    "metrics=true also the D90 counters. Then the AGENTS.md role list (roles), the pinned PM (pm: uid, running) and "
    "whether the PM's Claude session changed (pm_session: context same | reset | unknown, since_event, "
    "unused_events; D127). Read-only; works for any caller.",
    StatusArgs,
    "any",
    read_only=True,
)
def mesh_status(ctx: Context, args: StatusArgs) -> dict:
    return view.render(view.project_view(_status_snapshot(ctx, args.metrics)))


def _status_snapshot(ctx: Context, want_metrics: bool) -> view.Snapshot:
    """All of `mesh_status`'s I/O (D135). projmux `get agents` is asked ONCE: the caller's identity, the leads and the
    D102 stall layer read the same answer; when that fetch fails, each of them sees the failure."""
    agents: tuple[Agent, ...] | ProjmuxUnavailable | None = None
    if ctx.pmx is not None and ctx.root is not None:
        try:
            agents = ctx.pmx.agents()
        except ProjmuxUnavailable as exc:
            agents = exc
    pane = ctx.pane_caller
    if pane is not None and agents is not None and pane.pmx is ctx.pmx:
        caller = pane.resolved(agents).caller
    else:
        caller = ctx.caller()
    try:
        doc = ctx.store.read().doc
    except NotInitialized:
        doc = None
    live: dict[str, tuple[str, ...]] | None = None
    if isinstance(agents, tuple):
        live = {}
        for a in ctx.pmx.live_members(ctx.root, agents=agents):
            if a.role != "pm":
                live[a.role] = (*live.get(a.role, ()), a.uid)
    live_hash = None
    uid, running = pin.facts(doc, agents if isinstance(agents, tuple) else None)
    if running:  # R3: only a pinned PM that is Running
        try:
            session, _ = ctx.pmx.claude_session(uid)
        except ProjmuxUnavailable:
            session = None  # a diagnostic: `unknown`, never a refusal
        live_hash = layers.session_sha256(session) if session else None  # as the hook stores it (mesh/cli.py)
    answer = agents if isinstance(agents, tuple) else None
    return view.Snapshot(
        caller=caller,
        doc=doc,
        live=live,
        pm=(uid, running),
        pm_offline=pin.offline_uid(doc, answer),
        companions=companions.present(_home(ctx.env), ctx.root) if ctx.root else {},
        launcher=init.launcher_health(ctx.root, PLUGIN_ROOT) if ctx.root else "missing",
        events=tuple(ctx.store.operator_events()) if doc is not None else (),
        stalls=tuple(status.stalls(doc, _agent_facts(agents), ctx.root, ctx.clock(), config_or_defaults(ctx)))
        if doc and ctx.root and live is not None
        else (),
        metrics=want_metrics,
        roles=init.project_roles(ctx.root) if ctx.root else (),
        pm_live_hash=live_hash,
        handoff_mtime=_mtime(ctx.root / HANDOFF) if ctx.root else None,
        now=ctx.clock(),
        onboarding=init.onboarding_facts(ctx.root, verify.child_env(ctx.env)) if ctx.root else None,
        worktrees=_worktrees(ctx.root, ctx.env) if ctx.root else None,
        liveness=_liveness(ctx, doc, live, agents if isinstance(agents, tuple) else None),
        liveness_units=liveness.units_installed(ctx.root, ctx.env) if ctx.root and doc is not None else None,
        windows=_windows(answer),
        readiness=projmux._TRANSIENT[0],  # D128 (Q5): the projmux readiness-timeout refusal
    )


def _windows(agents: tuple[Agent, ...] | None) -> dict[str, str]:
    """D128: agent uid -> its window uid, from the one agents answer (the first agent of a uid that has one)."""
    out: dict[str, str] = {}
    for a in agents or ():
        if a.window_uid:
            out.setdefault(a.uid, a.window_uid)
    return out


def _agent_facts(agents: tuple[Agent, ...]) -> tuple[AgentFact, ...]:
    """The projmux agents answer as the core reads it (`AgentFact`): live = phase Running, idle = an idle
    interaction kind (`status.IDLE`)."""
    return tuple(
        AgentFact(
            a.uid, a.name, a.role, a.cwd, a.phase == "Running", a.interaction in status.IDLE, a.activity_at, a.worker_of
        )
        for a in agents
    )


def _liveness(ctx: Context, doc, live, agents: tuple[Agent, ...] | None) -> tuple[dict, ...]:
    """D143 W3 (PM ruling Q3): read-only rows from the same agents answer; writes nothing, alerts nobody. A
    `[liveness]` section that does not parse gives the defaults here (a status call is never refused for it)."""
    if ctx.root is None or ctx.pmx is None or doc is None:
        return ()
    try:
        cfg = liveness.read_config(ctx.root)
    except MeshError:
        cfg = LivenessConfig()
    events = ctx.store.event_lines()
    return liveness.rows(doc, live, agents, ctx.pmx, ctx.tmux or Tmux(ctx.env), events, ctx.clock(), cfg)


def _worktrees(root: Path, env: Mapping[str, str]) -> view.Worktrees | None:
    """WO-0063 D3: ONE `git worktree list --porcelain`; a git that cannot answer (not a repo, a failure) gives None,
    never a refusal. The /tmp, TMPDIR and scratchpad checks read the server's own environment."""
    paths = git.worktree_paths(root, verify.child_env(env))
    if paths is None:
        return None
    wt = git.durable_root(root, env)
    main, linked = paths[:1], paths[1:]  # porcelain lists the main worktree first
    outside = tuple(p for p in linked if git.scratch_path(p, env) and not git.mesh_verify_worktree(p))
    real = os.path.realpath(wt) if wt is not None else None
    root_outside = wt is not None and git.scratch_path(wt, env)
    main_outside = any(git.scratch_path(p, env) for p in main)
    return view.Worktrees(str(wt) if wt else None, real, root_outside, paths, outside, main_outside)


HANDOFF = "docs/handoff.md"  # D129: the PM's handoff note


def _mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime if path.is_file() else None
    except OSError:
        return None


@tool(
    "mesh_metrics",
    "The D90 counters from recorded history: entries into rework per item, PASS reversals (verified or closed -> "
    "rework), operator interventions (operator events; receipts never count) and PM session changes across operator "
    "events (pm_context_resets, D127). Indicative only, never a gate. Read-only; works for any caller.",
    NoToolArgs,
    "any",
    read_only=True,
)
def mesh_metrics(ctx: Context, args: NoToolArgs) -> dict:
    doc = ctx.store.read().doc
    return {**metrics.counters(doc, ctx.store.operator_events()), "pm_context_resets": metrics.context_resets(doc)}


def _home(env: Mapping[str, str]) -> Path | None:
    return Path(env["HOME"]) if env.get("HOME") else None


@tool(
    "work_list",
    "List work items, optionally by phase or role. Read-only; works for any caller.",
    ListArgs,
    "any",
    read_only=True,
)
def work_list(ctx: Context, args: ListArgs) -> dict:
    items = ctx.store.read().doc.items.values()
    chosen = [
        i
        for i in items
        if (args.phase is None or i.phase == args.phase) and (args.role is None or i.contract.role == args.role)
    ]
    return {"items": [_summary(i) for i in sorted(chosen, key=lambda i: i.id)]}


@tool("work_show", "One full item record. Read-only; works for any caller.", ShowArgs, "any", read_only=True)
def work_show(ctx: Context, args: ShowArgs) -> dict:
    item = ctx.store.read().doc.items.get(args.item_id)
    if item is None:
        raise UnknownItem(f"no item {args.item_id}")
    return {"item": item_json(item)}


def _new_schema(schema: dict, cfg: Config) -> dict:
    """D132: `type` is one of the project's types (`Config.types`: the defaults plus `[types]`), read when the client
    lists the tools; `work_new` itself refuses any other type against the config it reads at call time."""
    schema["properties"]["type"]["enum"] = sorted(cfg.types)
    return schema


@tool(
    "work_new",
    "Create a draft work item (verb new). PM only. `type` must be one of the project's types (the defaults plus "
    "[types] in .mesh/config.toml); an unknown type is refused (contract_incomplete) with the allowed list.",
    NewArgs,
    "pm",
    schema_hook=_new_schema,
)
def work_new(ctx: Context, args: NewArgs) -> dict:
    return _apply(ctx, Verb.NEW, args, None)


@tool(
    "work_dispatch",
    "Send the work order (standard header + the item's contract) to the item's role lead over projmux. PM only. "
    "The send is recorded before it runs; a transient projmux refusal is retried (bounded, same message-ref, every "
    "attempt recorded); a failed send stays pending and the next call replays it with the same message-ref. Returns "
    "warnings for running items whose write scope or resources overlap (never a refusal).",
    DispatchArgs,
    "pm",
)
def work_dispatch(ctx: Context, args: DispatchArgs) -> dict:
    root, _ = _adapters(ctx)
    item = ctx.store.read().doc.items.get(args.item_id)
    if item is not None and ctx.caller().kind is CallerKind.PM:
        order = dispatch.work_order_path(item)
        if code := layers.contained_file(root, order):  # D117 (4): before anything is recorded or sent
            detail = f"the work order {order} of {item.id} is not a regular file under the project root"
            refusal = layers.tool_refusal("work_dispatch", code, detail, ctx.clock(), ctx.caller(), item.id)
            layers.refuse(ctx.store, refusal)
        for action in actions.open_sends(item):
            replayed = _send_order(ctx, item, action)
            if not replayed.get("superseded"):
                warnings = status.overlaps_with(ctx.store.read().doc, item)
                return {"item_id": item.id, "dispatch": {**replayed, "replayed": True}, "warnings": warnings}
    ref = f"mesh-{state.next_action_id(item, 'd')}" if item is not None else ""
    text = dispatch.compose(item, root, ref, git.durable_root(root, ctx.env)) if item is not None else ""
    if len(text.encode("utf-8")) > dispatch.MAX_MESSAGE:
        raise InvalidArgs(
            f"the composed message is larger than {dispatch.MAX_MESSAGE} bytes (the projmux limit); shorten the "
            "work-order or report path"
        )
    sha = dispatch.text_sha256(text) if item is not None else "0" * 64
    out = _apply(ctx, Verb.DISPATCH, DispatchSend(sha), args.item_id)
    doc = ctx.store.read().doc
    item = doc.items[args.item_id]
    out["warnings"] = status.overlaps_with(doc, item)  # D94: a warning, never a refusal
    pending = actions.open_sends(item)
    if not pending:  # another session (a recovering server) sent it between our commit and this read
        return {**out, "dispatch": {"sent": False, "replayed": False, "note": "already sent by another session"}}
    return {**out, "dispatch": {**_send_order(ctx, item, pending[-1]), "replayed": False}}


def replay_dispatches(ctx: Context) -> list[dict]:
    """Section 8 recovery: every recorded, unsent dispatch is sent again with its recorded message-ref (projmux
    deduplicates on it, O6). An order that no longer matches its recorded hash, or an item that left `ready`, is
    marked superseded and not sent."""
    _adapters(ctx)
    return [
        _send_order(ctx, item, action)
        for item in ctx.store.read().doc.items.values()
        for action in actions.open_sends(item)
    ]


def recover(ctx: Context) -> None:
    """Run once per server, after the MCP handshake (section 8). Any server removes the verify worktrees and the
    confirm dirs a killed run left behind (their owner process is gone, D122). Only the PM's server acts on the PM's
    actions: a keypress or install caught mid-way becomes UNKNOWN (never replayed), every recorded, unsent dispatch is
    replayed, and the due (mesh) rows are drained (a crash between a write and its follow-up left them due). A lead's or
    an unknown caller's server takes none of these actions. A project without .mesh/ has nothing to recover."""
    if not ctx.store.initialized():
        return
    if ctx.root is not None:  # any caller's server: only worktrees whose owner process is gone (F8)
        git.reap_worktrees(ctx.root, verify.child_env(ctx.env))
    layers.reap_confirm_dirs()  # D122: any server; only confirm dirs whose owner process is gone
    if ctx.caller().kind is not CallerKind.PM:
        return
    layers.recover_attempting(ctx.store)
    if ctx.root is not None and ctx.host.panes:
        replay_dispatches(ctx)
    ctx.engine.drain(ctx.clock())


def _send_order(ctx: Context, item: Item, action) -> dict:
    root, host = _adapters(ctx)
    payload = action.payload
    text = dispatch.compose(item, root, payload["message_ref"], git.durable_root(root, ctx.env))  # WO-0063 D2
    why = None
    if item.phase is not Phase.READY:
        why = "item left ready"
    elif dispatch.text_sha256(text) != payload.get("text_sha256"):
        why = "order changed"
    if why:
        actions.mark_done(ctx.store, item.id, action.action_id, {"superseded": why})
        return {"action_id": action.action_id, "sent": False, "superseded": True}
    cfg = config_or_defaults(ctx)
    attempts = view.attempt_log(action)

    def attempt(n: int):  # D93: every attempt is recorded on the pending action before the next one
        sent = host.deliver(payload["target_uid"], payload.get("source_uid") or None, text, payload["message_ref"])
        attempts.append("delivered" if sent.delivered else sent.reason or f"exit {sent.code}")
        actions.annotate(ctx.store, item.id, action.action_id, {"attempts": ",".join(attempts)}, done=sent.delivered)
        return sent

    outcomes = layers.retry(
        attempt,
        retries=cfg.dispatch_retry,
        transient=lambda s: not s.delivered and host.transient(s.reason),
        backoff_s=cfg.dispatch_backoff_s,
    )
    return {
        "action_id": action.action_id,
        "message_ref": payload["message_ref"],
        "sent": outcomes[-1].delivered,
        "attempts": attempts[-len(outcomes) :],
    }


def config_or_defaults(ctx: Context) -> Config:
    try:
        return ctx.store.read_config()
    except MeshError:  # a config that no longer parses: the defaults (a dispatch is no verification)
        return Config()


def _adapters(ctx: Context) -> tuple[Path, Host]:
    """The project root and the host that delivers the order. Fails only without a root: a host without a pane layer
    (the null host) is asked anyway, so an unknown caller reaches its refusal first."""
    if ctx.root is None:
        raise MeshError(NO_ADAPTER)
    return ctx.root, ctx.host


def _root_and_pmx(ctx: Context) -> tuple[Path, Projmux]:
    """WO-0107 interim (until the pin check and pane_command move behind the host): the projmux adapter they drive."""
    if ctx.root is None or ctx.pmx is None:
        raise MeshError(NO_ADAPTER)
    return ctx.root, ctx.pmx



@tool(
    "work_transition",
    "Apply a lifecycle verb to an item. The transition table decides who may do what from which phase "
    "and a refusal is recorded; arguments are validated per verb.",
    TransitionArgs,
    "per table",
    schema_hook=_transition_schema,
)
def work_transition(ctx: Context, args: TransitionArgs) -> dict:
    exposed = state.surface_verbs(state.WORK_TRANSITION)
    if args.verb not in exposed:
        raise InvalidArgs(f"verb {args.verb!r} is not exposed by work_transition: {', '.join(exposed)}")
    verb = Verb(args.verb)
    return _apply(ctx, verb, from_json(state.args_type(verb), dict(args.args), path="$.args"), args.item_id)


@tool(
    "tracker_render",
    "Regenerate docs/tracker.md from state.json (items and imported legacy rows). Only the region between the mesh "
    "markers is replaced; the first render over a hand-written file replaces its table and keeps the original under "
    ".mesh/. dry_run=true writes nothing. PM only.",
    RenderArgs,
    "pm",
)
def tracker_render(ctx: Context, args: RenderArgs) -> dict:
    root = _root(ctx)
    _pm_only(ctx, "tracker_render", ctx.caller())
    out = tracker.render_file(root, ctx.store.read().doc, dry_run=args.dry_run)
    return {
        "changed": out.changed,
        "written": out.changed and not args.dry_run,
        "first_render": out.first_render,
        "backup": f".mesh/{out.backup}" if out.backup else None,
        "path": str(tracker.TRACKER),
        "region": out.region,
    }


@tool(
    "pane_command",
    "Type one operator-named slash command into a lead's pane (D84, D85). PM only. Cite the hook-recorded operator "
    "event that names the command, or propose=true first (it returns an id P-<n>) and cite the operator's prompt "
    "that names that id (one id, at most 80 characters, within [pane_command] proposal_ttl_s, default 600 s; a use "
    "expires the other proposals of the same command). Ask the operator to write the command inside a sentence "
    "(`backend: /ns:name args`): a bare `/skill` typed in the PM pane runs that skill in the PM. The "
    "pane must be idle; trust and permission prompts are never answered; the keypress is never retried.",
    PaneCommandArgs,
    "pm",
)
def pane_command(ctx: Context, args: PaneCommandArgs) -> dict:
    root, pmx = _root_and_pmx(ctx)
    caller = ctx.caller()
    pc = pane.PaneCommand(
        ctx.store,
        pmx,
        ctx.tmux or Tmux(ctx.env),
        root,
        ctx.env.get(identity.PANE_VAR) or None,
        ctx.clock(),
        confirm=lambda: _confirm(ctx, caller, "pane_command"),
        prove=layers.transcript_prover(root, ctx.env, pmx.claude_session),
        render_wait_s=config_or_defaults(ctx).pane_render_wait_s,
        proposal_ttl_s=config_or_defaults(ctx).pane_proposal_ttl_s,
    )
    if args.propose:
        return pc.propose(caller, args.role, args.command)
    return pc.send(caller, args.role, args.command, args.event_id, args.item_id)


@tool(
    "companions_install",
    "Install the missing D88 companion plugins (pstack, mattpocock-skills) at PROJECT scope with fixed claude CLI "
    "commands. PM only. Cite the hook-recorded operator event (fresh, single use) that names `companions_install` "
    "(the whole plan) or the one plugin in `only`. Returns each command's exit code and each plugin's installed "
    "version; gstack is not a plugin: its install command is printed for the operator, never run.",
    InstallArgs,
    "pm",
)
def companions_install(ctx: Context, args: InstallArgs) -> dict:
    root = _root(ctx)
    caller = ctx.caller()
    _pm_only(ctx, "companions_install", caller)
    home = _home(ctx.env)
    have = companions.present(home, root)
    manual = companions.plan_for(have)["manual"]
    event = layers.resolve_event(ctx.store, args.event_id, event_prover(ctx))
    tokens = ("companions_install",) if args.only is None else ("companions_install", args.only)
    _check_install_event(ctx, caller, ctx.store.read().doc, event, tokens)
    plugins = companions.wanted(have, args.only)
    if not plugins:
        return {"receipt": None, "installed": [], "manual": manual, "note": "nothing to install; the event is unused"}
    _confirm(ctx, caller, "companions_install")  # D113
    with ctx.store.locked() as txn:  # consume the event before anything runs (single use)
        _check_install_event(ctx, caller, txn.doc, event, tokens)
        txn.commit(layers.consume(txn.doc, event, "companions_install", ",".join(plugins), "attempting"))
    ran = companions.run_plan(plugins, dict(ctx.env), root, home)
    receipt = layers.write_receipt(
        ctx.store,
        ctx.clock(),
        "companions_install",
        {"event_id": event.id, **ran, "manual": manual},
        event_id=event.id,
        status="done",
    )
    return {"receipt": receipt, "installed": [p for p, v in ran["versions"].items() if v], "manual": manual}


def _check_install_event(ctx: Context, caller: Caller, doc, event, tokens: tuple[str, ...]) -> None:
    bound = layers.bind_event(
        doc,
        event,
        fresh=True,
        tokens=tokens,
        unbound="the operator event must name `companions_install` (the whole plan) or the plugin in `only` (D88)",
    )
    if isinstance(bound, layers.Unbound):
        _refuse(ctx, "companions_install", bound.code, bound.detail, caller)


# ---------------------------------------------------------------- the one entry for both front doors
def call(ctx: Context, name: str, arguments: Mapping[str, Any] | None) -> layers.ToolResult:
    """Runs one tool through its layers (`layers.tool_layer`): a refusal or a failure is an error RESULT; only an
    unknown tool name raises (a protocol error for the front door)."""
    tool_ = REGISTRY.get(name)
    if tool_ is None:
        raise UnknownTool(name)
    return tool_.run(ctx, arguments)
