"""The host seam (WO-0107): what the core shares with whatever runs it (a projmux pane layer, or nothing).

This module is core and neutral: it imports no pane module, and no pane record crosses it. It holds
  the pure helpers the core and the pane layer both use (survey C3): `instant`, `CwdRule`, `cwd_matches` and
  `HostUnavailable`; `mesh/projmux.py` re-exports them (the same objects)
  `AgentFact`    a pane-agnostic agent record: what the core reads of an agent (the D102 stall layer)
  `Delivery`, `Observation`  the other plain records a host answers with
  `Host`         the one interface the core asks its host through, four capabilities: who is calling (and may they),
                 which leads are present, deliver this order, run this pane command
  `NullHost`     the host of a plain shell (no pane layer): every answer empty, so every write is refused exactly as
                 an unknown caller is refused, and every read works. No new refusal code.

The core receives its host as an argument (`tools.Context.host`, chosen by the entry points); it never finds one by
import. The caller-capability members that carry the operator-authority checks (`live_session`, `popup`,
`check_handover`, `apply_pin`) are pass-throughs: their logic stays in the pane layer behind the adapter.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

from .model import NO_FACTS, Caller, Config, Doc, Fact, Facts, MeshError, Request


class HostUnavailable(MeshError):  # noqa: N818
    """The host could not answer. `projmux.ProjmuxUnavailable` subclasses it (and keeps its own code); the core and
    the null host never raise it, so this code reaches no client."""

    code = "host_unavailable"


class CwdRule(StrEnum):
    EXACT = "exact"
    UNDER = "under"


def cwd_matches(cwd: str, root: str | os.PathLike, rule: CwdRule) -> bool:
    if not cwd:
        return False
    here, top = os.path.realpath(cwd), os.path.realpath(root)
    if rule is CwdRule.EXACT:
        return here == top
    return here == top or Path(top) in Path(here).parents


def instant(stamp: str | None) -> float | None:
    """An RFC 3339 time (projmux writes nanoseconds and `Z`) as epoch seconds; None when it does not parse."""
    if not stamp:
        return None
    m = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)", stamp)
    if not m:
        return None
    zone = "+00:00" if m.group(3) == "Z" else m.group(3)
    try:
        return datetime.fromisoformat(m.group(1) + zone).timestamp() + float("0." + (m.group(2) or "0"))
    except ValueError:
        return None


@dataclass(frozen=True, slots=True)
class AgentFact:
    """One agent as the core reads it (survey D.4 row 3). The host computes `live` and `idle` from its own fields."""

    uid: str
    name: str
    role: str | None
    cwd: str
    live: bool  # projmux: phase == "Running"
    idle: bool  # projmux: interaction in ("idle", "response_complete")
    activity_at: str | None
    worker_of: str | None


@dataclass(frozen=True, slots=True)
class Delivery:
    """One delivery attempt of an order: delivered, the exit code, and the host's reason token for a refusal."""

    delivered: bool
    code: int | None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class Observation:
    """ONE host observation for `mesh_status` (D135: the agents are asked once). Defaults: the host had no answer."""

    caller: Caller | None = None  # the calling pane resolved from that same answer; None: ask the context's caller
    agents: tuple[AgentFact, ...] | None = None  # None: no answer (host unavailable, or the null host)
    live: Mapping[str, tuple[str, ...]] | None = None  # non-pm role -> its live agent uids
    pm: tuple[str | None, bool | None] = (None, None)  # D137 (pinned uid, running)
    pm_offline: str | None = None  # A9: the pinned uid when the answer lists it and it is not Running
    pm_live_hash: str | None = None  # D127
    windows: Mapping[str, str] = field(default_factory=dict)  # agent uid -> window uid (D128 resume hint `-w`)
    readiness: re.Pattern | None = None  # D128: the host's readiness-refusal pattern
    liveness: tuple[dict, ...] = ()  # D143 W3 rows
    liveness_units: bool | None = None  # D143 W8


FactsProvider = Callable[[frozenset[Fact], Doc, Request, Config], Facts]
Popup = Callable[[list[str], Mapping[str, str], float], bool]
NO_ADAPTER = "this context has no project root or projmux adapter"  # the text `tools._adapters` raises today
NULL_HOST_NOTICE = (  # PM condition 2: the one stderr line an entry point writes when it selects the null host
    "no pane layer (the projmux adapter is absent): null host, reads answer and every write is refused"
)


class Host(Protocol):
    """What the core asks whoever runs it. Every value crossing in is plain or a record of this module."""

    panes: bool  # False: no pane layer (the null host)

    # 1. who is calling, and the operator-authority checks that hang off the caller (D108/D109, D113, D114, D118)
    live_session: Callable[[str], tuple[str | None, str | None]] | None  # agent uid -> live (session, transcript)

    def resolver(self, root: Path | None) -> Callable[[], Caller]: ...

    def popup(self) -> Popup: ...

    def check_handover(self, store: Any, agent_uid: str | None, *, refuse, prove, confirm) -> Any | None: ...

    def apply_pin(self, store: Any, doc: Doc, agent_uid: str, repin: Any) -> Doc | None: ...

    # 2. which leads are present
    def lead_facts(self, root: Path) -> FactsProvider: ...

    def observe(self, ctx: Any, doc: Doc | None) -> Observation: ...

    # 3. deliver this order
    def deliver(self, target_uid: str, source_uid: str | None, text: str, message_ref: str) -> Delivery: ...

    def transient(self, reason: str | None) -> bool: ...

    # 4. run this pane command
    def pane_command(self, ctx: Any, caller: Caller, args: Any, *, confirm, render_wait_s, proposal_ttl_s) -> dict: ...


def _no_facts(needs: frozenset[Fact], doc: Doc, req: Request, cfg: Config) -> Facts:
    return NO_FACTS


def _no_popup(argv: list[str], env: Mapping[str, str], timeout_s: float) -> bool:
    return False


class NullHost:
    """No pane layer. The caller is always `Caller.unknown()`; the lead facts stay None (their guards refuse
    `fact_unavailable`); no popup is shown (a confirm is refused `confirm_failed`); no pin is written; `mesh_status`
    shows `projmux: unavailable`. `deliver` and `pane_command` are unreachable for the unknown caller (refused first);
    reached anyway, they raise today's missing-adapter error."""

    panes = False
    live_session = None

    def resolver(self, root: Path | None) -> Callable[[], Caller]:
        return Caller.unknown

    def popup(self) -> Popup:
        return _no_popup

    def check_handover(self, store, agent_uid, *, refuse, prove, confirm):
        return None

    def apply_pin(self, store, doc, agent_uid, repin):
        return None

    def lead_facts(self, root: Path) -> FactsProvider:
        return _no_facts

    def observe(self, ctx, doc: Doc | None) -> Observation:
        return Observation(pm=(doc.pm_uid if doc else None, None))

    def deliver(self, target_uid, source_uid, text, message_ref) -> Delivery:
        raise MeshError(NO_ADAPTER)

    def transient(self, reason: str | None) -> bool:
        return False

    def pane_command(self, ctx, caller, args, *, confirm, render_wait_s, proposal_ttl_s) -> dict:
        raise MeshError(NO_ADAPTER)


NULL_HOST = NullHost()
