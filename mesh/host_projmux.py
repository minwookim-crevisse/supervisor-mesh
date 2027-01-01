"""The projmux host (WO-0107): the `host.Host` of a project that runs in projmux panes. It is the only module outside
the pane layer (projmux, pane, tmux, liveness, identity, pin, confirm) allowed to import it, and no core module imports
it: the entry points (`mcp_server`, `cli`) build one and hand it to the core in `tools.Context`.

Every member delegates to the pane layer as the core did before the seam: the pin rules stay in `pin`, the popup in
`tmux` (and `confirm`, run by path), identity in `identity`, the keypress in `pane`. What lives here is the glue the
core held before WO-0107 (the proof check, the popup's pane lookup, the lead facts and the status observation).
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from typing import Callable, Mapping

from . import identity, layers, liveness, pane, pin, projmux, status, tools
from .host import AgentFact, Delivery, FactsProvider, Observation, Popup
from .model import (
    NO_FACTS,
    Caller,
    CallerKind,
    Config,
    Doc,
    Fact,
    Facts,
    LeadAgent,
    LivenessConfig,
    MeshError,
    NotInitialized,
    Request,
)
from .projmux import Agent, Projmux, ProjmuxUnavailable
from .store import HookRefused, Store
from .tmux import Tmux, TmuxFailed, valid_pane_id


# ---------------------------------------------------------------- the caller (D82, moved from tools.py)
def caller_from_env(
    env: Mapping[str, str], root: str | Path | None = None, pmx: Projmux | None = None
) -> Callable[[], Caller]:
    """Who is calling, resolved by the returned callable from the calling projmux pane (`identity`, D82). There is NO
    environment override: no variable makes a caller PM or a lead. Without a project root every caller is UNKNOWN.
    Tests inject `Context.caller` in process, or put a fake projmux on PATH for a child process."""
    if root is None:
        return Caller.unknown
    resolver = pmx or Projmux(env)
    return PaneResolver(env, root, resolver)


class PaneResolver(identity.PaneCaller):
    """The production caller of a front door (`identity.PaneCaller`) with its proof: `proven` is what
    `layers.proven_caller` asks for every non-read-only call (D108 ancestry, D109 pin verdict; moved from layers)."""

    def proven(self, store: Store, tool: str | None = None) -> Caller:
        r = self.resolved()
        caller = r.caller
        if caller.kind is CallerKind.UNKNOWN:
            return caller
        if not identity.descends_from(os.getpid(), r.claude_pid):
            return Caller.unknown(layers.ANCESTRY_WHY, "not_descendant")
        if caller.kind is CallerKind.PM:
            denied = pin.verdict(store, caller.agent_uid, r.live_pms, unpinned_ok=tool == "mesh_init", agents=r.agents)
            if denied:
                return Caller.unknown(denied.why, denied.rule)
        return caller


class ProjmuxHost:
    panes = True

    def __init__(self, env: Mapping[str, str]):
        self.env = dict(env)
        self.pmx = Projmux(env)
        self.tmux = Tmux(env)
        self.live_session = self.pmx.claude_session  # D118/D123: the live (session id, transcript) of an agent

    def resolver(self, root: Path | None) -> Callable[[], Caller]:
        """Who is calling: the calling projmux pane (`caller_from_env`)."""
        return caller_from_env(self.env, root, self.pmx)

    def lead_facts(self, root: Path) -> FactsProvider:
        """LEAD_AGENT and LEAD_LIVE from projmux's live members (`projmux_facts`)."""
        return projmux_facts(self.pmx, root)

    def observe(self, ctx, doc: Doc | None) -> Observation:
        """`mesh_status`'s pane-side facts from ONE `get agents` answer (D135): the calling pane resolved from it (when
        the context's production caller asks this same projmux), the live non-pm leads, the pin facts (D137, A9), the
        pinned PM's session hash (D127), the windows and readiness pattern (D128) and the liveness rows (D143)."""
        root = ctx.root
        agents: tuple[Agent, ...] | ProjmuxUnavailable | None = None
        if root is not None:
            try:
                agents = self.pmx.agents()
            except ProjmuxUnavailable as exc:
                agents = exc
        origin = ctx.origin_caller
        caller = None
        if isinstance(origin, identity.PaneCaller) and agents is not None and origin.pmx is self.pmx:
            caller = origin.resolved(agents).caller
        answer = agents if isinstance(agents, tuple) else None
        live: dict[str, tuple[str, ...]] | None = None
        if answer is not None:
            live = {}
            for a in self.pmx.live_members(root, agents=answer):
                if a.role != "pm":
                    live[a.role] = (*live.get(a.role, ()), a.uid)
        live_hash = None
        uid, running = pin.facts(doc, answer)
        if running:  # R3: only a pinned PM that is Running
            try:
                session, _ = self.pmx.claude_session(uid)
            except ProjmuxUnavailable:
                session = None  # a diagnostic: `unknown`, never a refusal
            live_hash = layers.session_sha256(session) if session else None  # as the hook stores it (mesh/cli.py)
        return Observation(
            caller=caller,
            agents=_agent_facts(answer) if answer is not None else None,
            live=live,
            pm=(uid, running),
            pm_offline=pin.offline_uid(doc, answer),
            pm_live_hash=live_hash,
            windows=_windows(answer),
            readiness=projmux._TRANSIENT[0],  # D128 (Q5): the projmux readiness-timeout refusal
            liveness=self._liveness(ctx, doc, live, answer),
            liveness_units=liveness.units_installed(root, ctx.env) if root and doc is not None else None,
        )

    def _liveness(self, ctx, doc, live, agents: tuple[Agent, ...] | None) -> tuple[dict, ...]:
        """D143 W3 (PM ruling Q3): read-only rows from the same agents answer; writes nothing, alerts nobody. A
        `[liveness]` section that does not parse gives the defaults here (a status call is never refused for it)."""
        if ctx.root is None or doc is None:
            return ()
        try:
            cfg = liveness.read_config(ctx.root)
        except MeshError:
            cfg = LivenessConfig()
        events = ctx.store.event_lines()
        return liveness.rows(doc, live, agents, self.pmx, self.tmux, events, ctx.clock(), cfg)

    def popup(self) -> Popup:
        """The D113 popup on the PM pane's tmux client (the caller's own pane, as projmux reports it)."""

        def popup(argv: list[str], env: Mapping[str, str], timeout_s: float) -> bool:
            pane_uid = self.env.get(identity.PANE_VAR)
            if not pane_uid:
                return False
            try:
                tmux_id = next((p.tmux_id for p in self.pmx.panes() if p.uid == pane_uid), None)
                if not valid_pane_id(tmux_id):  # D116
                    return False
                return self.tmux.popup(tmux_id, argv, env, timeout_s)
            except (ProjmuxUnavailable, TmuxFailed):
                return False

        return popup

    def check_handover(self, store: Store, agent_uid: str | None, *, refuse, prove, confirm):
        """D109 / D114 at mesh_init apply: `pin.check_handover` with projmux's agents answer; the core's `prove` binds
        the re-pin event to pin's token and text."""
        return pin.check_handover(
            store,
            agent_uid,
            refuse=refuse,
            prove=lambda rp: prove(rp, (pin.RE_PIN,), pin.RE_PIN_UNBOUND_WHY),
            agents=self.pmx.agents,
            confirm=confirm,
        )

    def apply_pin(self, store: Store, doc: Doc, agent_uid: str, repin):
        """D109: `pin.apply` on the locked document."""
        return pin.apply(store, doc, agent_uid, repin)

    def pane_command(self, ctx, caller: Caller, args, *, confirm, render_wait_s: float, proposal_ttl_s: float) -> dict:
        """D84/D85: one `pane.PaneCommand` over this host's projmux and tmux (it re-checks the caller itself)."""
        root = ctx.root
        pc = pane.PaneCommand(
            ctx.store,
            self.pmx,
            self.tmux,
            root,
            ctx.env.get(identity.PANE_VAR) or None,
            ctx.clock(),
            confirm=confirm,
            prove=layers.transcript_prover(root, ctx.env, self.pmx.claude_session),
            render_wait_s=render_wait_s,
            proposal_ttl_s=proposal_ttl_s,
        )
        if args.propose:
            return pc.propose(caller, args.role, args.command)
        return pc.send(caller, args.role, args.command, args.event_id, args.item_id)

    def deliver(self, target_uid: str, source_uid: str | None, text: str, message_ref: str) -> Delivery:
        """One `projmux agent message send` (`Projmux.send`); the receipt's reason token comes back as is."""
        sent = self.pmx.send(target_uid, source_uid, text, message_ref)
        return Delivery(sent.delivered, sent.code, sent.reason)

    def transient(self, reason: str | None) -> bool:
        """D93: a projmux refusal reason worth a retry (`projmux.transient`; the reason list stays in projmux)."""
        return projmux.transient(reason)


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


