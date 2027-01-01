"""A project's graph from its own records (WO-0098 F1, DEC-0025; docs/designs/knowledge-graph.md, project-side classes).

    export(mesh_dir, out_dir)   reads <mesh_dir>/state.json, refusals.jsonl and runs/ (read-only) and writes
                                <out_dir>/knowledge/nodes.jsonl and edges.jsonl; returns a summary with the misfits
    validate(knowledge_dir)     the schema per class, no dangling edge, no duplicate id, sorted lines -> error list

Classes and where each comes from (one node per source record, never invented):
  WorkItem  one item of state.json                      WorkItem:<item id>
  Run       one evidence record on an attempt            Run:<item id>/<attempt id>   (verification or merged kind)
  Refusal   one line of refusals.jsonl                   Refusal:<line number>        (the log is append-only)
  Rule      one per refusal code seen                    Rule:<code>
Relations: VERIFIES Run -> WorkItem, DEPENDS_ON WorkItem -> WorkItem, FIRED Refusal -> Rule, ON Refusal -> WorkItem.

What does not fit is exported as it is and listed under `misfits` (kind -> count and note), never bent: a dependency on
an id that is no item gets no edge, a refusal about an unknown item gets no ON edge, run log directories are counted but
not linked (the evidence record holds no run id), an override is not a run. Output is one JSON object per line, sorted
keys, nodes sorted by id and edges by (from, rel, to): the same input gives byte-identical files.

Imports only the store and the model: nothing of the pane layer (projmux, pane, tmux, liveness, identity, pin,
confirm), no process, no clock.
"""

from __future__ import annotations

import json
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
}
RELATIONS = {
    "VERIFIES": ("Run", "WorkItem"),
    "DEPENDS_ON": ("WorkItem", "WorkItem"),
    "FIRED": ("Refusal", "Rule"),
    "ON": ("Refusal", "WorkItem"),
}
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


def build(doc: Doc, refusal_log: str, run_log_dirs: int) -> tuple[list[dict], list[tuple[str, str, str]], dict]:
    """PURE: the records -> (nodes, edges, misfit counts)."""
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
    nodes, edges, misfits = build(doc, refusal_log, run_dirs)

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
    listed = {k: {"count": v, "note": NOTES[k]} for k, v in sorted(misfits.items())}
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
    for missing in sorted(expected - set(n)):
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
        if all(got) and got != want:
            errors.append(f"{where}: {e['rel']} runs {want[0]} -> {want[1]}, not {got[0]} -> {got[1]}")
    if keys != sorted(keys):
        errors.append(f"{EDGES}: not sorted by (from, rel, to)")
    return errors
