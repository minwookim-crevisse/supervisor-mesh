"""The project view (D135): what state this project is in, as `mesh_status` shows it. Three parts:
  Snapshot      every fact `mesh_status` reads, taken once by the tool (`tools._status_snapshot`): the caller, the
                store, ONE projmux `get agents` answer (the caller's identity, the leads and the PM pin read the same
                answer), the companions, the launcher, the operator events, the D102 stalls (those read report mtimes
                and realpaths, so they are taken with the rest of the I/O), the AGENTS.md role list and the hash of
                the pinned PM's live Claude session (asked only when that PM is Running, R3), and the registered
                worktrees from ONE `git worktree list --porcelain` (WO-0063)
  project_view  Snapshot -> View, pure: no store, no projmux, no filesystem, no clock
  render        View -> the `mesh_status` dict: the WO-0044 keys keep name, shape and order (a lead row gains `uids`,
                D137); the WO-0045 keys follow them, then `worktrees` (WO-0063), then `liveness` (D143 W3), last
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Mapping

from . import hints, metrics, status
from .host import instant
from .init import OnboardingFacts
from .model import ActionKind, Caller, Doc, OperatorEvent, Phase


@dataclass(frozen=True, slots=True)
class Worktrees:
    """WO-0063 D3: the durable root and this repo's registered worktrees (every path resolved)."""

    root: str | None  # git.durable_root; None: the environment names no cache dir or HOME
    root_real: str | None
    root_outside: bool  # the root itself is under /tmp, TMPDIR or a scratchpad (PM ruling a1 (b))
    paths: tuple[str, ...]  # every worktree `git worktree list --porcelain` lists, the main one first
    outside: tuple[str, ...]  # the LINKED ones under /tmp, TMPDIR or a scratchpad (not the main one, not mesh's own
    #                           verify worktrees)
    main_outside: bool  # the main worktree (the clone itself) is under /tmp, TMPDIR or a scratchpad (ruling a2 Q2)


@dataclass(frozen=True, slots=True)
class Snapshot:
    caller: Caller
    doc: Doc | None  # None: not initialized
    live: Mapping[str, tuple[str, ...]] | None  # live non-pm role -> its agent uids; None: projmux unavailable
    pm: tuple[str | None, bool | None]  # D137 (uid, running): the pin and its phase in the one agents answer
    pm_offline: str | None  # A9 (Q7): the pinned uid when the agents answer lists it and it is not Running
    companions: Mapping[str, bool]
    launcher: str  # ok | missing | stale | not_executable
    events: tuple[OperatorEvent, ...]  # the genuine operator events (empty when not initialized)
    stalls: tuple[dict, ...]  # D102, from the same agents answer (empty without a doc or projmux)
    metrics: bool  # the D90 counters were asked for
    roles: tuple[str, ...]  # Q10/R1: the AGENTS.md role list, `init.project_roles`
    pm_live_hash: str | None  # D127: sha256 of projmux's live session of the pinned, Running PM; None: not known
    handoff_mtime: float | None  # D129: mtime (epoch s) of docs/handoff.md; None: no such file
    now: str  # the clock, read once with the rest (the handoff age)
    onboarding: OnboardingFacts | None  # D130: the stage file facts and the R2 git fact; None: no project root
    worktrees: Worktrees | None = None  # WO-0063: None when git could not answer (not a repo, a failing git)
    liveness: tuple[dict, ...] = ()  # D143 W3: the liveness rows of one read-only pass (`liveness.rows`)
    liveness_units: bool | None = None  # D143 W8: this project's timer unit file exists (a stat); None: not known
    windows: Mapping[str, str] = field(default_factory=dict)  # agent uid -> its window uid (D128 resume hint `-w`)
    readiness: re.Pattern | None = None  # D128 (Q5): the host's readiness-timeout refusal; None: no resume hint


@dataclass(frozen=True, slots=True)
class Lead:
    role: str
    present: bool | None  # None: projmux unavailable
    uids: tuple[str, ...] | None  # D137: every live agent of the role, sorted; None: projmux unavailable