# ---------------------------------------------------------------- lead facts (moved from facts.py)
def projmux_facts(pmx: Projmux, root: str | os.PathLike) -> FactsProvider:
    def provide(needs: frozenset[Fact], doc: Doc, req: Request, cfg: Config) -> Facts:
        wanted = needs & {Fact.LEAD_AGENT, Fact.LEAD_LIVE}
        item = doc.items.get(req.item_id or "")
        if not wanted or item is None:
            return NO_FACTS
        try:
            members = pmx.live_members(root, role=item.contract.role)
        except ProjmuxUnavailable:
            return NO_FACTS
        out = NO_FACTS
        if Fact.LEAD_AGENT in wanted:
            out = replace(out, lead_agent=LeadAgent(members[0].uid) if len(members) == 1 else None)
        if Fact.LEAD_LIVE in wanted:
            out = replace(out, lead_live=_lead_uid(item, req) in {m.uid for m in members})
        return out

    return provide


def _lead_uid(item, req: Request) -> str | None:
    """Whose liveness the row asks about: a lead asks about itself (start); the PM about the attempt's lead."""
    if req.caller.kind is CallerKind.LEAD:
        return req.caller.agent_uid
    attempt = item.current_attempt
    return attempt.lead_uid if attempt else None


# ---------------------------------------------------------------- the section-9a hook (moved from cli.py, survey C4)
def record_event(root: Path, env: Mapping[str, str], stdin) -> int:
    """`mesh event record` (the UserPromptSubmit hook; the rules are in cli.py's docstring). Prints nothing and exits 0
    on every error, leaving a `hook_error` line. `tools.utc_now` is read through the module (tests patch it)."""
    store = Store(root / ".mesh")
    if not store.initialized():
        return 0  # not a mesh project (or not initialised yet): nothing to record into
    at = tools.utc_now()
    try:
        payload = layers.parse_json(stdin.read() or "null")
        prompt = layers.operator_prompt(payload)
        if prompt is None:
            return 0
        pmx = Projmux(env)
        who = identity.resolve(env, root, pmx)
        if who.caller.kind is not CallerKind.PM:
            return 0  # a lead's or an unlabelled pane: never an operator event
        if not identity.descends_from(os.getpid(), who.claude_pid):  # D96: run by the PM pane's own claude
            store.append_hook_error(at, "parent_not_pm_claude")
            return 0
        if who.live_pms != 1:  # D109: two role=pm agents (a relabelled lead) are never the operator's PM
            store.append_hook_error(at, "pm_ambiguous")
            return 0
        uid = who.caller.agent_uid
        why, _ = pin.hook_decision(store.read().doc, uid, prompt)
        if why is None:  # D118: the live session projmux reports for this (pinned, or re-pinning) PM agent
            why = layers.session_proof(payload, pmx.claude_session, uid)
        if why is not None:
            store.append_hook_error(at, why)
            return 0

        def edit(doc, event):
            _, kind = pin.hook_decision(doc, uid, prompt)
            return pin.record_repin(doc, event.id, uid) if kind == "re_pin" else doc

        # D123: a CANDIDATE (Claude writes the transcript entry only after this hook returns); its D110 proof runs
        # when a tool first cites it. Only the hash of the (D118-checked) session id is kept
        candidate = layers.session_sha256(payload["session_id"])
        store.record_operator_event(
            prompt, at, uid, candidate=candidate, check=lambda doc: pin.hook_decision(doc, uid, prompt)[0], edit=edit
        )
    except HookRefused as refused:
        store.append_hook_error(at, refused.code)
    except Exception as exc:  # the hook never blocks the prompt
        try:
            store.append_hook_error(at, type(exc).__name__)
        except OSError:
            pass
    return 0


