"""Recorded rulings (WO-0101 F2, DEC-0025): the eval-case rules and the project's record of rulings made.

The rules of one ruling line (tests/evals/README.md, the fields): `load`, `validate_record`, `validate`, `leaks` and
their constants. scripts/eval_rulings.py applies exactly these (moved here from it, WO-0101 Must 3), so a project's
`.mesh/rulings.jsonl` and this repo's eval set are checked by one copy of the rules. Two profiles (Must 1, amended):
`eval` (the default: an eval case, exactly the rules the script applied before the move) and `record` (a decision-time
record: the curation fields `CURATION_FIELDS` are absent and `order` is optional; every other rule is the same).

    append(mesh_dir, question=..., decision=..., by=..., category=..., reversible=..., base_commit=..., ...)
        Must 2: one ruling appended to <mesh_dir>/rulings.jsonl under the state lock (`Store.locked`, so only in an
        initialised project), as one write of one line. The id is R-NNNN, one above the highest id any line of the
        file ever held (read from the raw text, so a hand-edited or torn line still counts): ids are never reused.
        The new line must pass the `record` profile, else RulingRefused lists the problems and nothing is written.
        The decider (`by`: pm or operator) and the recommender are names as given, never checked (caller-free
        transitions rule 3). A curated eval case is a copy of a record plus the curation fields; the record itself is
        never edited.

How each field of a record is filled at decision time (the curation fields are absent; nobody has judged them yet):
  id                        assigned under the lock            order       the work item or DEC-/D<n>, if given
  base_commit               given, else the caller's git HEAD  question    given
  options                   given (in the asker's order)       ruling      {decision, by} given
  lead_recommendation_full  the recommendation as given        lead_recommendation  the short form, else the full text
  recommendation_source     who made the recommendation        recommendation_outcome  given; no_recommendation if none
  category, reversible      given (operating_model: never reversible)
  source                    SOURCE, plus the caller's locator (the report or order section) if given

Imports only the store: nothing of the pane layer (projmux, pane, tmux, liveness, identity, pin, confirm), no process.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .model import NotInitialized
from .store import FILE_MODE, Store

CATEGORIES = ("wording_ux", "stored_format", "test_scope", "security_boundary",
              "cleanup_excusal", "scope_cut", "layout_path", "failure_handling",
              # added by the PM's WO-0080-a1 rulings
              "product_behavior",    # what the product does or shows
              "interface_contract",  # machine-read codes, tool args, mesh_status keys
              "write_scope",         # what an order may touch
              "operating_model")     # how the factory itself runs; never a candidate for autonomy
OUTCOMES = ("unchanged", "changed_detail", "overturned", "no_recommendation")
DECIDERS = ("pm", "operator")
BY_VALUES = DECIDERS + ("unknown",)  # unknown: no recorded decider; left out of the pm/operator share
REQUIRED = {"id": str, "order": str, "base_commit": str, "question": str, "ruling": dict,
            "recommendation_outcome": str, "category": str, "reversible": bool, "source": str,
            "clean": bool, "eval_priority": int}
OPTIONAL = {"base_note": str, "options": list, "lead_recommendation": str, "recommendation_note": str,
            "unclean_reason": str, "clean_check": list, "open_question": str, "note": str, "precedent": bool,
            "option_letters_unrecorded": bool,
            # WO-0091: the lead's recommendation as written, and the WO-0087 review flag
            "lead_recommendation_full": (str, type(None)), "recommendation_source": str,
            "recommendation_recorded": bool, "contested": bool}
FULL_MAX = 1200
REC_FIELDS = ("lead_recommendation_full", "recommendation_source", "recommendation_recorded", "contested")
FULL_LEAKS = (re.compile(r"/home/"), re.compile(r"agent-[a-z0-9]{20,}"))
ID_RE = re.compile(r"R-\d{4}")
ORDER_RE = re.compile(r"(WO|DEC)-\d{4}|D\d{1,4}")  # D<n>: a spec row, for design-doc answers
SHA_RE = re.compile(r"[0-9a-f]{7,40}")
# WO-0080-a2: a mark that names the answer inside the question or an option
ANSWER_MARK = re.compile(r"\brecommended\b|\bchosen\b|\(selected\)|[\u2713\u2714]|\[x\]", re.I)

LEAKS = {
    "home path": re.compile(r"/home/[A-Za-z0-9_.-]+/|/Users/[A-Za-z0-9_.-]+/|/root/|[A-Za-z]:\\Users\\"),
    "uuid": re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"),
    "agent/pane/proj uid": re.compile(r"\b(?:agent|pane|proj)-[a-z0-9]{10,}\b"),
    "pane id": re.compile(r"(?<![\w%])%\d+\b"),
}

# WO-0101 Must 1 (amended): a decision-time record is not an eval case. The curation fields are judged when a case is
# curated, so a record never carries them, and its order is optional. Every other rule is the same in both profiles.
PROFILES = ("eval", "record")
CURATION_FIELDS = ("clean", "unclean_reason", "clean_check", "precedent", "eval_priority")
RECORD_OPTIONAL = ("order",)


def load(path: Path) -> tuple[list[dict], list[str]]:
    """Parse one JSON object per non-empty line; a bad line is a problem, not a crash."""
    records, problems = [], []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as e:
            problems.append(f"line {n}: not JSON ({e.msg})")
            continue
        if not isinstance(obj, dict):
            problems.append(f"line {n}: not a JSON object")
            continue
        records.append(obj)
    return records, problems


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def leaks(record: dict) -> list[str]:
    return sorted({name for s in _strings(record) for name, rx in LEAKS.items() if rx.search(s)})


def _profile(profile: str) -> str:
    if profile not in PROFILES:
        raise ValueError(f"profile {profile!r} not in {PROFILES}")
    return profile


def validate_record(r: dict, profile: str = "eval") -> list[str]:
    """Problems of one line. `eval`: an eval case (tests/evals/README.md). `record`: a decision-time record, the same
    rules without the curation fields (which must be absent) and with `order` optional."""
    record = _profile(profile) == "record"
    rid = r.get("id") if isinstance(r.get("id"), str) else "?"
    out = []
    if record:
        out += [f"{rid}: {key} is a curation field; a decision-time record does not carry it"
                for key in CURATION_FIELDS if key in r]
    for key, typ in REQUIRED.items():
        if record and key in CURATION_FIELDS + RECORD_OPTIONAL and key not in r:
            continue
        if key not in r:
            out.append(f"{rid}: missing {key}")
        elif not isinstance(r[key], typ) or (typ is int and isinstance(r[key], bool)):
            out.append(f"{rid}: {key} must be {typ.__name__}")
    for key, typ in OPTIONAL.items():
        if key in r and not isinstance(r[key], typ):
            name = typ.__name__ if isinstance(typ, type) else typ[0].__name__
            out.append(f"{rid}: {key} must be {name}")
    for key in sorted(set(r) - set(REQUIRED) - set(OPTIONAL)):
        out.append(f"{rid}: unknown field {key}")
    for key, rx in (("id", ID_RE), ("order", ORDER_RE), ("base_commit", SHA_RE)):
        if isinstance(r.get(key), str) and not rx.fullmatch(r[key]):
            out.append(f"{rid}: {key} {r[key]!r} has the wrong form")
    for key in ("question", "source"):
        if isinstance(r.get(key), str) and not r[key].strip():
            out.append(f"{rid}: {key} is empty")
    ruling = r.get("ruling")
    if isinstance(ruling, dict):
        if not isinstance(ruling.get("decision"), str) or not ruling["decision"].strip():
            out.append(f"{rid}: ruling.decision must be a non-empty string")
        if ruling.get("by") not in BY_VALUES:
            out.append(f"{rid}: ruling.by {ruling.get('by')!r} not in {BY_VALUES}")
        for key in sorted(set(ruling) - {"decision", "by"}):
            out.append(f"{rid}: unknown field ruling.{key}")
    if isinstance(r.get("category"), str) and r["category"] not in CATEGORIES:
        out.append(f"{rid}: category {r['category']!r} not in the enum")
    outcome = r.get("recommendation_outcome")
    if isinstance(outcome, str) and outcome not in OUTCOMES:
        out.append(f"{rid}: recommendation_outcome {outcome!r} not in {OUTCOMES}")
    if outcome == "no_recommendation" and "lead_recommendation" in r:
        out.append(f"{rid}: lead_recommendation given but the outcome is no_recommendation")
    if outcome in OUTCOMES[:3] and "lead_recommendation" not in r:
        out.append(f"{rid}: outcome {outcome} needs a lead_recommendation")
    out += _recommendation_full(r, rid, outcome)
    if isinstance(r.get("options"), list) and (not r["options"] or not all(isinstance(o, str) for o in r["options"])):
        out.append(f"{rid}: options must be a non-empty list of strings")
    if isinstance(r.get("clean_check"), list) and not all(isinstance(c, str) for c in r["clean_check"]):
        out.append(f"{rid}: clean_check must be a list of strings")
    if r.get("clean") is False and not (isinstance(r.get("unclean_reason"), str) and r["unclean_reason"].strip()):
        out.append(f"{rid}: clean is false but unclean_reason is missing")
    if r.get("precedent") is True and r.get("clean") is False:
        out.append(f"{rid}: precedent is set on an unclean case (a precedent case is clean)")
    if r.get("option_letters_unrecorded") is True and r.get("options"):
        out.append(f"{rid}: option_letters_unrecorded is set but options are recorded")
    asked = [r.get("question")] + (r["options"] if isinstance(r.get("options"), list) else [])
    if r.get("clean") is True and any(isinstance(t, str) and ANSWER_MARK.search(t) for t in asked):
        out.append(f"{rid}: a clean case marks an answer in its question or options (recommended/chosen mark)")
    if r.get("clean") is True and "unclean_reason" in r:
        out.append(f"{rid}: unclean_reason given but clean is true")
    if isinstance(r.get("eval_priority"), int) and r["eval_priority"] < 1:
        out.append(f"{rid}: eval_priority must be >= 1")
    out += [f"{rid}: redaction: {name}" for name in leaks(r)]
    return out


def _recommendation_full(r: dict, rid: str, outcome) -> list[str]:
    """WO-0091: the lead's recommendation as written, or a record that it could not be found."""
    out = []
    full = r.get("lead_recommendation_full")
    has_full = isinstance(full, str) and bool(full.strip())
    if outcome == "no_recommendation":
        out += [f"{rid}: {key} given but the outcome is no_recommendation" for key in REC_FIELDS if key in r]
        return out
    if isinstance(full, str):
        if not full.strip():
            out.append(f"{rid}: lead_recommendation_full is empty")
        if len(full) > FULL_MAX:
            out.append(f"{rid}: lead_recommendation_full is {len(full)} characters (at most {FULL_MAX})")
        if any(rx.search(full) for rx in FULL_LEAKS):
            out.append(f"{rid}: lead_recommendation_full holds a home path or an agent uid")
    if r.get("recommendation_recorded") is False:
        if full is not None:
            out.append(f"{rid}: recommendation_recorded is false but lead_recommendation_full is given")
    elif outcome in OUTCOMES[:3]:
        if not has_full:
            out.append(f"{rid}: outcome {outcome} needs lead_recommendation_full (or recommendation_recorded false)")
        source = r.get("recommendation_source")
        if isinstance(full, str) and not (isinstance(source, str) and source.strip()):
            out.append(f"{rid}: lead_recommendation_full needs a recommendation_source")
    return out


