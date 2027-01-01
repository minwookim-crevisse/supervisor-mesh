"""The projmux host (WO-0107): the `host.Host` of a project that runs in projmux panes. It is the only module outside
the pane layer (projmux, pane, tmux, liveness, identity, pin, confirm) allowed to import it, and no core module imports
it: the entry points (`mcp_server`, `cli`) build one and hand it to the core in `tools.Context`.

Every member delegates to the pane layer as the core did before the seam; no pin, popup or identity logic lives here.
WO-0107 moves the core's pane calls behind this class one capability at a time; until the last cut, the core still
reaches the adapters it holds (`pmx`, `tmux`) through the context.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Mapping

from . import facts, identity, projmux
from .host import Delivery, FactsProvider
from .model import Caller
from .projmux import Projmux
from .tmux import Tmux


class ProjmuxHost:
    panes = True

    def __init__(self, env: Mapping[str, str]):
        self.env = dict(env)
        self.pmx = Projmux(env)
        self.tmux = Tmux(env)
        self.live_session = self.pmx.claude_session  # D118/D123: the live (session id, transcript) of an agent

    def resolver(self, root: Path | None) -> Callable[[], Caller]:
        """Who is calling: the calling projmux pane (`identity`, D82); without a project root every caller is
        UNKNOWN. There is no environment override."""
        if root is None:
            return Caller.unknown
        return identity.PaneCaller(self.env, root, self.pmx)

    def lead_facts(self, root: Path) -> FactsProvider:
        """LEAD_AGENT and LEAD_LIVE from projmux's live members (`facts.projmux_facts`)."""
        return facts.projmux_facts(self.pmx, root)

    def deliver(self, target_uid: str, source_uid: str | None, text: str, message_ref: str) -> Delivery:
        """One `projmux agent message send` (`Projmux.send`); the receipt's reason token comes back as is."""
        sent = self.pmx.send(target_uid, source_uid, text, message_ref)
        return Delivery(sent.delivered, sent.code, sent.reason)

    def transient(self, reason: str | None) -> bool:
        """D93: a projmux refusal reason worth a retry (`projmux.transient`; the reason list stays in projmux)."""
        return projmux.transient(reason)
