"""The host seam (WO-0107): what the core shares with whatever runs it (a projmux pane layer, or nothing).

This module is core and neutral: it imports no pane module, and no pane record crosses it. It holds
  the pure helpers the core and the pane layer both use (survey C3): `instant`, `CwdRule`, `cwd_matches` and
  `HostUnavailable`; `mesh/projmux.py` re-exports them (the same objects)
  `AgentFact`    a pane-agnostic agent record: what the core reads of an agent (the D102 stall layer)
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from .model import MeshError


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