def validate(records: list[dict], profile: str = "eval") -> list[str]:
    out = [p for r in records for p in validate_record(r, profile)]
    ids = [r.get("id") for r in records]
    out += [f"duplicate id {i}" for i in sorted({i for i in ids if ids.count(i) > 1}, key=str)]
    prios = [r.get("eval_priority") for r in records if isinstance(r.get("eval_priority"), int)]
    if profile == "eval" and len(prios) == len(records) and sorted(prios) != list(range(1, len(records) + 1)):
        out.append(f"eval_priority must be exactly 1..{len(records)}, each once")
    return out




# ---------------------------------------------------------------- the decision-time record (Must 2)
RULINGS = "rulings.jsonl"
SOURCE = ".mesh/rulings.jsonl (recorded at decision time)"
ID_MAX = 9999  # ID_RE is exactly four digits
_ID_IN_TEXT = re.compile(r'(?<!\\)"id"\s*:\s*"R-(\d{4})"')


class RulingRefused(ValueError):  # noqa: N818
    """The ruling was not appended; `problems` says why, one fixed text per problem."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = list(problems)


def _usage_problems(a: dict) -> list[str]:
    out = []
    rec = a["recommendation"]
    if rec is not None and a["recommended_by"] is None:
        out.append("a recommendation needs the name of who made it (recommended_by)")
    if rec is not None and a["outcome"] is None:
        out.append("a recommendation needs its outcome (unchanged, changed_detail or overturned)")
    if rec is None and a["outcome"] is not None:
        out.append("an outcome is given but no recommendation")
    if rec is None and a["recommended_by"] is not None:
        out.append("a recommender is given but no recommendation")
    if a["category"] == "operating_model" and a["reversible"] is True:
        out.append("an operating_model ruling is never reversible")
    if a["base_commit"] is None:
        out.append("no base commit: give one, or record from inside a git repository")
    return out


def build(number: int, a: dict) -> dict:
    """PURE: the record for id R-<number> from the given fields (None = not given, and then absent)."""
    r: dict = {"id": f"R-{number:04d}"}
    if a["order"] is not None:
        r["order"] = a["order"]
    if a["base_commit"] is not None:
        r["base_commit"] = a["base_commit"]
    r["question"] = a["question"]
    if a["options"] is not None:
        r["options"] = list(a["options"])
    if a["recommendation"] is not None:
        r["lead_recommendation"] = a["recommendation_short"] or a["recommendation"]
        r["lead_recommendation_full"] = a["recommendation"]
        if a["recommended_by"] is not None:
            r["recommendation_source"] = a["recommended_by"]
    r["recommendation_outcome"] = a["outcome"] or ("no_recommendation" if a["recommendation"] is None else "")
    r["ruling"] = {"decision": a["decision"], "by": a["by"]}
    r["category"] = a["category"]
    r["reversible"] = a["reversible"]
    r["source"] = SOURCE + (f"; {a['locator']}" if a["locator"] else "")
    return r


def append(
    mesh_dir: Path,
    *,
    question: str,
    decision: str,
    by: str,
    category: str,
    reversible: bool,
    base_commit: str | None,
    order: str | None = None,
    options: list[str] | None = None,
    recommendation: str | None = None,
    recommended_by: str | None = None,
    recommendation_short: str | None = None,
    outcome: str | None = None,
    locator: str | None = None,
) -> dict:
    """Append one ruling; returns the record written. RulingRefused: nothing written. NotInitialized / Busy: from
    the store (no state.json; the lock is held past its timeout)."""
    given = dict(locals())
    store = Store(mesh_dir)
    path = store.dir / RULINGS
    if not store.initialized():  # before the lock: it would create state.lock in a directory that may not exist
        raise NotInitialized("no .mesh/state.json", hint="run mesh_init")
    with store.locked():
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            text = ""
        number = max((int(n) for n in _ID_IN_TEXT.findall(text)), default=0) + 1
        if number > ID_MAX:
            raise RulingRefused([f"the ids R-0001..R-{ID_MAX} are used up"])
        record = build(number, given)
        problems = _usage_problems(given) + validate_record(record, profile="record")
        if problems:
            raise RulingRefused(problems)
        line = json.dumps(record, sort_keys=True) + "\n"  # ASCII: no U+2028 that a line splitter would cut at
        if text and not text.endswith("\n"):
            line = "\n" + line  # a torn last line stays as it is; the new record starts a line of its own
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, FILE_MODE)
        try:
            os.write(fd, line.encode("utf-8"))  # one write() of one line
            os.fsync(fd)
        finally:
            os.close(fd)
    return record
