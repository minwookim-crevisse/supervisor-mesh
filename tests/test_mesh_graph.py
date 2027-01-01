"""WO-0098 F1: a project's graph exported from its own records (DEC-0025). `mesh/graph.py` reads a `.mesh` directory
(state.json, refusals.jsonl, runs/) and writes knowledge/nodes.jsonl and knowledge/edges.jsonl; a validator checks the
schema per class, dangling edges and duplicate ids. Fixtures are invented here."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from _helpers import ROOT

sys.path.insert(0, str(ROOT))
from mesh import graph  # noqa: E402
from mesh.model import (  # noqa: E402
    SCHEMA_VERSION,
    Actor,
    Attempt,
    CommandRun,
    Contract,
    Doc,
    EventUse,
    Evidence,
    EvidenceKind,
    HistoryEntry,
    Item,
    Phase,
    RunStatus,
    Scope,
    Verb,
)
from mesh.store import dump_doc  # noqa: E402

CLI = ROOT / "mesh" / "cli.py"
SHA = "a" * 40


def _entry(at, verb, to, frm=None):
    return HistoryEntry(at, verb, verb.value, Actor.PM, None, frm, to)


def _item(item_id, phase, history, depends=(), attempts=(), role="backend"):
    contract = Contract(1, "goal", ("done",), role, "feature", {}, Scope(), tuple(depends), None)
    return Item(item_id, phase, 1, contract, attempts=tuple(attempts), history=tuple(history))


def _evidence(status=RunStatus.PASS, kind=EvidenceKind.VERIFICATION):
    run = CommandRun(("make", "test"), "tests", status, 0, "2026-01-02T10:00:00Z", "2026-01-02T10:01:00Z")
    return Evidence(kind, SHA, 1, "cfg", (run,), 5)


def fixture_doc() -> Doc:
    one = _item(
        "WO-0001",
        Phase.CLOSED,
        [
            _entry("2026-01-01T09:00:00Z", Verb.NEW, Phase.DRAFT),
            _entry("2026-01-02T10:02:00Z", Verb.VERIFY, Phase.VERIFIED, Phase.VERIFYING),
            _entry("2026-01-03T08:00:00Z", Verb.CLOSE, Phase.CLOSED, Phase.VERIFIED),
        ],
        attempts=[
            Attempt(1, "lead-a", SHA, SHA, 1, "cfg", _evidence(RunStatus.FAIL)),
            Attempt(2, "lead-a", SHA, SHA, 1, "cfg", _evidence()),
        ],
    )
    two = _item(
        "WO-0002",
        Phase.RUNNING,
        [_entry("2026-01-04T09:00:00Z", Verb.NEW, Phase.DRAFT)],
        depends=["WO-0001", "WO-0077"],  # WO-0077 is neither an item nor a legacy row
        attempts=[Attempt(1, "lead-b", SHA, None, 1, "cfg")],
        role="frontend",
    )
    three = _item("WO-0003", Phase.CANCELLED, [_entry("2026-01-05T09:00:00Z", Verb.NEW, Phase.DRAFT)])
    return Doc(SCHEMA_VERSION, 9, 4, {"WO-0001": one, "WO-0002": two, "WO-0003": three})


REFUSALS = [
    {
        "subject": "start",
        "code": "dependency_unsatisfied",
        "detail": "d",
        "at": "2026-01-04T10:00:00Z",
        "item_id": "WO-0002",
    },
    {"subject": "work_new", "code": "unknown_caller", "detail": "d", "at": "2026-01-04T11:00:00Z"},
    {
        "subject": "start",
        "code": "dependency_unsatisfied",
        "detail": "d",
        "at": "2026-01-04T12:00:00Z",
        "item_id": "WO-0002",
        "rule": "dep_pending",
    },
    {
        "subject": "verify",
        "code": "verification_failed",
        "detail": "d",
        "at": "2026-01-02T09:00:00Z",
        "item_id": "WO-0001",
    },
    {"subject": "show", "code": "unknown_item", "detail": "d", "at": "2026-01-06T09:00:00Z", "item_id": "WO-0099"},
]


def write_mesh(mesh: Path, doc: Doc | None = None, refusal_lines: list[str] | None = None, run_dirs: int = 3):
    mesh.mkdir(parents=True)
    (mesh / "state.json").write_text(dump_doc(doc or fixture_doc()), encoding="utf-8")
    lines = refusal_lines if refusal_lines is not None else [json.dumps(r) for r in REFUSALS] + ['{"torn']
    (mesh / "refusals.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for n in range(run_dirs):
        (mesh / "runs" / f"run-{n:012x}").mkdir(parents=True)
        (mesh / "runs" / f"run-{n:012x}" / "1-tests.log").write_text("ok\n", encoding="utf-8")


def tree_sha(root: Path) -> dict:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()
    }


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class GraphCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.mesh = self.tmp / "proj" / ".mesh"
        write_mesh(self.mesh)

    def tearDown(self):
        self._tmp.cleanup()

    def export(self, name="out"):
        out = self.tmp / name
        summary = graph.export(self.mesh, out)
        return out / "knowledge", summary


class ExportTests(GraphCase):
    def test_one_node_per_record_and_one_rule_per_refusal_code(self):
        kdir, summary = self.export()
        nodes = read_jsonl(kdir / "nodes.jsonl")
        by_class = {}
        for n in nodes:
            by_class.setdefault(n["class"], []).append(n["id"])
        self.assertEqual(sorted(by_class["WorkItem"]), ["WorkItem:WO-0001", "WorkItem:WO-0002", "WorkItem:WO-0003"])
        self.assertEqual(sorted(by_class["Run"]), ["Run:WO-0001/1", "Run:WO-0001/2"])  # evidence records, not logs
        self.assertEqual(sorted(by_class["Refusal"]), [f"Refusal:{n}" for n in range(1, 6)])  # line 6 is torn
        self.assertEqual(
            sorted(by_class["Rule"]),
            ["Rule:dependency_unsatisfied", "Rule:unknown_caller", "Rule:unknown_item", "Rule:verification_failed"],
        )
        self.assertEqual(summary["nodes"], {"Refusal": 5, "Rule": 4, "Run": 2, "WorkItem": 3})

    def test_attributes_come_from_the_records(self):
        kdir, _ = self.export()
        nodes = {n["id"]: n for n in read_jsonl(kdir / "nodes.jsonl")}
        self.assertEqual(
            nodes["WorkItem:WO-0001"],
            {
                "id": "WorkItem:WO-0001",
                "class": "WorkItem",
                "key": "WO-0001",
                "type": "feature",
                "role": "backend",
                "phase": "closed",
                "created": "2026-01-01T09:00:00Z",
                "closed": "2026-01-03T08:00:00Z",
            },
        )
        self.assertIsNone(nodes["WorkItem:WO-0002"]["closed"])
        self.assertEqual(
            nodes["Run:WO-0001/2"],
            {
                "id": "Run:WO-0001/2",
                "class": "Run",
                "key": "WO-0001/2",
                "item": "WO-0001",
                "attempt": 2,
                "commit": SHA,
                "kind": "verification",
                "result": "pass",
                "at": "2026-01-02T10:01:00Z",
            },
        )
        self.assertEqual(nodes["Run:WO-0001/1"]["result"], "fail")
        self.assertEqual(
            nodes["Refusal:3"],
            {
                "id": "Refusal:3",
                "class": "Refusal",
                "key": "3",
                "code": "dependency_unsatisfied",
                "subject": "start",
                "item": "WO-0002",
                "rule": "dep_pending",
                "at": "2026-01-04T12:00:00Z",
            },
        )
        self.assertIsNone(nodes["Refusal:2"]["item"])
        self.assertEqual(
            nodes["Rule:unknown_caller"],
            {"id": "Rule:unknown_caller", "class": "Rule", "key": "unknown_caller", "code": "unknown_caller"},
        )

    def test_edges(self):
        kdir, summary = self.export()
        edges = [(e["from"], e["rel"], e["to"]) for e in read_jsonl(kdir / "edges.jsonl")]
        self.assertIn(("Run:WO-0001/2", "VERIFIES", "WorkItem:WO-0001"), edges)
        self.assertIn(("WorkItem:WO-0002", "DEPENDS_ON", "WorkItem:WO-0001"), edges)
        self.assertIn(("Refusal:1", "FIRED", "Rule:dependency_unsatisfied"), edges)
        self.assertIn(("Refusal:1", "ON", "WorkItem:WO-0002"), edges)
        self.assertNotIn("WorkItem:WO-0077", {e[2] for e in edges})  # not bent into a node
        self.assertFalse(any(e[0] == "Refusal:5" and e[1] == "ON" for e in edges))  # WO-0099 is not an item
        self.assertEqual(summary["edges"], {"DEPENDS_ON": 1, "FIRED": 5, "ON": 3, "VERIFIES": 2})

    def test_misfits_are_listed_not_bent(self):
        _, summary = self.export()
        counts = {kind: m["count"] for kind, m in summary["misfits"].items()}
        self.assertEqual(counts["depends_on_non_item"], 1)
        self.assertEqual(counts["refusal_item_unknown"], 1)
        self.assertEqual(counts["refusal_line_unreadable"], 1)
        self.assertEqual(counts["run_logs_unlinked"], 3)
        self.assertEqual(counts["rule_attributes_absent"], 4)
        self.assertIn("ruling_records_absent", counts)
        for m in summary["misfits"].values():
            self.assertTrue(m["note"])

    def test_override_evidence_is_not_a_run(self):
        doc = fixture_doc()
        one = doc.items["WO-0003"]
        over = Attempt(1, None, None, None, 1, "cfg", Evidence(EvidenceKind.OVERRIDE, None, 1, "cfg", (), 3))
        use = EventUse("ev-1", "override", "WO-0003", 2)  # D112: an override needs its operator event use
        doc = replace(doc, items={**doc.items, "WO-0003": replace(one, attempts=(over,))}, event_uses={"ev-1": use})
        mesh = self.tmp / "p2" / ".mesh"
        write_mesh(mesh, doc=doc)
        summary = graph.export(mesh, self.tmp / "o2")
        self.assertEqual(summary["nodes"]["Run"], 2)
        self.assertEqual(summary["misfits"]["override_evidence"]["count"], 1)

    def test_same_input_gives_byte_identical_sorted_output(self):
        a, _ = self.export("a")
        b, _ = self.export("b")
        for name in ("nodes.jsonl", "edges.jsonl"):
            self.assertEqual((a / name).read_bytes(), (b / name).read_bytes())
        ids = [n["id"] for n in read_jsonl(a / "nodes.jsonl")]
        self.assertEqual(ids, sorted(ids))
        edges = [(e["from"], e["rel"], e["to"]) for e in read_jsonl(a / "edges.jsonl")]
        self.assertEqual(edges, sorted(edges))

    def test_it_only_reads_its_input(self):
        before = tree_sha(self.mesh)
        self.export()
        self.assertEqual(tree_sha(self.mesh), before)
        self.assertEqual(sorted(p.name for p in self.mesh.iterdir()), ["refusals.jsonl", "runs", "state.json"])

    def test_output_inside_the_input_is_refused(self):
        with self.assertRaises(ValueError):
            graph.export(self.mesh, self.mesh / "out")
        self.assertFalse((self.mesh / "out").exists())

    def test_no_refusal_log_and_no_runs_dir_export_empty(self):
        mesh = self.tmp / "p3" / ".mesh"
        mesh.mkdir(parents=True)
        (mesh / "state.json").write_text(dump_doc(fixture_doc()), encoding="utf-8")
        summary = graph.export(mesh, self.tmp / "o3")
        self.assertEqual(summary["nodes"].get("Refusal", 0), 0)
        self.assertEqual(summary["misfits"]["run_logs_unlinked"]["count"], 0)
        self.assertEqual(graph.validate(self.tmp / "o3" / "knowledge"), [])


class ValidatorTests(GraphCase):
    def setUp(self):
        super().setUp()
        self.kdir, _ = self.export()

    def rewrite(self, name, edit):
        rows = read_jsonl(self.kdir / name)
        rows = edit(rows)
        (self.kdir / name).write_text("".join(graph.line(r) for r in rows), encoding="utf-8")

    def test_the_export_validates(self):
        self.assertEqual(graph.validate(self.kdir), [])

    def test_a_dangling_edge_fails(self):
        self.rewrite("edges.jsonl", lambda rows: rows + [{"from": "Refusal:1", "rel": "ON", "to": "WorkItem:WO-0999"}])
        self.assertTrue(any("dangling" in e for e in graph.validate(self.kdir)))

    def test_a_duplicate_id_fails(self):
        self.rewrite("nodes.jsonl", lambda rows: rows + [rows[0]])
        self.assertTrue(any("duplicate" in e for e in graph.validate(self.kdir)))

    def test_a_missing_or_mistyped_attribute_fails(self):
        def drop(rows):
            for r in rows:
                if r["class"] == "Run":
                    del r["commit"]
                    break
            return rows

        self.rewrite("nodes.jsonl", drop)
        self.assertTrue(any("commit" in e for e in graph.validate(self.kdir)))

    def test_a_wrong_type_fails(self):
        def bad(rows):
            for r in rows:
                if r["class"] == "Run":
                    r["attempt"] = "2"
            return rows

        self.rewrite("nodes.jsonl", bad)
        self.assertTrue(any("attempt" in e for e in graph.validate(self.kdir)))

    def test_an_unknown_class_or_relation_fails(self):
        self.rewrite("nodes.jsonl", lambda rows: rows + [{"id": "Thing:1", "class": "Thing", "key": "1"}])
        self.rewrite(
            "edges.jsonl", lambda rows: rows + [{"from": "Refusal:1", "rel": "CAUSED", "to": "Rule:unknown_caller"}]
        )
        errors = graph.validate(self.kdir)
        self.assertTrue(any("Thing" in e for e in errors))
        self.assertTrue(any("CAUSED" in e for e in errors))

    def test_an_edge_between_the_wrong_classes_fails(self):
        self.rewrite(
            "edges.jsonl", lambda rows: rows + [{"from": "Refusal:1", "rel": "VERIFIES", "to": "WorkItem:WO-0001"}]
        )
        self.assertTrue(any("VERIFIES" in e for e in graph.validate(self.kdir)))

    def test_an_id_that_does_not_match_class_and_key_fails(self):
        def bad(rows):
            rows[0]["key"] = "other"
            return rows

        self.rewrite("nodes.jsonl", bad)
        self.assertTrue(graph.validate(self.kdir))

    def test_unsorted_output_fails(self):
        self.rewrite("nodes.jsonl", lambda rows: list(reversed(rows)))
        self.assertTrue(any("sorted" in e for e in graph.validate(self.kdir)))

    def test_a_line_that_is_not_an_object_fails(self):
        with open(self.kdir / "edges.jsonl", "a", encoding="utf-8") as fh:
            fh.write("[1]\n")
        self.assertTrue(graph.validate(self.kdir))

    def test_missing_files_fail(self):
        (self.kdir / "edges.jsonl").unlink()
        self.assertTrue(any("edges.jsonl" in e for e in graph.validate(self.kdir)))


def ruling_line(rid, order=None, **over):
    r = {"id": rid, "base_commit": SHA, "question": f"question {rid}", "recommendation_outcome": "no_recommendation",
         "ruling": {"decision": f"decision {rid}", "by": "pm"}, "category": "layout_path", "reversible": True,
         "source": ".mesh/rulings.jsonl (recorded at decision time)"}
    if order is not None:
        r["order"] = order
    r.update(over)
    return json.dumps(r, sort_keys=True)


RULING_LINES = [
    ruling_line("R-0001", "WO-0001", options=["a", "b"], lead_recommendation="a", lead_recommendation_full="a, for x",
                recommendation_source="backend lead", recommendation_outcome="unchanged"),
    ruling_line("R-0002", "DEC-0001"),  # a decision-log entry: stored, no edge, no misfit
    ruling_line("R-0003", "WO-0077"),  # names no work item: a misfit
    ruling_line("R-0004"),  # no order at all: still a node, no edge, no misfit
    '{"torn',
    ruling_line("R-0004"),  # a repeated id: not a second node
]


class RulingExportTests(GraphCase):
    """WO-0101 Must 4: one Ruling node per line of .mesh/rulings.jsonl and an ON edge to its work item."""

    def setUp(self):
        super().setUp()
        (self.mesh / "rulings.jsonl").write_text("\n".join(RULING_LINES) + "\n", encoding="utf-8")

    def test_ruling_nodes_and_on_edges(self):
        kdir, summary = self.export()
        nodes = {n["id"]: n for n in read_jsonl(kdir / "nodes.jsonl")}
        edges = {(e["from"], e["rel"], e["to"]) for e in read_jsonl(kdir / "edges.jsonl")}
        self.assertEqual(sorted(k for k, n in nodes.items() if n["class"] == "Ruling"),
                         ["Ruling:R-0001", "Ruling:R-0002", "Ruling:R-0003", "Ruling:R-0004"])
        self.assertEqual(summary["nodes"]["Ruling"], 4)
        self.assertEqual(nodes["Ruling:R-0001"], {
            "id": "Ruling:R-0001", "class": "Ruling", "key": "R-0001", "order": "WO-0001", "category": "layout_path",
            "question": "question R-0001", "options": ["a", "b"], "recommendation": "a, for x",
            "recommended_by": "backend lead", "ruling": "decision R-0001", "decided_by": "pm"})
        self.assertEqual(nodes["Ruling:R-0002"]["order"], "DEC-0001")
        self.assertNotIn("order", nodes["Ruling:R-0004"])  # PM ruling D: omitted when there is none
        self.assertIsNone(nodes["Ruling:R-0004"]["options"])
        self.assertIsNone(nodes["Ruling:R-0004"]["recommendation"])
        ruling_edges = {e for e in edges if e[0].startswith("Ruling:")}
        self.assertEqual(ruling_edges, {("Ruling:R-0001", "ON", "WorkItem:WO-0001")})
        self.assertEqual(graph.validate(kdir), [])

    def test_the_ruling_misfits(self):
        _, summary = self.export()
        misfits = summary["misfits"]
        self.assertNotIn("ruling_records_absent", misfits)  # the file exists
        self.assertEqual(misfits["ruling_item_unknown"]["count"], 1)  # R-0003 only
        self.assertEqual(misfits["ruling_line_unreadable"]["count"], 2)  # the torn line and the repeated id
        for m in misfits.values():
            self.assertTrue(m["note"])

    def test_an_empty_rulings_file_still_removes_the_absent_misfit(self):
        (self.mesh / "rulings.jsonl").write_text("", encoding="utf-8")
        _, summary = self.export()
        self.assertNotIn("ruling_records_absent", summary["misfits"])
        self.assertEqual(summary["misfits"]["ruling_item_unknown"]["count"], 0)

    def test_without_a_rulings_file_the_f1_output_is_unchanged(self):
        (self.mesh / "rulings.jsonl").unlink()
        kdir, summary = self.export()
        self.assertIn("ruling_records_absent", summary["misfits"])
        self.assertNotIn("ruling_item_unknown", summary["misfits"])
        self.assertNotIn("ruling_line_unreadable", summary["misfits"])
        self.assertNotIn("Ruling", summary["nodes"])

    def test_a_ruling_edge_to_a_refusal_fails_validation(self):
        kdir, _ = self.export()
        with open(kdir / "edges.jsonl", "a", encoding="utf-8") as fh:
            fh.write('{"from":"Ruling:R-0001","rel":"ON","to":"Refusal:1"}\n')
        self.assertTrue(any("ON runs" in e for e in graph.validate(kdir)))


class IsolationTests(unittest.TestCase):
    FORBIDDEN = ("projmux", "pane", "tmux", "liveness", "identity", "pin", "confirm")

    def test_the_module_loads_none_of_the_pane_layer(self):
        code = (
            "import sys, json; sys.path.insert(0, sys.argv[1]); import mesh.graph; "
            "print(json.dumps(sorted(m for m in sys.modules if m.startswith('mesh'))))"
        )
        done = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT)], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        loaded = json.loads(done.stdout)
        self.assertIn("mesh.graph", loaded)
        self.assertEqual([m for m in loaded if m.split(".")[-1] in self.FORBIDDEN], [])


class CliTests(GraphCase):
    def cli(self, *argv):
        return subprocess.run(
            [sys.executable, str(CLI), *argv], capture_output=True, text=True, timeout=30, cwd=self.tmp
        )

    def test_export_then_validate(self):
        out = self.tmp / "cli-out"
        done = self.cli("graph", "export", "--mesh-dir", str(self.mesh), "--out", str(out))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["nodes"]["WorkItem"], 3)
        ok = self.cli("graph", "validate", str(out))  # the same directory export was given as --out
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertEqual(json.loads(ok.stdout), {"ok": True, "errors": []})
        (out / "knowledge" / "edges.jsonl").write_text('{"from":"x","rel":"ON","to":"y"}\n', encoding="utf-8")
        bad = self.cli("graph", "validate", str(out))
        self.assertEqual(bad.returncode, 1)
        self.assertIn("dangling", bad.stdout)

    def test_export_refusals_are_usage_errors(self):
        done = self.cli("graph", "export", "--mesh-dir", str(self.tmp / "nowhere"), "--out", str(self.tmp / "o"))
        self.assertEqual(done.returncode, 2)
        inside = self.cli("graph", "export", "--mesh-dir", str(self.mesh), "--out", str(self.mesh / "o"))
        self.assertEqual(inside.returncode, 2)


if __name__ == "__main__":
    unittest.main()