@dataclass(frozen=True, slots=True)
class View:
    initialized: bool
    identity: tuple[str, str | None]  # (kind, role)
    items: tuple[tuple[str, tuple[str, ...]], ...]  # (phase, item ids), phases in first-seen order of the sorted ids
    leads: tuple[Lead, ...]
    pending_actions: tuple[dict, ...]
    companions: Mapping[str, bool]
    launcher: str
    last_event: dict | None  # {id, seq} of the newest operator event, never its text
    overlaps: tuple[dict, ...]
    stalls: tuple[dict, ...]
    projmux_available: bool
    metrics: dict | None
    metrics_asked: bool
    roles: tuple[str, ...]
    pm: tuple[str | None, bool | None]  # D137 (uid, running): the pin and its phase in the one agents answer
    pm_session: tuple[str, int | None, int]  # D127 (context, since_event, unused_events)
    onboarding: tuple[str, str | None]  # D130 (stage, next_hint)
    next: tuple[dict, ...]  # Q11: at most 3 `{id, text, operator_only, command}`, the first is "do now"
    handoff: tuple[int | None, bool]  # D129 (age_s, warn)
    worktrees: Worktrees | None = None  # WO-0063 D3
    liveness: tuple[dict, ...] = ()  # D143 W3


def lead_roles(doc: Doc | None, live: Mapping[str, object] | None) -> list[str]:
    """The lead roles `mesh_status` lists and the liveness watch watches: every role of a non-terminal item and every
    live non-pm role, sorted."""
    roles = {i.contract.role for i in doc.items.values() if not i.phase.terminal} if doc else set()
    return sorted(roles | set(live or ()))


def attempt_log(action) -> list[str]:
    """The D93 attempts recorded on a dispatch action (comma-joined in its payload: a payload value is a string)."""
    raw = action.payload.get("attempts", "")
    return raw.split(",") if raw else []


def project_view(snap: Snapshot) -> View:
    doc = snap.doc
    items = sorted(doc.items.values(), key=lambda i: i.id) if doc else []
    by_state: dict[str, list[str]] = {}
    for item in items:
        by_state.setdefault(item.phase.value, []).append(item.id)
    live = snap.live
    return View(
        initialized=doc is not None,
        identity=(snap.caller.kind.value, snap.caller.role),
        items=tuple((phase, tuple(ids)) for phase, ids in by_state.items()),
        leads=tuple(
            Lead(r, None, None) if live is None else Lead(r, r in live, tuple(sorted(live.get(r, ()))))
            for r in lead_roles(doc, live)
        ),
        pending_actions=tuple(
            {"item_id": i.id, "action_id": a.action_id, "kind": a.kind.value, "attempts": attempt_log(a)}
            for i in items
            for a in i.pending_actions
            if not a.done
        ),
        companions=snap.companions,
        launcher=snap.launcher,
        last_event={"id": snap.events[-1].id, "seq": snap.events[-1].seq} if doc and snap.events else None,
        overlaps=tuple(status.overlaps(doc)) if doc else (),
        stalls=tuple(with_registration_hint(snap, st) for st in snap.stalls),
        projmux_available=live is not None,
        metrics=metrics.counters(doc, snap.events) if snap.metrics and doc else None,
        metrics_asked=snap.metrics,
        roles=snap.roles,
        pm=snap.pm,
        pm_session=pm_session(doc, snap.pm_live_hash, snap.events, snap.handoff_mtime),
        onboarding=onboarding(snap),
        next=next_steps(snap),
        handoff=handoff(snap),
        worktrees=snap.worktrees,
        liveness=snap.liveness,
    )


def handoff(snap: Snapshot) -> tuple[int | None, bool]:
    """D129: the age of docs/handoff.md in whole seconds (None: missing), and the warning: only when the PM's context
    is `reset` and the file is missing or older than the recorded time of `since_event` or, when that is null (Q6),
    of the latest event (the newest of the previous session). An event time that cannot be read warns."""
    now, mtime = instant(snap.now), snap.handoff_mtime
    age = max(0, int(now - mtime)) if now is not None and mtime is not None else None
    context, since, _ = pm_session(snap.doc, snap.pm_live_hash, snap.events, mtime)
    if context != "reset":
        return age, False
    hashes = metrics.session_hashes(snap.doc) if snap.doc else []
    seq = since if since is not None else (hashes[-1][0] if hashes else None)
    at = next((instant(e.at) for e in snap.events if e.seq == seq), None)
    return age, mtime is None or at is None or mtime < at


STAGES = ("scaffold", "reference", "understand", "stack", "part_b", "roles", "first_commit", "first_goal")


def onboarding(snap: Snapshot) -> tuple[str, str | None]:
    stage, h, detail = _stage(snap)
    return stage, h.render(detail) if h else None


