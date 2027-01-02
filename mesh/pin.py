"""The PM pin (D109, D114, D117, D120): THE reader of `Doc.pm_uid` / `Doc.pm_repin` and every handover rule.

  verdict         may this role=pm caller act as the PM (`verdict`): exactly one live role=pm agent, and it is the
                  pinned one; if not, `NotPm` with the fixed rule (D141, the hook_error code of the same case) and the
                  refusal text. `host_projmux.PaneResolver.proven` asks it for every non-read-only call.
  hook            `hook_decision`: what the operator-event hook does with a prompt (an ordinary event of the pinned PM,
                  or the operator's `re-pin <own uid>` from an unpinned role=pm pane), `record_repin` writes the
                  pending re-pin (D117 (1): mesh_init apply decides).
  handover        `check_handover` at mesh_init apply (D114: the pending re-pin is proven, the pinned agent is not
                  Running, the D113 code is confirmed; the effects are the caller's), then `apply` moves the pin.
  facts           `pinned`, `facts` (D137 `mesh_status.pm`) and `offline_uid` (A9: resume first).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Callable, NoReturn, Sequence

from . import hints, layers
from .model import Doc, NotInitialized, RefusalCode, RePin
from .projmux import ProjmuxUnavailable

if TYPE_CHECKING:
    from .projmux import Agent
    from .store import Store

RE_PIN = "re-pin"

PM_AMBIGUOUS_WHY = (
    "more than one live role=pm agent in this project (D109): the operator removes the role=pm label from every agent "
    "but the PM (or stops it), then retry"
)
NOT_PINNED_WHY = (
    "this project's state.json has no pinned PM (D109): the operator has the PM run mesh_init (dry run, then apply) "
    "from the PM pane to pin it"
)
_NOT_PINNED_PANE = "this pane is not the pinned PM (D109)"
_RE_PIN = (
    "stop the pinned PM, the operator types `re-pin <this agent's uid>` in this pane, then this PM runs mesh_init "
    "apply and the operator confirms the popup code (D114)"
)
OTHER_PM_WHY = f"{_NOT_PINNED_PANE}. To move the pin: {_RE_PIN}"
OFFLINE_PM_WHY = f"{_NOT_PINNED_PANE}. {hints.pm_resume_refusal()}"
# A9 (rulings a3, a3-2): the pin is on a PM agent projmux still lists, not Running: resume first, then the current
# re-pin steps; no agent uid (the caller's own is in mesh_status next). Rule code: not_pinned_pm, as OTHER_PM_WHY

RULES = {
    PM_AMBIGUOUS_WHY: "pm_ambiguous",
    NOT_PINNED_WHY: "pm_not_pinned",
    OTHER_PM_WHY: "not_pinned_pm",
    OFFLINE_PM_WHY: "not_pinned_pm",
}
# D141: the fixed rule of each verdict (the hook_error codes of the same cases)

RE_PIN_UNBOUND_WHY = "the re-pin event must name `re-pin` (D109)"
STILL_RUNNING_WHY = "the pinned PM agent is still Running (D114): stop it first, then re-run mesh_init apply"


@dataclass(frozen=True, slots=True)
class NotPm:
    """Why a role=pm caller may not act as the PM: the fixed rule code and the refusal text."""

    rule: str
    why: str


def _not_pm(why: str) -> NotPm:
    return NotPm(RULES[why], why)


# ---------------------------------------------------------------- the pin state
def pinned(doc: Doc | None) -> str | None:
    """The pinned PM agent uid (D109), or None (no pin yet, or no state)."""
    return doc.pm_uid if doc else None


def pending(doc: Doc, agent_uid: str | None) -> RePin | None:
    """The pending re-pin recorded for `agent_uid`, or None (none, or one for another agent)."""
    rp = doc.pm_repin
    return rp if rp is not None and rp.agent_uid == agent_uid else None


def facts(doc: Doc | None, agents: Sequence[Agent] | None) -> tuple[str | None, bool | None]:
    """D137: the pinned PM uid, and whether the one agents answer has it with phase Running (another phase or absent:
    False). No pin, or projmux unavailable: running is None (nothing to look up / no answer)."""
    uid = pinned(doc)
    if uid is None or agents is None:
        return uid, None
    return uid, any(a.uid == uid and a.phase == "Running" for a in agents)


def offline_uid(doc: Doc | None, agents: Sequence[Agent] | None) -> str | None:
    """A9 (Q7): the pinned uid when the agents answer lists it and it is not Running (resume it first), else None."""
    uid, running = facts(doc, agents)
    return uid if running is False and any(a.uid == uid for a in agents or ()) else None


# ---------------------------------------------------------------- the verdict
def verdict(
    store: Store, agent_uid: str | None, live_pms: int, *, unpinned_ok: bool = False, agents: Sequence = ()
) -> NotPm | None:
    """D109: why a role=pm caller may NOT act as the PM, or None. Exactly one live role=pm agent, and it is the pinned
    one. `unpinned_ok` (mesh_init only): the pin itself is decided by mesh_init (first pin, migration, re-pin).
    `agents`: the agents answer identity resolved from; a pinned agent in it that is not Running is offline (A9)."""
    if live_pms != 1:
        return _not_pm(PM_AMBIGUOUS_WHY)
    if unpinned_ok:
        return None
    try:
        doc = store.read().doc
    except NotInitialized:
        return None  # no project state yet: nothing but mesh_init can act, and mesh_init pins
    uid = pinned(doc)
    if uid is None:
        return _not_pm(NOT_PINNED_WHY)
    if uid == agent_uid:
        return None
    if any(a.uid == uid and a.phase != "Running" for a in agents):
        return _not_pm(OFFLINE_PM_WHY)
    return _not_pm(OTHER_PM_WHY)


# ---------------------------------------------------------------- the hook (D109, D114, D117 (1))
def hook_decision(doc: Doc, agent_uid: str, prompt: str) -> tuple[str | None, str]:
    """D109 on a (fresh) document: (hook_error code or None, kind). kind "event": an ordinary operator event of the
    pinned PM; "re_pin": the operator's `re-pin <own uid>` from a role=pm pane that is not the pinned one, recorded
    as a pending re-pin (D114: mesh_init apply decides). The session is never pinned here (D118): the hook checks it
    against projmux on every event."""
    uid = pinned(doc)
    if layers.names(prompt, RE_PIN):
        if not layers.names(prompt, agent_uid):
            return "re_pin_not_self", "re_pin"
        if uid != agent_uid:
            return None, "re_pin"
    if uid is None:
        return "pm_not_pinned", "event"
    if uid != agent_uid:
        return "not_pinned_pm", "event"
    return None, "event"


def record_repin(doc: Doc, event_id: str, agent_uid: str) -> Doc:
    """The pending re-pin of `agent_uid`, backed by the hook-recorded event `event_id`. Never a pin by itself."""
    return replace(doc, pm_repin=RePin(event_id, agent_uid))


# ---------------------------------------------------------------- the handover at mesh_init apply (D114, D113)
def check_handover(
    store: Store,
    caller_uid: str | None,
    *,
    refuse: Callable[..., NoReturn],
    prove: Callable[[RePin], None],
    agents: Callable[[], Sequence[Agent]],
    confirm: Callable[[], None],
) -> RePin | None:
    """D109 / D114 at mesh_init apply: None (no pin yet, or the caller is the pinned PM with no re-pin asked), or the
    pending re-pin to apply. A re-pin needs the operator's hook-recorded `re-pin <this uid>` from this pane (unused),
    the pinned PM agent not Running (when it is another agent) and the D113 code; anything else is refused and the
    pin is kept. The effects are the caller's, in this order: `refuse(code, detail, rule=None)` records the refusal
    and raises; `prove(repin)` binds the re-pin event (operator binding, D110/D123) or refuses; `agents()` is
    projmux's agents answer (ProjmuxUnavailable: taken as Running, fail closed); `confirm()` is the D113 popup."""
    try:
        doc = store.read().doc
    except NotInitialized:
        return None
    uid = pinned(doc)
    rp = pending(doc, caller_uid)
    if uid is None or (uid == caller_uid and rp is None):
        return None
    if rp is None:
        rule = RULES[OTHER_PM_WHY]  # D141: not the pinned PM
        refuse(RefusalCode.CALLER_NOT_PM, layers.with_rule(f"mesh_init apply: {OTHER_PM_WHY}", rule), rule)
    prove(rp)
    if uid != caller_uid:
        try:
            running = any(a.uid == uid and a.phase == "Running" for a in agents())
        except ProjmuxUnavailable:
            running = True  # fail closed
        if running:
            refuse(RefusalCode.RE_PIN_REFUSED, STILL_RUNNING_WHY)
    confirm()
    return rp


def apply(store: Store, doc: Doc, caller_uid: str, repin: RePin | None) -> Doc | None:
    """mesh_init apply pins the PM (D109), on the locked document: a checked re-pin moves the pin (its event used,
    the pending re-pin cleared); else the first apply (or a pre-D109 state.json) pins the caller; else None (the pin
    is kept, nothing to write)."""
    if repin is not None:
        event = layers.resolve_event(store, repin.event_id)
        doc = layers.consume(doc, event, "re_pin", repin.agent_uid, "done")
        return replace(doc, pm_uid=repin.agent_uid, pm_repin=None)
    if pinned(doc) is None:
        return replace(doc, pm_uid=caller_uid)
    return None
