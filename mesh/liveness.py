"""D143 liveness watch: is each lead of the project doing anything, and if not, why (read-only).

W1/W6/W7, a pure core over facts (no projmux, tmux, filesystem or clock; `gather` does the I/O):
  targets     the leads: every live non-pm role member and every role holding a non-terminal item (`view.lead_roles`),
              each with its running / verifying items minus `[liveness] held_items` (W6)
  assess      one lead -> its row and, at most, one `liveness_seen` line (PM ruling Q1; WO-0076 F1: whenever its
              screen differs from the last recorded one, also while its files move). LIVE when the transcript, a
              subagent transcript or the screen moved within `stall_after_min`; STALLED when not and it holds an item;
              UNKNOWN when nothing moved and a probe failed (W7: never an alert, never a refusal)
  unknown_line, due_alerts, decide   the W7 `liveness_unknown` line of a pass and the alerts due (Q2 episodes, W7
              `watch_blind`); slice 4 sends them, `--once` writes the lines
I/O (W3, read-only: `mesh_status.liveness` and `mesh liveness --json` never write, never alert, never type, PM ruling
Q3): `gather` asks projmux `describe agent` per lead with an item, `get panes` once, and one plain tmux capture per
such lead, each bounded by its adapter's timeout; a failure is a fact (`*_known` False), never a refusal.
W2: `cause` labels one capture of the lead's pane; it is never the trigger (W1 raises the stall on its own) and it never
answers "not stalled": every input gets one of `LABELS`. A limit line counts by POSITION, not by keyword: only in
the footer under the active input box, in the bottom lines when no box is on screen (the limit message in place
of it), or above the box only as an exact system entry within the latest turn (PM ruling Q7). A model reply above
the box that mentions a limit is `idle_prompt`. The matched line is shown redacted.
"""

from __future__ import annotations

import hashlib
import os
import re
import tomllib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Sequence

from . import hints, pin, projmux, runner, tmux
from .model import ITEM_ID_PATTERN, ActionKind, Doc, InvalidArgs, Item, LivenessConfig, Phase
from .projmux import Agent, Projmux, ProjmuxUnavailable, instant
from .store import Store
from .view import attempt_log, lead_roles

LABELS = ("usage_limit", "spend_limit", "dialog", "idle_prompt", "no_session", "pane_dead", "unknown")
LINE_MAX = 120
BOTTOM = 15  # with no box on screen, a limit line counts only in this many bottom lines

SPEND_RE = re.compile(r"spend limit", re.I)
USAGE_RE = re.compile(r"Usage limit reached|limit resets|Continuing automatically|set to continue automatically|"
                      r"Automatic continue stopped|send a prompt to continue|/usage-credits", re.I)  # fmt: skip
# WO-0076 F4: the 2.1.354 `/resume` session picker (real capture, lowercase footer); its fixed forms, any case
PICKER_RE = re.compile(r"enter to resume|esc to close|Resume session \(|type to search", re.I)
NAMED_DIALOGS = (*tmux.DIALOGS, ("resume", re.compile(r"Resume from summary|Resume full session")),
                 ("resume_picker", PICKER_RE))  # fmt: skip
SELECT_RE = re.compile(r"Enter to (?:select|confirm)", re.I)  # WO-0076 B: 2.1.354 writes "enter to select"
# WO-0076 A: an input box holding a multi-line draft scrolled past its first line: the top rule carries `↑ N more` (and
# no `❯` line is on screen). Local to the watch: tmux.RULE_RE / _box_span stay pane_command's.
DRAFT_TOP_RE = re.compile(r"^\s*─{3} ↑ \d+ more ─{3,}\s*$")
ABOVE = 12  # Q7: non-empty lines above the box searched for a system limit entry, within the latest turn
ABOVE_STOP_RE = re.compile(r"^\s*[❯>] \S|^\s*✻ \S.* for \d|^\s*[─━╭╰]{8,}")  # a prompt echo, a done line, a rule
SYSTEM_LIMITS = (  # Q7: the exact system-entry forms (WO-0060 capture); a model reply in prose never matches
    ("spend_limit", re.compile(r"^\s*⎿.*spend limit ·")),
    ("usage_limit", re.compile(r"^\s*● (?:Usage limit reached ·|Automatic continue stopped ·)"
                               r"|^\s*[●⎿] .*· send a prompt to continue\s*$")),
)

