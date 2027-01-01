"""The projmux host (WO-0107): the `host.Host` of a project that runs in projmux panes. It is the only module outside
the pane layer (projmux, pane, tmux, liveness, identity, pin, confirm) allowed to import it, and no core module imports
it: the entry points (`mcp_server`, `cli`) build one and hand it to the core in `tools.Context`.

Every member delegates to the pane layer as the core did before the seam; no pin, popup or identity logic lives here.
WO-0107 moves the core's pane calls behind this class one capability at a time; until the last cut, the core still
reaches the adapters it holds (`pmx`, `tmux`) through the context.
"""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from typing import Callable, Mapping

from . import identity, layers, pin, projmux
from .host import Delivery, FactsProvider
from .model import NO_FACTS, Caller, CallerKind, Config, Doc, Fact, Facts, LeadAgent, Request
from .store import Store
from .projmux import Projmux, ProjmuxUnavailable
from .tmux import Tmux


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

    def deliver(self, target_uid: str, source_uid: str | None, text: str, message_ref: str) -> Delivery:
        """One `projmux agent message send` (`Projmux.send`); the receipt's reason token comes back as is."""
        sent = self.pmx.send(target_uid, source_uid, text, message_ref)
        return Delivery(sent.delivered, sent.code, sent.reason)

    def transient(self, reason: str | None) -> bool:
        """D93: a projmux refusal reason worth a retry (`projmux.transient`; the reason list stays in projmux)."""
        return projmux.transient(reason)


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
