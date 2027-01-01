"""A project's graph from its own records (WO-0098 F1, DEC-0025; docs/designs/knowledge-graph.md, project-side classes).

    export(mesh_dir, out_dir)   reads <mesh_dir>/state.json, refusals.jsonl and runs/ (read-only) and writes
                                <out_dir>/knowledge/nodes.jsonl and edges.jsonl; returns a summary with the misfits
    validate(knowledge_dir)     the schema per class, no dangling edge, no duplicate id, sorted lines -> error list

Classes and where each comes from (one node per source record, never invented):
  WorkItem  one item of state.json                      WorkItem:<item id>
  Run       one evidence record on an attempt            Run:<item id>/<attempt id>   (verification or merged kind)
  Refusal   one line of refusals.jsonl                   Refusal:<line number>        (the log is append-only)
  Rule      one per refusal code seen                    Rule:<code>
  Ruling    one line of rulings.jsonl (WO-0101)          Ruling:<R-NNNN>              (recorded when decided)
Relations: VERIFIES Run -> WorkItem, DEPENDS_ON WorkItem -> WorkItem, FIRED Refusal -> Rule, ON Refusal -> WorkItem and
Ruling -> WorkItem.

Rulings (WO-0101 Must 4, PM ruling C): a ruling whose order is a work item of the state file gets an ON edge; one whose
order is a decision-log entry or a spec row (DEC-NNNN, D<n>) keeps it as an attribute, with no edge and no misfit; one
whose order is anything else is a `ruling_item_unknown` misfit; one with no order has no `order` attribute, no edge and
no misfit. Without a rulings.jsonl the output is exactly the F1 output (`ruling_records_absent` listed); with one, that
misfit is gone and the two ruling misfits are listed instead.

What does not fit is exported as it is and listed under `misfits` (kind -> count and note), never bent: a dependency on
an id that is no item gets no edge, a refusal about an unknown item gets no ON edge, run log directories are counted but
not linked (the evidence record holds no run id), an override is not a run. Output is one JSON object per line, sorted
keys, nodes sorted by id and edges by (from, rel, to): the same input gives byte-identical files.

Imports only the store and the model: nothing of the pane layer (projmux, pane, tmux, liveness, identity, pin,
confirm), no process, no clock.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import layers
from .model import Doc, EvidenceKind, Phase, RunStatus
from .store import Store

NODES = "nodes.jsonl"
EDGES = "edges.jsonl"

_STR = (str,)
_OPT = (str, type(None))
_INT = (int,)
# class -> attribute -> allowed JSON types (besides id, class, key, which every node has as strings)
SCHEMA: dict[str, dict[str, tuple]] = {
    "WorkItem": {"type": _STR, "role": _STR, "phase": _STR, "created": _OPT, "closed": _OPT},
    "Run": {"item": _STR, "attempt": _INT, "commit": _OPT, "kind": _STR, "result": _STR, "at": _OPT},
    "Refusal": {"code": _STR, "subject": _OPT, "item": _OPT, "rule": _OPT, "at": _OPT},
    "Rule": {"code": _STR},
    "Ruling": {
        "order": _STR,
        "category": _STR,
        "question": _STR,
        "options": (list, type(None)),
        "recommendation": _OPT,
        "recommended_by": _OPT,
        "ruling": _STR,
        "decided_by": _STR,
    },
}
OPTIONAL_ATTRS = {"Ruling": ("order",)}  # PM ruling D: omitted when the ruling names no order
# relation -> the (from class, to class) pairs it may join
RELATIONS = {
    "VERIFIES": (("Run", "WorkItem"),),
    "DEPENDS_ON": (("WorkItem", "WorkItem"),),
    "FIRED": (("Refusal", "Rule"),),
    "ON": (("Refusal", "WorkItem"), ("Ruling", "WorkItem")),
}
RULINGS = "rulings.jsonl"
RUN_RESULTS = ("pass", "fail")

NOTES = {
    "depends_on_non_item": "a dependency names an id that is no work item (a legacy row or unknown): no edge",
    "legacy_rows_not_exported": "imported tracker rows are not work items and have no class",
    "override_evidence": "an operator override is evidence without a run: no Run node",
    "refusal_item_unknown": "a refusal names an item that is not in the state file: no ON edge",
    "refusal_line_unreadable": "a refusal log line that is not a JSON object with a code: no node",
    "run_logs_unlinked": "run log directories under runs/: the evidence record holds no run id, so none links to a Run",
    "failed_verifications_as_refusals": "a failed verification leaves no evidence record, only a verification_failed "
    "refusal and a log directory: it is a Refusal node, not a Run",
    "rule_attributes_absent": "a Rule from a refusal code carries the code only: mechanism, location, harness class "
    "and the ledger columns are not in the records",
    "ruling_records_absent": "the records hold no rulings (unit F2): no Ruling nodes",
}
RULING_NOTES = {
    "ruling_item_unknown": "a ruling names an order that is no work item and no DEC-NNNN or D<n> entry: no ON edge",
    "ruling_line_unreadable": "a rulings line that is not a JSON object with an R-NNNN id, a question, a category and "
    "a ruling, or that repeats an id: no node",
}
_RULING_ID = re.compile(r"R-[0-9]{4}")
_DECISION_REF = re.compile(r"DEC-[0-9]{4}|D[0-9]{1,4}")  # rulings.ORDER_RE without the work-item form


def node_id(cls: str, key: str) -> str:
    return f"{cls}:{key}"


def line(obj: dict) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"


def _node(cls: str, key: str, **attrs) -> dict:
    return {"id": node_id(cls, key), "class": cls, "key": key, **attrs}


def _work_item(item) -> dict:
    history = item.history
    created = history[0].at if history else None
    closed = None
    if item.phase is Phase.CLOSED:
        closed = next((h.at for h in reversed(history) if h.to_phase is Phase.CLOSED), None)
    c = item.contract
    return _node("WorkItem", item.id, type=c.type, role=c.role, phase=item.phase.value, created=created, closed=closed)


def _refusal_rows(text: str) -> list[tuple[int, dict | None]]:
    """(physical line number, record or None when unreadable); blank lines are skipped, not numbered away."""
    out = []
    for number, raw in enumerate(text.split("\n"), start=1):  # not splitlines(): as the store reads it
        if not raw.strip():
            continue
        try:
            rec = layers.parse_json(raw)
        except ValueError:
            rec = None
        if not isinstance(rec, dict) or not isinstance(rec.get("code"), str) or not rec["code"]:
            rec = None
        out.append((number, rec))
    return out


def _text(value) -> str | None:
    return value if isinstance(value, str) else None


def _ruling(rec) -> dict | None:
    """The Ruling node of one rulings line, or None when the line does not carry what a node needs."""
    if not isinstance(rec, dict) or not isinstance(rec.get("id"), str) or not _RULING_ID.fullmatch(rec["id"]):
        return None
    ruling = rec.get("ruling")
    if not (isinstance(ruling, dict) and isinstance(ruling.get("decision"), str) and isinstance(ruling.get("by"), str)):
        return None
    if not (isinstance(rec.get("question"), str) and isinstance(rec.get("category"), str)):
        return None
    options = rec.get("options")
    attrs = {
        "category": rec["category"],
        "question": rec["question"],
        "options": options if isinstance(options, list) and all(isinstance(o, str) for o in options) else None,
        "recommendation": _text(rec.get("lead_recommendation_full")),
        "recommended_by": _text(rec.get("recommendation_source")),
        "ruling": ruling["decision"],
        "decided_by": ruling["by"],
    }
    if isinstance(rec.get("order"), str):
        attrs["order"] = rec["order"]
    elif rec.get("order") is not None:
        return None
    return _node("Ruling", rec["id"], **attrs)


def _add_rulings(doc: Doc, ruling_log: str, nodes: list[dict], edges: set, misfits: dict) -> None:
    seen: set[str] = set()
    for raw in ruling_log.split("\n"):
        if not raw.strip():
            continue
        try:
            node = _ruling(layers.parse_json(raw))
        except ValueError:
            node = None
        if node is None or node["key"] in seen:
            misfits["ruling_line_unreadable"] += 1
            continue
        seen.add(node["key"])
        nodes.append(node)
        order = node.get("order")
        if order is None or (order not in doc.items and _DECISION_REF.fullmatch(order)):
            continue
        if order in doc.items:
            edges.add((node["id"], "ON", node_id("WorkItem", order)))
        else:
            misfits["ruling_item_unknown"] += 1


def build(
    doc: Doc, refusal_log: str, run_log_dirs: int, ruling_log: str | None = None
) -> tuple[list[dict], list[tuple[str, str, str]], dict]:
    """PURE: the records -> (nodes, edges, misfit counts). `ruling_log` None: there is no rulings.jsonl."""
    nodes: list[dict] = []
    edges: set[tuple[str, str, str]] = set()
    misfits = dict.fromkeys(NOTES, 0)
    misfits["run_logs_unlinked"] = run_log_dirs
    misfits["legacy_rows_not_exported"] = len(doc.legacy)
    misfits["ruling_records_absent"] = 0

    for item in doc.items.values():
        nodes.append(_work_item(item))
        for dep in item.contract.depends:
            if dep in doc.items:
                edges.add((node_id("WorkItem", item.id), "DEPENDS_ON", node_id("WorkItem", dep)))
            else:
                misfits["depends_on_non_item"] += 1
        for attempt in item.attempts:
            ev = attempt.evidence
            if ev is None:
                continue
            if ev.kind is EvidenceKind.OVERRIDE:
                misfits["override_evidence"] += 1
                continue
            passed = bool(ev.runs) and all(r.status is RunStatus.PASS for r in ev.runs)
            key = f"{item.id}/{attempt.id}"
            nodes.append(
                _node(
                    "Run",
                    key,
                    item=item.id,
                    attempt=attempt.id,
                    commit=ev.commit,
                    kind=ev.kind.value,
                    result="pass" if passed else "fail",
                    at=ev.runs[-1].ended_at if ev.runs else None,
                )
            )
            edges.add((node_id("Run", key), "VERIFIES", node_id("WorkItem", item.id)))

    codes: set[str] = set()
    for number, rec in _refusal_rows(refusal_log):
        if rec is None:
            misfits["refusal_line_unreadable"] += 1
            continue
        key = str(number)
        code = rec["code"]
        item_id = _text(rec.get("item_id"))
        nodes.append(
            _node(
                "Refusal",
                key,
                code=code,
                subject=_text(rec.get("subject")),
                item=item_id,
                rule=_text(rec.get("rule")),
                at=_text(rec.get("at")),
            )
        )
        codes.add(code)
        if code == "verification_failed":
            misfits["failed_verifications_as_refusals"] += 1
        edges.add((node_id("Refusal", key), "FIRED", node_id("Rule", code)))
        if item_id is not None:
            if item_id in doc.items:
                edges.add((node_id("Refusal", key), "ON", node_id("WorkItem", item_id)))
            else:
                misfits["refusal_item_unknown"] += 1
    for code in codes:
        nodes.append(_node("Rule", code, code=code))
    misfits["rule_attributes_absent"] = len(codes)
    if ruling_log is not None:
        del misfits["ruling_records_absent"]
        misfits.update(dict.fromkeys(RULING_NOTES, 0))
        _add_rulings(doc, ruling_log, nodes, edges, misfits)

    nodes.sort(key=lambda n: n["id"])
    return nodes, sorted(edges), misfits


def _inside(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def export(mesh_dir: Path, out_dir: Path) -> dict:
    """Reads the records under `mesh_dir` and writes `out_dir`/knowledge/{nodes,edges}.jsonl. ValueError when the
    input is missing or the output would land inside the input (it only reads its input)."""
    mesh_dir, out_dir = Path(mesh_dir).resolve(), Path(out_dir).resolve()
    if not (mesh_dir / "state.json").is_file():
        raise ValueError("no state.json in the mesh directory")
    if _inside(out_dir, mesh_dir):
        raise ValueError("the output directory is inside the input: the exporter only reads its input")
    store = Store(mesh_dir)
    doc = store.read().doc
    try:
        refusal_log = store.refusals_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        refusal_log = ""
    runs = mesh_dir / "runs"
    run_dirs = sum(1 for p in runs.iterdir() if p.is_dir()) if runs.is_dir() else 0
    try:
        ruling_log = (mesh_dir / RULINGS).read_text(encoding="utf-8")
    except FileNotFoundError:
        ruling_log = None
    nodes, edges, misfits = build(doc, refusal_log, run_dirs, ruling_log)

    kdir = out_dir / "knowledge"
    kdir.mkdir(parents=True, exist_ok=True)
    (kdir / NODES).write_text("".join(line(n) for n in nodes), encoding="utf-8")
    (kdir / EDGES).write_text("".join(line({"from": f, "rel": r, "to": t}) for f, r, t in edges), encoding="utf-8")

    per_class: dict[str, int] = {}
    for n in nodes:
        per_class[n["class"]] = per_class.get(n["class"], 0) + 1
    per_rel: dict[str, int] = {}
    for _, rel, _ in edges:
        per_rel[rel] = per_rel.get(rel, 0) + 1
    notes = {**NOTES, **RULING_NOTES}
    listed = {k: {"count": v, "note": notes[k]} for k, v in sorted(misfits.items())}
    return {"nodes": dict(sorted(per_class.items())), "edges": dict(sorted(per_rel.items())), "misfits": listed}


# ---------------------------------------------------------------- validator
def _read_lines(path: Path, errors: list[str]) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        errors.append(f"{path.name}: missing")
        return []
    rows = []
    for number, raw in enumerate(text.split("\n"), start=1):
        if not raw:
            continue
        try:
            rec = json.loads(raw)
        except ValueError:
            errors.append(f"{path.name}:{number}: not JSON")
            continue
        if not isinstance(rec, dict):
            errors.append(f"{path.name}:{number}: not an object")
            continue
        rows.append(rec)
    return rows


def _node_errors(n: dict) -> list[str]:
    where = f"node {n.get('id')!r}"
    cls = n.get("class")
    if cls not in SCHEMA:
        return [f"{where}: unknown class {cls!r}"]
    errors = []
    attrs = SCHEMA[cls]
    expected = {"id", "class", "key", *attrs}
    for extra in sorted(set(n) - expected):
        errors.append(f"{where}: attribute {extra!r} is not in the {cls} schema")
    for missing in sorted(expected - set(n) - set(OPTIONAL_ATTRS.get(cls, ()))):
        errors.append(f"{where}: attribute {missing!r} missing")
    for name in ("id", "key"):
        if name in n and not (isinstance(n[name], str) and n[name]):
            errors.append(f"{where}: {name} must be a non-empty string")
    for name, types_ in attrs.items():
        value = n.get(name)
        if name in n and (isinstance(value, bool) or not isinstance(value, types_)):
            errors.append(f"{where}: attribute {name!r} has the wrong type")
    if isinstance(n.get("key"), str) and n.get("id") != node_id(cls, n["key"]):
        errors.append(f"{where}: id is not {cls}:<key>")
    if isinstance(n.get("options"), list) and not all(isinstance(o, str) for o in n["options"]):
        errors.append(f"{where}: options must be a list of strings")
    if cls == "Run" and n.get("result") not in RUN_RESULTS:
        errors.append(f"{where}: result must be one of {RUN_RESULTS}")
    return errors


def validate(knowledge_dir: Path) -> list[str]:
    """Every problem found, as text; an empty list means the graph is valid."""
    kdir = Path(knowledge_dir)
    errors: list[str] = []
    nodes = _read_lines(kdir / NODES, errors)
    edges = _read_lines(kdir / EDGES, errors)
    classes: dict[str, str] = {}
    for n in nodes:
        errors.extend(_node_errors(n))
        nid = n.get("id")
        if not isinstance(nid, str):
            continue
        if nid in classes:
            errors.append(f"node {nid!r}: duplicate id")
        classes[nid] = n.get("class")
    ids = [n.get("id") for n in nodes if isinstance(n.get("id"), str)]
    if ids != sorted(ids):
        errors.append(f"{NODES}: not sorted by id")
    seen = set()
    keys = []
    for e in edges:
        where = f"edge {e.get('from')!r} {e.get('rel')!r} {e.get('to')!r}"
        if set(e) != {"from", "rel", "to"} or not all(isinstance(e[k], str) for k in ("from", "rel", "to")):
            errors.append(f"{where}: an edge is exactly from, rel and to as strings")
            continue
        key = (e["from"], e["rel"], e["to"])
        keys.append(key)
        if key in seen:
            errors.append(f"{where}: duplicate edge")
        seen.add(key)
        if e["rel"] not in RELATIONS:
            errors.append(f"{where}: unknown relation")
            continue
        for end in ("from", "to"):
            if e[end] not in classes:
                errors.append(f"{where}: dangling {end}")
        want = RELATIONS[e["rel"]]
        got = (classes.get(e["from"]), classes.get(e["to"]))
        if all(got) and got not in want:
            runs = " or ".join(f"{a} -> {b}" for a, b in want)
            errors.append(f"{where}: {e['rel']} runs {runs}, not {got[0]} -> {got[1]}")
    if keys != sorted(keys):
        errors.append(f"{EDGES}: not sorted by (from, rel, to)")
    return errors
