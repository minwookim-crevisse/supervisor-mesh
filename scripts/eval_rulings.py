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
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the repo root: the rules live in mesh/rulings.py
from mesh.rulings import (  # noqa: E402  (WO-0101 Must 3: one copy of the rules, shared with .mesh/rulings.jsonl)
    BY_VALUES,
    CATEGORIES,
    DECIDERS,
    LEAKS,
    OPTIONAL,
    OUTCOMES,
    REQUIRED,
    leaks,
    load,
    validate,
    validate_record,
)

__all__ = ["BY_VALUES", "CATEGORIES", "DECIDERS", "LEAKS", "OPTIONAL", "OUTCOMES", "REQUIRED", "check_commits",
           "leaks", "load", "main", "metrics", "render", "validate", "validate_record"]

DEFAULT_FILE = Path(__file__).resolve().parents[1] / "tests/evals/rulings.jsonl"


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