# ---------------------------------------------------------------- D143 liveness commands (moved from cli.py, survey C4)
def liveness_units(root: Path, env: Mapping[str, str], action: str, yes: bool, dry_run: bool) -> int:
    """D143 W8, operator only (no MCP tool calls it): print the units; act only with --yes. A refusal: exit 1."""
    fn = liveness.install if action == "install" else liveness.uninstall
    try:
        return fn(root, env, yes=yes, dry_run=dry_run, out=lambda s: sys.stdout.write(s + "\n"))
    except liveness.LivenessRefused as exc:
        layers.log(f"refused: {exc.code}: {exc}")  # fixed refusal texts, no value
        return 1


def liveness_once(root: Path, env: Mapping[str, str]) -> int:
    """D143 W5: `mesh liveness --once` (what the timer runs): one pass, a one-line JSON summary of counts, exit 0.
    Only an unparsable `[liveness]` section is an error (exit 2)."""
    try:
        summary = liveness.once(root, env, tools.utc_now())
    except MeshError as exc:
        layers.log(str(exc))
        return 2
    sys.stdout.write(json.dumps(summary, separators=(",", ":")) + "\n")
    return 0


def liveness_report(root: Path, env: Mapping[str, str], as_json: bool) -> int:
    """D143 W3: one read-only pass (no events line, no alert, nothing typed). A projmux that cannot answer gives
    `unknown` rows, never an error; an unparsable `[liveness]` section is a usage error (exit 2)."""
    try:
        cfg = liveness.read_config(root)
    except MeshError as exc:
        layers.log(str(exc))
        return 2
    store = Store(root / ".mesh")
    try:
        doc = store.read().doc
    except NotInitialized:
        doc = None
    pmx = Projmux(env)
    agents, live = liveness.live_agents(pmx, root)
    rows = liveness.rows(doc, live, agents, pmx, Tmux(env), store.event_lines(), tools.utc_now(), cfg)
    if as_json:
        sys.stdout.write(json.dumps(list(rows), ensure_ascii=False, separators=(",", ":")) + "\n")
    else:
        for r in rows:
            fields_ = (r["role"], r["uid"] or "-", r["state"], r["cause"] or "-", ",".join(r["item_ids"]))
            sys.stdout.write(" ".join(fields_) + "\n")
    return 0