_MASKS = (
    (re.compile(r"(?:/home/|/Users/|/root/|~/|[A-Za-z]:\\Users\\)\S*"), "<path>"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"), "<email>"),
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<id>"),
    (re.compile(r"\b(?:sk-|xox[abeprs]-|xapp-|gh[pousr]_|AKIA|eyJ)[A-Za-z0-9_.-]{8,}"), "<token>"),
    (re.compile(r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{24,}\b"), "<token>"),
)


def redact(line: str) -> str:
    """The line without escapes, with home paths, emails, uuids and token-like strings masked, at most LINE_MAX."""
    out = tmux._ESCAPE.sub("", line).strip()
    for rx, mask in _MASKS:
        out = rx.sub(mask, out)
    return out if len(out) <= LINE_MAX else out[: LINE_MAX - 1] + "…"


def _limit(lines: list[str]) -> tuple[str, str] | None:
    for label, rx in (("spend_limit", SPEND_RE), ("usage_limit", USAGE_RE)):
        hit = next((x for x in lines if rx.search(x)), None)
        if hit is not None:
            return label, redact(hit)
    return None


def _system_limit_above(lines: list[str], top: int) -> tuple[str, str] | None:
    """Q7: an exact system limit entry above the box, in the latest turn only: at most ABOVE non-empty lines,
    stopping at the previous prompt echo, a done line or a rule. Spend beats usage, as in the footer."""
    turn: list[str] = []
    for line in reversed(lines[:top]):
        if ABOVE_STOP_RE.match(line) or len(turn) >= ABOVE:
            break
        if line.strip():
            turn.append(line)
    for label, rx in SYSTEM_LIMITS:
        hit = next((x for x in turn if rx.search(x)), None)
        if hit is not None:
            return label, redact(hit)
    return None


def _draft_span(lines: list[str]) -> tuple[int, int] | None:
    """(top, bottom) of a draft box (WO-0076 A): a plain bottom rule within the bottom tmux.BOX_TAIL non-empty lines,
    a `↑ N more` top rule at most 8 lines above it with text between, and no menu or dialog under it."""
    seen = 0
    for i in range(len(lines) - 1, 0, -1):
        if seen > tmux.BOX_TAIL:
            return None
        if tmux.RULE_RE.match(lines[i]):
            j = next((j for j in range(i - 1, max(i - 9, -1), -1) if DRAFT_TOP_RE.match(lines[j])), None)
            if j is not None and j < i - 1:
                below = "\n".join(lines[i + 1 :])
                if tmux.MENU_RE.search(below) or any(rx.search(below) for _, rx in NAMED_DIALOGS):
                    return None
                return j, i
        if lines[i].strip():
            seen += 1
    return None


def _lines(screen: str) -> list[str]:
    return tmux._ESCAPE.sub("", screen).rstrip("\n").split("\n")[-60:]


def draft(screen: str | None) -> bool:
    """WO-0076 A: the input box holds an unsent draft (the `↑ N more` box). Never read as an empty box."""
    if screen is None:
        return False
    lines = _lines(screen)
    return tmux._box_span(lines) is None and _draft_span(lines) is not None


def _screen_cause(lines: list[str]) -> tuple[str, str | None]:
    span, drafted = tmux._box_span(lines), False
    if span is None:
        span = _draft_span(lines)
        drafted = span is not None
    if span is not None:
        limit = _limit(lines[span[1] + 1 :]) or _system_limit_above(lines, span[0])  # the footer, or Q7 entries
        if limit:
            return limit
        busy = next((x for x in lines[-15:] if tmux.BUSY_RE.search(x)), None)
        if busy is not None:  # a running turn that moves nothing: a hung tool or turn, not an idle prompt
            return "unknown", redact(busy)
        if drafted:  # the matched line is the rule (`─── ↑ 1 more ───`), never the draft text
            return "idle_prompt", redact(re.sub(r"─{4,}", "───", lines[span[0]]))
        return "idle_prompt", redact(lines[span[0] + 1])
    for _, rx in NAMED_DIALOGS:
        hit = next((x for x in lines if rx.search(x)), None)
        if hit is not None:
            return "dialog", redact(hit)
    limit = _limit(lines[-BOTTOM:])  # the limit message in place of the box
    if limit:
        return limit
    hit = next((x for x in lines if tmux.MENU_RE.match(x) or SELECT_RE.search(x)), None)
    if hit is not None:
        return "dialog", redact(hit)
    last = next((x for x in reversed(lines) if x.strip()), None)
    return "unknown", redact(last) if last is not None else None


def cause(screen: str | None, *, pane_alive: bool = True, no_session: bool = False) -> tuple[str, str | None]:
    """(label, redacted matched line or None) for a STALLED lead's pane.

    `screen` is one capture of the pane (None: no capture possible). `pane_alive` False: the pane is gone. `no_session`
    is the caller's transcript fact (W1: the transcript path is missing, or not growing while projmux says delivered);
    a blocker on screen (a limit or a dialog) still wins, since it is the reason; it replaces only `idle_prompt` and
    `unknown`."""
    if screen is None or not pane_alive:
        return "pane_dead", None
    label, line = _screen_cause(_lines(screen))
    if no_session and label in ("idle_prompt", "unknown"):
        return "no_session", None
    return label, line


# ---------------------------------------------------------------- W6 config (read per call, never stored)
def config_from_toml(text: str) -> LivenessConfig:
    """`[liveness]` of .mesh/config.toml: `stall_after_min` an integer 5-240, `held_items` a list of item ids."""
    try:
        raw = tomllib.loads(text).get("liveness", {})
    except tomllib.TOMLDecodeError as exc:
        raise InvalidArgs(f"config.toml: {exc}") from exc
    if not isinstance(raw, dict):
        raise InvalidArgs("config.toml: [liveness] must be a table")
    d = LivenessConfig()
    n = raw.get("stall_after_min", d.stall_after_min)
    if isinstance(n, bool) or not isinstance(n, int) or not 5 <= n <= 240:
        raise InvalidArgs("config.toml: liveness.stall_after_min must be an integer from 5 to 240")
    held = raw.get("held_items", list(d.held_items))
    if not isinstance(held, list) or not all(isinstance(i, str) and re.fullmatch(ITEM_ID_PATTERN, i) for i in held):
        raise InvalidArgs("config.toml: liveness.held_items must be a list of item ids")
    return LivenessConfig(n, tuple(held))


def read_config(root: str | Path) -> LivenessConfig:
    """Read on every call (L2: the PM edits it without a restart). No file: the defaults."""
    try:
        text = (Path(root) / ".mesh" / "config.toml").read_text(encoding="utf-8")
    except FileNotFoundError:
        return LivenessConfig()
    return config_from_toml(text)


# ---------------------------------------------------------------- W1 facts -> rows (pure)
ACTIVE = (Phase.RUNNING, Phase.VERIFYING)
SEEN, UNKNOWN_LINE, ALERT = "liveness_seen", "liveness_unknown", "stall_alert"
BLIND_PASSES = 3  # W7


def iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def screen_sha256(screen: str) -> str:
    return hashlib.sha256(screen.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class LeadFacts:
    """What one pass learned about one lead. Times are epoch seconds."""

    role: str
    uid: str | None  # None: no live agent (present False) or projmux unavailable (present None)
    present: bool | None
    item_ids: tuple[str, ...]  # its running / verifying items, held items left out
    transcript_mtime: float | None = None  # None: projmux reports no transcript path, or no such file
    subagent_mtime: float | None = None  # the newest `<transcript>/subagents/*.jsonl`
    transcript_known: bool = True  # False: the projmux call failed or timed out
    screen: str | None = None  # one plain capture; None: no capture (see the two flags)
    screen_known: bool = True  # False: the projmux pane lookup or the tmux capture failed or timed out
    pane_alive: bool = True  # False: projmux reports no tmux pane for the agent
    pane: str | None = None  # its tmux pane id (`%N`): where W4 raises attention
    delivered_at: float | None = None  # PF-033: the latest history time of an item whose order projmux delivered


def targets(doc: Doc | None, live: Mapping[str, Sequence[str]] | None, cfg: LivenessConfig) -> list[tuple]:
    """[(role, uid, present, item_ids)] sorted by role then uid: one per live agent of a lead role, one per role
    without one (present False; None when projmux is unavailable). The roles are the ones `mesh_status` lists."""
    items = sorted(doc.items.values(), key=lambda i: i.id) if doc else []
    held = set(cfg.held_items)
    out = []
    for role in lead_roles(doc, live):
        ids = tuple(i.id for i in items if i.contract.role == role and i.phase in ACTIVE and i.id not in held)
        uids = sorted(live.get(role, ())) if live is not None else []
        if uids:
            out.extend((role, uid, True, ids) for uid in uids)
        else:
            out.append((role, None, None if live is None else False, ids))
    return out


def _screen_ref(history: Sequence[dict], uid: str | None) -> tuple[str | None, dict[str, str]]:
    """Q1: the hash the screen is compared with (the lead's latest liveness_seen line or, when a stall_alert line came
    after it, that alert's hash), and the time of the latest seen line per hash."""
    ref, seen_at = None, {}
    for line in history:
        if line.get("lead_uid") != uid or not isinstance(line.get("sha256"), str):
            continue
        if line.get("type") == SEEN:
            ref = line["sha256"]
            seen_at[ref] = line.get("at", "")
        elif line.get("type") == ALERT:
            ref = line["sha256"]
    return ref, seen_at


def _row(f: LeadFacts, state: str, since=None, last=None, label=(None, None), baseline=False) -> dict:
    """`screen_baseline` (PM ruling Q8): the state rests on a first-seen screen (live only because the watch had no
    line to compare that screen with). `draft` (WO-0076 A): the input box holds an unsent draft."""
    return {"role": f.role, "uid": f.uid, "state": state, "since": since, "last_activity": last, "cause": label[0],
            "cause_line": label[1], "item_ids": list(f.item_ids), "screen_baseline": baseline,
            "draft": draft(f.screen)}  # fmt: skip


def assess(f: LeadFacts, history: Sequence[dict], now_s: float, cfg: LivenessConfig) -> tuple[dict, dict | None]:
    """One lead's row and at most one liveness_seen line: for a lead with an item, when its screen differs from the
    reference (Q1), whether or not its files move (WO-0076 F1: so the quiet time of a lead that just finished a turn
    runs from the last real change, not from the first quiet pass). A first sight of a screen (nothing to compare
    with) counts as a change: a lead is never stalled on a screen the watch has not seen before."""
    if f.present is False:
        return _row(f, "absent"), None
    if f.present is None:
        return _row(f, "unknown"), None
    if not f.item_ids:  # W1: a stall needs a running / verifying item; nothing to probe
        return _row(f, "live"), None
    quiet_s = cfg.stall_after_min * 60
    files = [t for t in (f.transcript_mtime, f.subagent_mtime) if t is not None]
    files_moved = any(now_s - t < quiet_s for t in files)
    screen_at, line, first_sight = None, None, False
    if f.screen is not None:
        h = screen_sha256(f.screen)
        ref, seen_at = _screen_ref(history, f.uid)
        first_sight = ref is None
        if ref != h:
            screen_at = now_s
            line = {"type": SEEN, "lead_uid": f.uid, "item_ids": list(f.item_ids), "sha256": h, "at": iso(now_s)}
        else:
            screen_at = instant(seen_at.get(h))  # None when only an alert carries this hash
    signals = files + ([screen_at] if screen_at is not None else [])
    last = max(signals) if signals else None
    last_iso = iso(last) if last is not None else None
    if last is not None and now_s - last < quiet_s:
        return _row(f, "live", last=last_iso, baseline=first_sight and not files_moved), line
    if not (f.transcript_known and f.screen_known):
        return _row(f, "unknown", last=last_iso), line
    no_session = f.transcript_mtime is None or (f.delivered_at is not None and f.transcript_mtime < f.delivered_at)
    label = cause(f.screen, pane_alive=f.pane_alive, no_session=no_session)
    return _row(f, "stalled", iso(last + quiet_s) if last is not None else None, last_iso, label), line


def _key(row: Mapping) -> str:
    return row["uid"] if row.get("uid") else f"role:{row['role']}"


def unknown_line(rows: Sequence[Mapping], history: Sequence[dict], at: str) -> dict | None:
    """W7: one line per pass naming every unknown lead; after a pass with unknowns, one line naming none (it ends the
    run); otherwise nothing."""
    keys = [_key(r) for r in rows if r["state"] == "unknown"]
    prev = next((x for x in reversed(history) if x.get("type") == UNKNOWN_LINE), None)
    if keys or (prev is not None and prev.get("lead_uids")):
        return {"type": UNKNOWN_LINE, "lead_uids": keys, "at": at}
    return None


def _at(line: Mapping) -> float:
    return instant(line.get("at")) or 0.0


def due_alerts(rows: Sequence[Mapping], history: Sequence[dict], cfg: LivenessConfig) -> list[dict]:
    """The alerts a pass owes (slice 4 sends them), from its rows and the events lines including its own.
      stall        (Q2) a stalled lead's items with no stall_alert line for (lead, item) at or after its last activity
      watch_blind  (W7) the lead is in each of the last BLIND_PASSES liveness_unknown lines and no watch_blind alert
                   was written since the first of them"""
    out = []
    blind_lines = [x for x in history if x.get("type") == UNKNOWN_LINE]
    alerts = [x for x in history if x.get("type") == ALERT]
    for row in rows:
        key = _key(row)
        mine = [a for a in alerts if a.get("lead_uid") == key]
        if row["state"] == "stalled":
            last = instant(row.get("last_activity"))
            covered = {i for a in mine if last is None or _at(a) >= last for i in a.get("item_ids", [])}
            todo = [i for i in row["item_ids"] if i not in covered]
            if todo:
                out.append({"kind": "stall", "lead_uid": key, "role": row["role"], "item_ids": todo,
                            "cause": row["cause"], "episode": row.get("last_activity") or ""})  # fmt: skip
        elif row["state"] == "unknown":
            run = []
            for x in reversed(blind_lines):
                if key not in x.get("lead_uids", []):
                    break
                run.append(x)
            if len(run) < BLIND_PASSES or any(a.get("cause") == "watch_blind" and _at(a) >= _at(run[-1]) for a in mine):
                continue
            out.append({"kind": "watch_blind", "lead_uid": key, "role": row["role"],
                        "item_ids": list(row.get("item_ids", [])), "cause": "watch_blind",
                        "episode": run[-1].get("at", "")})  # fmt: skip
    return out


@dataclass(frozen=True, slots=True)
class Pass:
    rows: tuple[dict, ...]
    lines: tuple[dict, ...]  # the events lines this pass would append (only `--once` writes them)
    due: tuple[dict, ...]
    clears: tuple[tuple[str, str], ...] = ()  # WO-0076 Q11: (lead uid, tmux pane) whose @mesh_stall marker to unset


def marker_pending(history: Sequence[dict], uid: str | None) -> bool:
    """Q11: the lead's latest alert set the @mesh_stall marker and no liveness_seen line since records it cleared."""
    pending = False
    for line in history:
        if line.get("lead_uid") != uid:
            continue
        if line.get("type") == ALERT and line.get("marker"):
            pending = True
        elif line.get("type") == SEEN and line.get("marker_cleared"):
            pending = False
    return pending


def decide(facts: Sequence[LeadFacts], history: Sequence[dict], now: str, cfg: LivenessConfig) -> Pass:
    now_s = instant(now)
    if now_s is None:
        raise InvalidArgs("liveness: the clock gave an unreadable time")
    rows, lines = [], []
    for f in facts:
        row, line = assess(f, history, now_s, cfg)
        rows.append(row)
        if line is not None:
            lines.append(line)
    blind = unknown_line(rows, history, now)
    if blind is not None:
        lines.append(blind)
    by_key = {_key(r): (f, r) for f, r in zip(facts, rows)}
    due = []
    for d in due_alerts(rows, [*history, *lines], cfg):
        f, r = by_key[d["lead_uid"]]
        due.append({**d, "sha256": screen_sha256(f.screen) if f.screen is not None else None, "pane": f.pane,
                    "cause_line": r["cause_line"], "draft": r["draft"]})  # fmt: skip
    clears = tuple((f.uid, f.pane) for f, r in zip(facts, rows)
                   if r["state"] == "live" and f.uid and f.pane and marker_pending(history, f.uid))  # fmt: skip
    return Pass(tuple(rows), tuple(lines), tuple(due), clears)



# ---------------------------------------------------------------- I/O: facts, history, rows (read-only)
def _mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _transcript(pmx: Projmux, uid: str) -> tuple[bool, float | None, float | None]:
    """(known, transcript mtime, newest subagent mtime); subagents: `<transcript minus .jsonl>/subagents/*.jsonl`."""
    try:
        _, path = pmx.claude_session(uid)
    except ProjmuxUnavailable:
        return False, None, None
    if not path:
        return True, None, None
    p = Path(path)
    subs = [m for m in (_mtime(x) for x in p.with_suffix("").joinpath("subagents").glob("*.jsonl")) if m is not None]
    return True, _mtime(p), max(subs, default=None)


def _delivered_at(items: Sequence[Item]) -> float | None:
    """PF-033 (proxy: projmux keeps no delivery time): the latest history time of an item whose latest dispatch send
    was delivered."""
    times = []
    for item in items:
        sends = [a for a in item.pending_actions if a.kind is ActionKind.DISPATCH_SEND]
        if sends and attempt_log(sends[-1])[-1:] == ["delivered"] and item.history:
            t = instant(item.history[-1].at)
            if t is not None:
                times.append(t)
    return max(times, default=None)


def gather(doc: Doc | None, live: Mapping[str, Sequence[str]] | None, agents: Sequence[Agent] | None, pmx: Projmux,
           screens: tmux.Tmux, cfg: LivenessConfig) -> list[LeadFacts]:  # fmt: skip
    """The facts of every target. Probes only a live lead that holds a running / verifying item."""
    by_uid = {a.uid: a for a in agents or ()}
    panes: dict[str, str | None] | None = None  # `get panes`, asked once, on the first lead that needs it
    screen_ok = True
    out = []
    for role, uid, present, ids in targets(doc, live, cfg):
        if not present or not ids:
            out.append(LeadFacts(role, uid, present, ids))
            continue
        known, t_mtime, s_mtime = _transcript(pmx, uid)
        if panes is None:
            try:
                panes = {p.uid: p.tmux_id for p in pmx.panes()}
            except ProjmuxUnavailable:
                panes = {}
                screen_ok = False
            else:
                screen_ok = True
        pane_uid = by_uid[uid].pane_uid if uid in by_uid else None
        tmux_id = panes.get(pane_uid) if pane_uid else None
        screen, screen_known, alive = None, screen_ok, tmux.valid_pane_id(tmux_id)
        if screen_ok and alive:
            try:
                screen = screens.capture(tmux_id)
            except tmux.TmuxFailed:
                screen_known = False
        items = [doc.items[i] for i in ids] if doc else []
        out.append(LeadFacts(role, uid, True, ids, transcript_mtime=t_mtime, subagent_mtime=s_mtime,
                             transcript_known=known, screen=screen, screen_known=screen_known,
                             pane_alive=alive or not screen_ok, delivered_at=_delivered_at(items),
                             pane=tmux_id if alive else None))  # fmt: skip
    return out


def history(events_lines: Sequence[dict]) -> list[dict]:
    """The liveness lines of events.jsonl, in log order."""
    return [x for x in events_lines if isinstance(x, dict) and x.get("type") in (SEEN, UNKNOWN_LINE, ALERT)]


def rows(doc: Doc | None, live: Mapping[str, Sequence[str]] | None, agents: Sequence[Agent] | None,
         pmx: Projmux, screens: tmux.Tmux, events_lines: Sequence[dict], now: str, cfg: LivenessConfig
         ) -> tuple[dict, ...]:  # fmt: skip
    """W3 rows of one read-only pass (no line written, no alert). No document: no rows."""
    if doc is None:
        return ()
    return decide(gather(doc, live, agents, pmx, screens, cfg), history(events_lines), now, cfg).rows



def live_agents(pmx: Projmux, root: str | Path) -> tuple[tuple[Agent, ...] | None, dict | None]:
    """ONE `get agents` and the live non-pm members by role (`mesh_status`'s rule); (None, None) when projmux fails."""
    try:
        agents = pmx.agents()
    except ProjmuxUnavailable:
        return None, None
    live: dict[str, tuple[str, ...]] = {}
    for a in pmx.live_members(root, agents=agents):
        if a.role != "pm":
            live[a.role] = (*live.get(a.role, ()), a.uid)
    return agents, live


# ---------------------------------------------------------------- W5 + W4: `mesh liveness --once`
MESSAGE_MAX = 1000  # bytes: the PM message is a pointer, never a report
BRIDGE = Path("scripts") / "slack" / "slack_bridge.py"
SLACK_KEYS = ("SLACK_BOT_TOKEN", "SLACK_CHANNEL_ID")
SLACK_TIMEOUT_S = 30.0


def message_ref(d: Mapping) -> str:
    """The same ref for every send of one episode (projmux deduplicates on it); a new episode gets a new one."""
    key = "|".join([d["kind"], d["lead_uid"], ",".join(d["item_ids"]), d.get("episode", "")])
    return "mesh-liveness-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def message(d: Mapping) -> str:
    """The PM's pointer: role, uid, items, cause, the redacted matched line, the recovery hint. No other screen text."""
    items = list(d["item_ids"])
    shown = ", ".join(items[:10]) + (f" (+{len(items) - 10} more)" if len(items) > 10 else "")
    what = "cannot be read by the watch" if d["kind"] == "watch_blind" else "is stalled"
    seen = f' (matched: "{d["cause_line"]}")' if d.get("cause_line") else ""
    drafted = " An unsent draft is in its input box." if d.get("draft") else ""
    text = (
        "From the mesh liveness watch (an automatic check, not the operator): "
        f"lead {d['role']} ({d['lead_uid']}) {what} on {shown or 'no item'}; cause {d['cause']}{seen}.{drafted} "
        f"{hints.LIVENESS_RECOVERY.get(d['cause'], hints.LIVENESS_RECOVERY['unknown'])}. The operator recovers it; the "
        "watch never types into a pane. Rows: `.mesh/bin/mesh liveness --json`."
    )
    return text.encode("utf-8")[:MESSAGE_MAX].decode("utf-8", "ignore")


def slack_ready(root: Path) -> bool:
    """Ruling Q5: the bridge script exists and the root .env names both keys (presence only; no value is kept)."""
    if not (root / BRIDGE).is_file():
        return False
    try:
        text = (root / ".env").read_text(encoding="utf-8")
    except OSError:
        return False
    keys = {ln.strip().removeprefix("export ").split("=", 1)[0].strip() for ln in text.splitlines() if "=" in ln}
    return all(k in keys for k in SLACK_KEYS)


def _slack(root: Path, env: Mapping[str, str], text: str, ref: str) -> bool:
    """`python3 scripts/slack/slack_bridge.py send <file>`: the text in a 0600 file under .mesh/ (never named
    .env*), deleted in finally. A failure is quiet: False."""
    rel = Path(".mesh") / f"liveness-alert-{ref}.txt"
    path = root / rel
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with open(fd, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        r = runner.run(["python3", str(BRIDGE), "send", str(rel)], timeout=SLACK_TIMEOUT_S, cwd=root, env=dict(env))
        return r.ok
    except OSError:
        return False
    finally:
        path.unlink(missing_ok=True)


MARKER = "@mesh_stall"  # WO-0076 Q11: the watch's own pane option; projmux's and the operator's are never touched
TOGGLE_FROM = ("",)  # Q12: toggle only an unflagged pane; "reply" is already visible (only @mesh_stall is set)
# projmux's attention states are "", "busy" and "reply"; `attention toggle` sets "reply" (and a `✳ ` title) or, on a
# pane whose title already starts with `✳`, clears it (projmux source, internal/app/attention.go). The flag is "reply".
FLAGGED = "reply"
PM_ERRORS = projmux.SEND_ERRORS


def _marker(screens: tmux.Tmux, pane: str, value: str | None) -> bool:
    """Set (value) or unset (None) the watch's @mesh_stall option of one pane; nothing else."""
    args = ["set-option", "-p", "-t", pane, MARKER, value] if value else ["set-option", "-p", "-u", "-t", pane, MARKER]
    try:
        screens._run(*args)
    except tmux.TmuxFailed:
        return False
    return True


def _attention(pmx: Projmux, socket: str, pane: str | None, flags, failed_before: bool, line: dict) -> None:
    """Q11/Q12: toggle projmux attention only from an empty state, read it back, record before / after."""
    flagged = flags()
    if flagged is None or not pane or pane not in flagged:  # Q4: the list failed (or no pane): never toggle blind
        line["attention_skipped"] = True
        return
    before = flagged[pane]
    if before not in TOGGLE_FROM:  # Q9/Q12: reply, busy or any other state: never toggled; the state is recorded
        line["attention_skipped"] = before
        return
    if failed_before:  # Q11: a toggle that did not flag is not tried again in the same episode
        line["attention_skipped"] = "failed_earlier"
        return
    toggled = pmx.attention_toggle(pane, socket=socket)
    try:
        after = pmx.attention_flags(socket=socket).get(pane)
    except ProjmuxUnavailable:
        after = None
    if after is not None:
        flagged[pane] = after
    line.update(attention_before=before, attention_after=after)
    if not toggled or after != FLAGGED:
        line["attention_failed"] = True


def _alert(root: Path, env: Mapping[str, str], doc: Doc, pmx: Projmux, screens: tmux.Tmux, d: Mapping, now: str,
           flags, socket: str, earlier: Sequence[dict]) -> dict:  # fmt: skip
    """W4 (a)-(d) for one due alert; the returned stall_alert line records what happened."""
    line = {"type": ALERT, "lead_uid": d["lead_uid"], "role": d["role"], "item_ids": list(d["item_ids"]),
            "cause": d["cause"], "sha256": d.get("sha256"), "episode": d.get("episode", ""), "at": now}  # fmt: skip
    if d.get("draft"):
        line["draft"] = True
    pane = d.get("pane")
    if pane:
        line["marker"] = _marker(screens, pane, d["cause"])
    failed_before = any(a.get("lead_uid") == d["lead_uid"] and a.get("episode") == line["episode"]
                        and a.get("attention_failed") for a in earlier)  # fmt: skip
    _attention(pmx, socket, pane, flags, failed_before, line)
    text, ref = message(d), message_ref(d)
    pm_uid = pin.pinned(doc)
    if pm_uid is None:
        line.update(pm_sent=False, pm_skipped="no_pinned_pm")
    else:  # Q10: the pinned PM is the source and the target (a self-message): it delivers from outside any pane
        sent = pmx.send(pm_uid, pm_uid, text, ref)
        line["pm_sent"] = sent.delivered
        if not sent.delivered:
            line["pm_error"] = sent.error or "failed"
    if slack_ready(root):
        line["slack"] = "sent" if _slack(root, env, text, ref) else "failed"
    return line


def pass_env(env: Mapping[str, str]) -> dict[str, str]:
    """WO-0076 F2: the env of the pass's projmux and tmux calls, without the caller's pane (TMUX, TMUX_PANE,
    projmux's PMX_INTERNAL_*): a pass reads the same from a pane as from the timer. `attention` alone gets TMUX back,
    naming projmux's server (Projmux._run)."""
    return {k: v for k, v in env.items() if k not in ("TMUX", "TMUX_PANE") and not k.startswith("PMX_INTERNAL_")}


def once(root: str | Path, env: Mapping[str, str], now: str) -> dict:
    """W5: one pass, then return. The only state is events lines: this pass's liveness_seen / liveness_unknown lines,
    then one stall_alert line per due alert after its attention, PM message and Slack send. Nothing is typed into a
    pane; nothing is resumed, relaunched or answered. InvalidArgs: an unparsable `[liveness]` section."""
    root = Path(root)
    cfg = read_config(root)
    st = Store(root / ".mesh")
    if not st.initialized():
        return {"rows": 0, "lines": 0, "alerts": 0}
    doc = st.read().doc
    calls = pass_env(env)  # F2: the same calls from a pane and from the systemd timer
    socket = projmux.projmux_socket(env)
    pmx, screens = Projmux(calls), tmux.Tmux(calls)
    agents, live = live_agents(pmx, root)
    hist = history(st.event_lines())
    p = decide(gather(doc, live, agents, pmx, screens, cfg), hist, now, cfg)
    lines = [dict(x) for x in p.lines]
    for uid, pane in p.clears:  # Q11: live again: only the watch's own marker goes; attention is never touched
        ok = _marker(screens, pane, None)
        for x in lines:
            if x.get("type") == SEEN and x.get("lead_uid") == uid:
                x["marker_cleared"] = ok
    for line in lines:
        st.append_liveness(line)
    cache: list = []

    def flags():  # `attention list` at most once per pass, and only when an alert is due
        if not cache:
            try:
                cache.append(pmx.attention_flags(socket=socket))
            except ProjmuxUnavailable:
                cache.append(None)
        return cache[0]

    earlier = [x for x in hist if x.get("type") == ALERT]
    for d in p.due:
        line = _alert(root, env, doc, pmx, screens, d, now, flags, socket, earlier)
        st.append_liveness(line)
        earlier.append(line)
    return {"rows": len(p.rows), "lines": len(p.lines), "alerts": len(p.due)}


# ---------------------------------------------------------------- W8: the per-user systemd timer (ruling Q6)
TEMPLATES = Path(__file__).resolve().parents[1] / "templates" / "systemd"
UNIT_PREFIX = "supervisor-mesh-liveness-"
SAFE_PATH = re.compile(r"/[A-Za-z0-9._/-]*")  # no space, quote, $, backtick, ;, &, |, %, \, @, newline, glob, ...
SYSTEMCTL_TIMEOUT_S = 15.0
# Ruling Q9: the programs of `.mesh/bin/mesh liveness --once`: the launcher's python3 (also the Slack bridge), projmux
# and tmux (their adapters) and git (named by the ruling; no --once call today). Only their dirs go in ExecSearchPath=.
ONCE_TOOLS = ("python3", "projmux", "tmux", "git")
TEMP_ROOTS = ("/tmp",)  # with $TMPDIR, a reboot may empty them
MNT = "/mnt/"  # WSL host drives: not a place for a timer's tools


class LivenessRefused(InvalidArgs):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def unit_names(root: str | Path) -> tuple[str, str]:
    """(service, timer): `supervisor-mesh-liveness-<name>-<sha8>`, the durable worktree root's key (git._leaf)."""
    from .git import _leaf  # THE project key (git.durable_root uses it); one definition

    key = UNIT_PREFIX + _leaf(root)
    return f"{key}.service", f"{key}.timer"


def _safe_root(root: str | Path) -> str:
    real = os.path.realpath(root)
    if not SAFE_PATH.fullmatch(real):
        raise LivenessRefused("unsafe_path", "the project path holds characters a unit file cannot carry safely "
                              "(only letters, digits, . _ - / are allowed); move the project, then retry")  # fmt: skip
    return real


def check_tool_dir(d: str, tmpdir: str | None = None) -> None:
    """Q9: a tool directory the timer may search: a safe path, not under the temp roots ($TMPDIR too; a `claude-*`
    scratch tree lives there), not /mnt/, no `scratchpad` component, not group- or world-writable."""
    parts = Path(d).parts
    temps = [os.path.realpath(t) for t in (*TEMP_ROOTS, *([tmpdir] if tmpdir else []))]
    under_temp = any(d == t or d.startswith(t.rstrip("/") + "/") for t in temps)
    scratch = "scratchpad" in parts
    unsafe = not SAFE_PATH.fullmatch(d) or under_temp or d.startswith(MNT) or d == MNT.rstrip("/") or scratch
    if not unsafe:
        try:
            unsafe = bool(os.stat(d).st_mode & 0o022)
        except OSError:
            unsafe = True
    if unsafe:
        why = "a tool directory is temporary, a host drive, a scratch tree, writable by others or unsafe to name"
        raise LivenessRefused("unsafe_tool_dir", why + ": install the tool elsewhere")


def search_path(env: Mapping[str, str]) -> list[str]:
    """Q9: the directories of ONCE_TOOLS as `shutil.which` finds them on `env`'s PATH (resolved, deduplicated, in tool
    order), each checked. Never the PATH itself."""
    import shutil

    dirs: list[str] = []
    for tool in ONCE_TOOLS:
        found = shutil.which(tool, path=env.get("PATH", ""))
        if not found:
            raise LivenessRefused("tool_missing", f"{tool} is not on the PATH: install it, then retry")
        d = os.path.realpath(os.path.dirname(found))
        check_tool_dir(d, env.get("TMPDIR"))
        if d not in dirs:
            dirs.append(d)
    return dirs


def render_units(root: str | Path, env: Mapping[str, str]) -> dict[str, str]:
    """{name: text} for the two units: the project path, the unit name and the tool directories (Q9), never an env
    value."""
    real = _safe_root(root)
    svc, tmr = unit_names(root)
    fill = {"<root>": real, "<name>": Path(real).name, "<service>": svc, "<search_path>": ":".join(search_path(env))}
    out = {}
    for name, template in ((svc, "liveness.service"), (tmr, "liveness.timer")):
        text = (TEMPLATES / template).read_text(encoding="utf-8")
        for k, v in fill.items():
            text = text.replace(k, v)
        out[name] = text
    return out


def unit_dir(env: Mapping[str, str]) -> Path | None:
    base = env.get("XDG_CONFIG_HOME") or (str(Path(env["HOME"]) / ".config") if env.get("HOME") else None)
    return Path(base) / "systemd" / "user" if base else None


def units_installed(root: str | Path, env: Mapping[str, str]) -> bool | None:
    """A read-only stat: the timer unit file of this project exists (None: no config dir is named)."""
    d = unit_dir(env)
    return None if d is None else (d / unit_names(root)[1]).is_file()


def _systemctl(run, env: Mapping[str, str], *args: str) -> bool:
    return run(["systemctl", "--user", *args], timeout=SYSTEMCTL_TIMEOUT_S, env=dict(env)).ok


def _ready(run, env: Mapping[str, str]) -> Path:
    d = unit_dir(env)
    if d is None or not _systemctl(run, env, "show-environment"):  # its output (env values) is never read
        raise LivenessRefused("systemd_absent", "`systemctl --user` is not usable here: no per-user timer can be "
                              "installed (run the watch by hand: `.mesh/bin/mesh liveness --once`)")  # fmt: skip
    return d


def install(root: str | Path, env: Mapping[str, str], *, yes: bool = False, dry_run: bool = False, run=None,
            out=print) -> int:  # fmt: skip
    """Operator only (W8): print both units; only with `yes` (and no `dry_run`) write them to
    ${XDG_CONFIG_HOME:-~/.config}/systemd/user/, then `daemon-reload` and `enable --now` the timer."""
    run = run or runner.run
    units = render_units(root, env)
    for name, text in units.items():
        out(f"# {name}\n{text}")
    if not yes or dry_run:
        out("# nothing installed: read the units above, then rerun with --yes")
        return 0
    if not (Path(root) / ".mesh" / "bin" / "mesh").is_file():
        raise LivenessRefused("launcher_missing", "no .mesh/bin/mesh launcher: run mesh_init first")
    d = _ready(run, env)
    d.mkdir(parents=True, exist_ok=True)
    for name, text in units.items():
        (d / name).write_text(text, encoding="utf-8")
    ok = _systemctl(run, env, "daemon-reload") and _systemctl(run, env, "enable", "--now", unit_names(root)[1])
    out("# installed and enabled" if ok else "# units written, but systemctl failed: see `systemctl --user status`")
    return 0 if ok else 1


def uninstall(root: str | Path, env: Mapping[str, str], *, yes: bool = False, dry_run: bool = False, run=None,
              out=print) -> int:  # fmt: skip
    """Operator only (W8): disable the timer, remove both unit files, `daemon-reload`. Without `yes` (or with
    `dry_run`) it prints the plan only."""
    run = run or runner.run
    svc, tmr = unit_names(root)
    d = unit_dir(env)
    where = d if d is not None else Path("~/.config/systemd/user")
    out(f"# plan: systemctl --user disable --now {tmr}; remove {where / svc} and {where / tmr}; daemon-reload")
    if not yes or dry_run:
        return 0
    d = _ready(run, env)
    _systemctl(run, env, "disable", "--now", tmr)  # a timer that was never enabled: nothing to disable
    for name in (svc, tmr):
        (d / name).unlink(missing_ok=True)
    ok = _systemctl(run, env, "daemon-reload")
    out("# removed" if ok else "# files removed, but daemon-reload failed")
    return 0 if ok else 1