def _stage(snap: Snapshot) -> tuple[str, hints.Hint | None, str]:
    """D130: the first unfinished stage of the table, in table order, with its hint and the hint's detail; ("done",
    None, "") when all are done. Uninitialized (or no root) is `scaffold` (Q6). Stage 6 (Q4): every role of the
    AGENTS.md list but `pm` has a live lead (projmux unavailable: not done; an empty list: not done)."""
    f = snap.onboarding
    if snap.doc is None or f is None:
        return "scaffold", hints.STAGE_HINTS["scaffold"], ""
    required = [r for r in snap.roles if r != "pm"]
    missing = [r for r in required if snap.live is None or r not in snap.live]
    checks = (
        ("reference", f.reference, ""),
        ("understand", f.summary, ""),
        ("stack", f.stack, ""),
        ("part_b", f.part_b_open is None, f.part_b_open or ""),
        ("roles", bool(required) and not missing, ", ".join(missing)),
        ("first_commit", f.committed, ""),
        ("first_goal", bool(snap.doc.items), ""),
    )
    for stage, done, detail in checks:
        if not done:
            key = "roles_missing" if stage == "roles" and not required else stage
            return stage, hints.STAGE_HINTS[key], detail
    return "done", None, ""


NEXT_MAX = 3


def entry(h: hints.Hint, detail: str = "", **fields: str) -> dict:
    return {"id": h.id, "text": h.render(detail, **fields), "operator_only": h.operator_only, "command": h.command}


def next_steps(snap: Snapshot) -> tuple[dict, ...]:
    """Q11, in this order, the first NEXT_MAX: resume the pinned PM when it is offline (A9: the PM's authority and
    context come first), the onboarding stage while setup is open (the PM finishes setup first), then one entry per
    D102 stall in `stalls` order (a readiness refusal gives the lead registration hint instead, D128), then the WO-0063
    worktree entries (`worktree_steps`), then the D143 W8 operator-only timer install while a lead holds a running or
    verifying item and no unit file exists."""
    out = []
    uid = snap.pm_offline
    if uid is not None:  # A9 (Q7): listed, not Running
        caller = snap.caller
        own = caller.agent_uid if caller.kind.value == "pm" and caller.agent_uid != uid else None
        out.append(entry(hints.PM_RESUME, **hints.pm_resume_status(uid, own)))
    _, h, detail = _stage(snap)
    if h is not None:
        out.append(entry(h, detail))
    for st in snap.stalls:
        resume = registration_resume(snap, st["item_id"])
        if resume is not None:
            out.append(entry(hints.LEAD_REGISTRATION, **resume))
            continue
        sh = hints.STALL_HINTS.get(st.get("kind"))
        if sh is not None:
            out.append(entry(sh, f"{st['item_id']} ({st['role']})"))
    out.extend(worktree_steps(snap.doc, snap.worktrees))
    if snap.doc is not None and snap.liveness_units is False and any(r["uid"] and r["item_ids"] for r in snap.liveness):
        out.append(entry(hints.LIVENESS_INSTALL))  # D143 W8: a lead holds work and no timer watches it
    return tuple(out[:NEXT_MAX])


def worktree_steps(doc: Doc | None, wt: Worktrees | None) -> list[dict]:
    """WO-0063, in this order: the clone itself can be emptied by a reboot (ruling a2 Q2); the root itself can (D3,
    ruling a1 (b)); linked worktrees a reboot can empty (D3); one cleanup reminder per closed item whose
    <root>/<item id>/wt is registered (D5, item id order). No git answer: nothing."""
    if wt is None:
        return []
    root = wt.root or "<durable root>"
    out = []
    if wt.main_outside:
        out.append(entry(hints.WORKTREES_MAIN_OUTSIDE))
    if wt.root_outside:
        out.append(entry(hints.WORKTREES_ROOT_OUTSIDE, root=root))
    if wt.outside:
        out.append(entry(hints.WORKTREES_OUTSIDE, ", ".join(wt.outside), root=root))
    if doc is not None and wt.root_real is not None:
        registered = set(wt.paths)
        for item in sorted(doc.items.values(), key=lambda i: i.id):
            path = f"{wt.root_real}/{item.id}/wt"
            if item.phase is Phase.CLOSED and path in registered:
                out.append(entry(hints.WORKTREE_CLEANUP, item.id, path=path))
    return out


