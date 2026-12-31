#!/usr/bin/env python3
"""Rulings eval set: validate tests/evals/rulings.jsonl and print the record-only metrics (DEC-0020, WO-0080).

It reads the file only. It calls no model and changes nothing.

Checks: required fields and types, the category and outcome enums, `ruling.by` in {pm, operator, unknown}, unique ids,
eval_priority exactly 1..N, unclean_reason present when clean is false, no lead_recommendation behind a
no_recommendation outcome, and no absolute home path, uuid, agent-/pane-/proj- uid or %NN pane id in any string.
WO-0091: a case with a recommendation carries the lead's text in full (lead_recommendation_full, at most
1200 characters, with recommendation_source) or says it could not be found (recommendation_recorded false);
a no_recommendation case carries none of those fields, nor contested (WO-0087 reviewed recommendation cases only).
With --check-commits each base_commit must resolve to a commit (`git cat-file -e <sha>^{commit}`).

usage: eval_rulings.py [FILE] [--check-commits] [--repo DIR] [--json]
exit: 0 valid · 1 problems found · 2 file missing
"""
import argparse
import json
import re
import subprocess
import sys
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
DEFAULT_FILE = Path(__file__).resolve().parents[1] / "tests/evals/rulings.jsonl"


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


def validate_record(r: dict) -> list[str]:
    rid = r.get("id") if isinstance(r.get("id"), str) else "?"
    out = []
    for key, typ in REQUIRED.items():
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


def validate(records: list[dict]) -> list[str]:
    out = [p for r in records for p in validate_record(r)]
    ids = [r.get("id") for r in records]
    out += [f"duplicate id {i}" for i in sorted({i for i in ids if ids.count(i) > 1}, key=str)]
    prios = [r.get("eval_priority") for r in records if isinstance(r.get("eval_priority"), int)]
    if len(prios) == len(records) and sorted(prios) != list(range(1, len(records) + 1)):
        out.append(f"eval_priority must be exactly 1..{len(records)}, each once")
    return out


def check_commits(records: list[dict], repo: Path) -> list[str]:
    out = []
    for sha in sorted({r["base_commit"] for r in records if isinstance(r.get("base_commit"), str)}):
        rc = subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{sha}^{{commit}}"],
                            capture_output=True).returncode
        if rc != 0:
            ids = [r.get("id") for r in records if r.get("base_commit") == sha]
            out.append(f"base_commit {sha} does not resolve to a commit ({', '.join(map(str, ids))})")
    return out


def _share(n: int, total: int) -> float | None:
    return round(n / total, 3) if total else None


def _counts(records: list[dict]) -> dict:
    def count(values, keys):
        return {k: sum(1 for v in values if v == k) for k in keys}

    by_cat = count([r.get("category") for r in records], CATEGORIES)
    outcomes = count([r.get("recommendation_outcome") for r in records], OUTCOMES)
    with_rec = sum(outcomes[k] for k in OUTCOMES[:3])
    deciders = count([(r.get("ruling") or {}).get("by") for r in records], BY_VALUES)
    known = deciders["pm"] + deciders["operator"]
    return {
        "cases": len(records),
        "per_category": by_cat,
        "recommendation_outcome": {
            "counts": outcomes,
            "with_recommendation": with_rec,
            "shares": {k: _share(outcomes[k], with_rec) for k in OUTCOMES[:3]},
        },
        "decided_by": {"counts": deciders, "shares": {k: _share(deciders[k], known) for k in DECIDERS}},
    }


def metrics(records: list[dict]) -> dict:
    """Record-only metrics: counts and shares straight from the file, no model involved.

    Shares of pm/operator leave `unknown` out. `clean_subsets` repeats the counts for the clean cases with and
    without the precedent cases, so a rate can be read either way.
    """
    orders: dict[str, int] = {}
    for r in records:
        orders[str(r.get("order"))] = orders.get(str(r.get("order")), 0) + 1
    clean = [r for r in records if r.get("clean") is True]
    strict = [r for r in clean if r.get("precedent") is not True]
    out = _counts(records)
    out["per_order"] = dict(sorted(orders.items()))
    out["clean"] = {"clean": len(clean), "unclean": len(records) - len(clean),
                    "precedent": len(clean) - len(strict), "clean_without_precedent": len(strict)}
    out["clean_subsets"] = {"clean": _counts(clean), "clean_without_precedent": _counts(strict)}
    out["open_questions"] = sum(1 for r in records if r.get("open_question"))
    full = [r for r in records if isinstance(r.get("lead_recommendation_full"), str)
            and r["lead_recommendation_full"].strip()]
    out["recommendation_text"] = {
        "recorded_in_full": len(full),
        "not_recorded": sum(1 for r in records if r.get("recommendation_recorded") is False),
        "contested_true": sum(1 for r in records if r.get("contested") is True),
        "contested_false": sum(1 for r in records if r.get("contested") is False),
    }
    return out


def _render_counts(m: dict, indent: str = "") -> list[str]:
    lines = [f"{indent}per category:"]
    lines += [f"{indent}  {k:<18} {v}" for k, v in m["per_category"].items()]
    ro = m["recommendation_outcome"]
    lines.append(f"{indent}recommendation outcome (shares over the {ro['with_recommendation']} cases with a "
                 f"recommendation):")
    for k, v in ro["counts"].items():
        share = ro["shares"].get(k)
        lines.append(f"{indent}  {k:<18} {v}" + (f"  share {share:.3f}" if share is not None else ""))
    db = m["decided_by"]
    lines.append(f"{indent}decided by (shares over pm + operator; unknown left out):")
    for k, v in db["counts"].items():
        share = db["shares"].get(k)
        lines.append(f"{indent}  {k:<18} {v}" + (f"  share {share:.3f}" if share is not None else ""))
    return lines


def render(m: dict) -> str:
    lines = [f"cases: {m['cases']}"] + _render_counts(m)
    lines.append("per order:")
    lines += [f"  {k:<18} {v}" for k, v in m["per_order"].items()]
    c = m["clean"]
    lines.append(f"clean: {c['clean']} (of which precedent: {c['precedent']}; without precedent: "
                 f"{c['clean_without_precedent']})  unclean: {c['unclean']}")
    for name, sub in m["clean_subsets"].items():
        lines.append(f"subset {name}: {sub['cases']} cases")
        lines += _render_counts(sub, "  ")
    lines.append(f"open questions: {m['open_questions']}")
    rt = m["recommendation_text"]
    lines.append(f"recommendation text: recorded in full {rt['recorded_in_full']}, not recorded "
                 f"{rt['not_recorded']}  contested: true {rt['contested_true']}, false {rt['contested_false']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("file", nargs="?", default=str(DEFAULT_FILE))
    ap.add_argument("--check-commits", action="store_true", help="resolve every base_commit with git cat-file -e")
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]), help="git repo for --check-commits")
    ap.add_argument("--json", action="store_true", help="machine output")
    a = ap.parse_args(argv)
    path = Path(a.file)
    if not path.is_file():
        print(f"eval_rulings: no such file: {a.file}", file=sys.stderr)
        return 2
    records, problems = load(path)
    problems += validate(records)
    if a.check_commits:
        problems += check_commits(records, Path(a.repo))
    m = metrics(records)
    if a.json:
        print(json.dumps({"valid": not problems, "problems": problems, "metrics": m}, indent=2))
    else:
        print(render(m))
        if problems:
            print(f"PROBLEMS ({len(problems)}):")
            print("\n".join(f"  - {p}" for p in problems))
        else:
            print(f"valid: {len(records)} records" + (", every base_commit resolves" if a.check_commits else ""))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
