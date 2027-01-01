"""Recorded rulings (WO-0101 F2, DEC-0025): the eval-case rules and the project's record of rulings made.

The rules of one ruling line (tests/evals/README.md, the fields): `load`, `validate_record`, `validate`, `leaks` and
their constants. scripts/eval_rulings.py applies exactly these (moved here from it, WO-0101 Must 3), so a project's
`.mesh/rulings.jsonl` and this repo's eval set are checked by one copy of the rules. Two profiles (Must 1, amended):
`eval` (the default: an eval case, exactly the rules the script applied before the move) and `record` (a decision-time
record: the curation fields `CURATION_FIELDS` are absent and `order` is optional; every other rule is the same).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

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