def registration_resume(snap: Snapshot, item_id: str) -> dict | None:
    """D128 (Q5): the item's latest dispatch attempt was refused with the host's readiness reason (a fullmatch of
    `snap.readiness`: for projmux `projmux._TRANSIENT[0]`, the readiness timeout; any other refusal, transient or
    not, gives None). The resume command names the target agent and, when the one agents answer has it, its window."""
    doc = snap.doc
    item = doc.items.get(item_id) if doc else None
    sends = [a for a in item.pending_actions if a.kind is ActionKind.DISPATCH_SEND] if item else []
    attempts = attempt_log(sends[-1]) if sends else []
    if not attempts or snap.readiness is None or not snap.readiness.fullmatch(attempts[-1]):
        return None
    agent = sends[-1].payload.get("target_uid", "")
    window = snap.windows.get(agent)
    return {"agent": agent, "window": f" -w uid:{window}" if window else ""}


def with_registration_hint(snap: Snapshot, stall: dict) -> dict:
    resume = registration_resume(snap, stall["item_id"])
    return stall if resume is None else {**stall, "hint": hints.LEAD_REGISTRATION.render(**resume)}


def pm_session(
    doc: Doc | None,
    live_hash: str | None,
    events: tuple[OperatorEvent, ...],
    handoff_mtime: float | None,
) -> tuple[str, int | None, int]:
    """D127 as the PM ruled it (fyi1), read-only, from the per-candidate session hashes and the live one (`live_hash`,
    None when it was not asked or could not be read: no doc, no pin, the pinned PM not Running, projmux failing, or
    no session id; R3).
      1. no live hash: "unknown", since_event null
      2. no candidate yet: "same", since_event null
      3. the live hash is not the latest candidate's: "reset", since_event null (a new session before its first
         prompt, or a resume back to an older session before any prompt)
      4. it is: since_event = the first seq of the trailing run under that hash; "same" when the run covers every
         candidate, else "reset" until docs/handoff.md has an mtime at or after the recorded time of that event (a
         missing file, or an event whose time cannot be read, stays "reset")
      unused_events  never-cited candidates (proof still `candidate`) under another hash than the live one, or, when
                     that is unknown, than the latest recorded one"""
    hashes = metrics.session_hashes(doc) if doc else []
    ref = live_hash if live_hash is not None else (hashes[-1][1] if hashes else None)
    unused = sum(1 for _, h, st in hashes if h != ref and st == "candidate")
    if live_hash is None:
        return "unknown", None, unused
    if not hashes:
        return "same", None, unused
    if hashes[-1][1] != live_hash:
        return "reset", None, unused
    since = hashes[-1][0]
    for seq, h, _ in reversed(hashes):
        if h != live_hash:
            break
        since = seq
    if since == hashes[0][0]:
        return "same", since, unused
    at = next((instant(e.at) for e in events if e.seq == since), None)
    fresh = handoff_mtime is not None and at is not None and handoff_mtime >= at
    return ("same" if fresh else "reset"), since, unused


def render(view: View) -> dict:
    kind, role = view.identity
    out = {
        "initialized": view.initialized,
        "identity": {"kind": kind, "role": role},
        "items": {phase: list(ids) for phase, ids in view.items},
        "leads": [
            {"role": lead.role, "present": lead.present, "uids": None if lead.uids is None else list(lead.uids)}
            for lead in view.leads
        ],
        "pending_actions": [dict(a) for a in view.pending_actions],
        "companions": dict(view.companions),
        "launcher": view.launcher,
        "last_event": view.last_event,
        "overlaps": list(view.overlaps),
        "stalls": list(view.stalls),
    }
    if not view.projmux_available:
        out["projmux"] = "unavailable"
    if view.metrics_asked:
        out["metrics"] = view.metrics
    # WO-0045: the new keys come last, in this order
    out["roles"] = list(view.roles)
    out["pm"] = {"uid": view.pm[0], "running": view.pm[1]}
    context, since, unused = view.pm_session
    out["pm_session"] = {"context": context, "since_event": since, "unused_events": unused}
    out["onboarding"] = {"stage": view.onboarding[0], "next_hint": view.onboarding[1]}
    out["next"] = [dict(e) for e in view.next]
    out["handoff"] = {"age_s": view.handoff[0], "warn": view.handoff[1]}
    wt = view.worktrees  # WO-0063 D3: last
    out["worktrees"] = (
        None
        if wt is None
        else {
            "root": wt.root,
            "outside": list(wt.outside),
            "root_outside": wt.root_outside,
            "main_outside": wt.main_outside,
        }
    )
    out["liveness"] = [dict(r) for r in view.liveness]  # D143 W3: after worktrees, last
    return out
