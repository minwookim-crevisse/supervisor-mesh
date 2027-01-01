"""WO-0101 F2: a ruling recorded when it is made (DEC-0025). `mesh/rulings.py` holds the eval-case rules that
scripts/eval_rulings.py applies (one copy, not two) and appends rulings to `.mesh/rulings.jsonl`. Fixtures are invented
here."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from _helpers import ROOT

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import eval_rulings as ev  # noqa: E402

from mesh import rulings  # noqa: E402
from mesh.store import Store  # noqa: E402

CLI = ROOT / "mesh" / "cli.py"
SHA = "b" * 40
HOME_PATH = "/" + "home/someone/notes"  # built at run time: the scrub gate scans this file


class SharedRulesTests(unittest.TestCase):
    """Must 3: the script applies the module's rules; it keeps no copy of its own."""

    SHARED = ("CATEGORIES", "OUTCOMES", "BY_VALUES", "REQUIRED", "OPTIONAL", "LEAKS", "load", "leaks",
              "validate_record", "validate")

    def test_the_script_uses_the_module_rules(self):
        for name in self.SHARED:
            self.assertIs(getattr(ev, name), getattr(rulings, name), name)

    def test_the_script_defines_no_rule_of_its_own(self):
        text = (ROOT / "scripts" / "eval_rulings.py").read_text(encoding="utf-8")
        for name in ("def validate_record", "def _recommendation_full", "def leaks", "CATEGORIES =", "LEAKS ="):
            self.assertNotIn(name, text)


def record(**over):
    """A decision-time record: the eval-case shape minus the curation fields."""
    r = {
        "id": "R-0001", "order": "WO-0001", "base_commit": "a" * 40,
        "question": "Where does the ledger file live?", "options": ["docs/", ".mesh/"],
        "lead_recommendation": "Under docs/.", "lead_recommendation_full": "Under docs/, next to the tracker.",
        "recommendation_source": "backend lead", "recommendation_outcome": "unchanged",
        "ruling": {"decision": "Under docs/.", "by": "pm"}, "category": "layout_path", "reversible": True,
        "source": ".mesh/rulings.jsonl (recorded at decision time)",
    }
    r.update(over)
    return r


class ProfileTests(unittest.TestCase):
    """Must 1 (amended): a record and an eval case are two shapes, checked by the one set of rules."""

    def test_a_record_passes_the_record_profile(self):
        self.assertEqual(rulings.validate([record()], profile="record"), [])
        self.assertEqual(rulings.validate_record(record(), profile="record"), [])

    def test_order_is_optional_in_a_record(self):
        r = record()
        del r["order"]
        self.assertEqual(rulings.validate([r], profile="record"), [])
        self.assertTrue(rulings.validate([r], profile="eval"))  # the eval profile still needs it

    def test_a_record_carries_no_curation_field(self):
        for key, value in (("clean", True), ("unclean_reason", "x"), ("clean_check", []), ("precedent", False),
                           ("eval_priority", 1)):
            problems = rulings.validate([record(**{key: value})], profile="record")
            self.assertEqual(problems, [f"R-0001: {key} is a curation field; a decision-time record does not carry it"],
                             key)

    def test_a_record_is_not_an_eval_case_until_curated(self):
        self.assertTrue(rulings.validate([record()], profile="eval"))

    def test_a_record_naming_an_order_passes_eval_once_curated(self):
        r = record()
        curated = {**r, "clean": True, "eval_priority": 1}  # the curation fields added, nothing else changed
        self.assertEqual(rulings.validate([curated], profile="eval"), [])
        self.assertEqual(rulings.validate([curated]), [])  # eval is the default profile
        unclean = {**r, "clean": False, "unclean_reason": "base holds the answer", "eval_priority": 1}
        self.assertEqual(rulings.validate([unclean]), [])
        self.assertEqual({k: v for k, v in curated.items() if k in r}, r)

    def test_the_other_rules_hold_in_the_record_profile(self):
        bad = record(category="nope", ruling={"decision": "", "by": "alice"},
                     lead_recommendation_full="x" * 1300, question="see " + HOME_PATH)
        problems = rulings.validate([bad], profile="record")
        self.assertIn("R-0001: category 'nope' not in the enum", problems)
        self.assertIn("R-0001: ruling.decision must be a non-empty string", problems)
        self.assertIn("R-0001: lead_recommendation_full is 1300 characters (at most 1200)", problems)
        self.assertIn("R-0001: redaction: home path", problems)
        self.assertTrue(any("ruling.by 'alice'" in p for p in problems))

    def test_an_unknown_profile_is_an_error(self):
        with self.assertRaises(ValueError):
            rulings.validate([record()], profile="other")


def given(**over):
    """The arguments of one append, as the decider gives them."""
    g = {
        "question": "Where does the ledger file live?", "options": ["docs/", ".mesh/"],
        "recommendation": "Under docs/, next to the tracker.", "recommended_by": "backend lead",
        "outcome": "unchanged", "decision": "Under docs/.", "by": "pm", "category": "layout_path",
        "reversible": True, "order": "WO-0001", "base_commit": SHA,
    }
    g.update(over)
    return g


class ProjectCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "proj"
        self.mesh = self.root / ".mesh"
        Store(self.mesh).create()
        self.path = self.mesh / rulings.RULINGS

    def tearDown(self):
        self._tmp.cleanup()

    def lines(self):
        return [json.loads(x) for x in self.path.read_text(encoding="utf-8").split("\n") if x]


class AppendTests(ProjectCase):
    """Must 2: one ruling appended per call, under the state lock, ids never reused."""

    def test_an_appended_ruling_is_a_valid_record(self):
        rec = rulings.append(self.mesh, **given())
        self.assertEqual(rec["id"], "R-0001")
        self.assertEqual(self.lines(), [rec])
        self.assertEqual(rulings.validate(self.lines(), profile="record"), [])
        self.assertEqual(rec["lead_recommendation_full"], "Under docs/, next to the tracker.")
        self.assertEqual(rec["recommendation_source"], "backend lead")
        self.assertEqual(rec["ruling"], {"decision": "Under docs/.", "by": "pm"})
        self.assertEqual(rec["source"], rulings.SOURCE)
        self.assertFalse(set(rec) & set(rulings.CURATION_FIELDS))
        curated = {**rec, "clean": True, "eval_priority": 1}
        self.assertEqual(rulings.validate([curated], profile="eval"), [])

    def test_ids_follow_the_highest_id_ever_written(self):
        rulings.append(self.mesh, **given())
        with open(self.path, "a", encoding="utf-8") as fh:  # a hand-written line, then a torn one with a higher id
            fh.write('{"id": "R-0007", "question": "x"}\n{"id": "R-0009", "ques')
        rec = rulings.append(self.mesh, **given())
        self.assertEqual(rec["id"], "R-0010")
        text = self.path.read_text(encoding="utf-8")
        self.assertTrue(text.endswith("\n"))
        self.assertEqual(json.loads(text.split("\n")[-2])["id"], "R-0010")  # on a line of its own

    def test_no_recommendation_and_no_order(self):
        rec = rulings.append(self.mesh, **given(recommendation=None, recommended_by=None, outcome=None, order=None,
                                               options=None))
        self.assertEqual(rec["recommendation_outcome"], "no_recommendation")
        for key in ("order", "options", "lead_recommendation", "lead_recommendation_full", "recommendation_source"):
            self.assertNotIn(key, rec)
        self.assertEqual(rulings.validate(self.lines(), profile="record"), [])

    def test_a_locator_is_added_to_the_source(self):
        rec = rulings.append(self.mesh, **given(locator="docs/reports/WO-0001-backend.md Questions"))
        self.assertEqual(rec["source"], rulings.SOURCE + "; docs/reports/WO-0001-backend.md Questions")

    def refused(self, **over):
        with self.assertRaises(rulings.RulingRefused) as cm:
            rulings.append(self.mesh, **given(**over))
        self.assertFalse(self.path.exists())  # nothing was written
        return cm.exception.problems

    def test_refusals_write_nothing(self):
        self.assertIn("a recommendation needs the name of who made it (recommended_by)",
                      self.refused(recommended_by=None))
        self.assertIn("a recommendation needs its outcome (unchanged, changed_detail or overturned)",
                      self.refused(outcome=None))
        self.assertIn("an outcome is given but no recommendation", self.refused(recommendation=None,
                                                                              recommended_by=None))
        self.assertIn("a recommender is given but no recommendation", self.refused(recommendation=None,
                                                                                outcome=None))
        self.assertIn("an operating_model ruling is never reversible",
                      self.refused(category="operating_model", reversible=True))
        self.assertIn("no base commit: give one, or record from inside a git repository",
                      self.refused(base_commit=None))
        self.assertIn("R-0001: category 'nope' not in the enum", self.refused(category="nope"))
        self.assertIn("R-0001: redaction: home path", self.refused(question="see " + HOME_PATH))

    def test_an_over_long_recommendation_names_the_cap_and_the_length(self):
        problems = self.refused(recommendation="x" * 1201)
        self.assertIn("R-0001: lead_recommendation_full is 1201 characters (at most 1200)", problems)

    def test_an_order_that_is_no_item_is_recorded(self):  # PM ruling C: never refused for its order
        for order in ("DEC-0001", "D12", "WO-0099"):
            self.assertEqual(rulings.append(self.mesh, **given(order=order))["order"], order)

    def test_an_uninitialised_project_is_refused_by_the_store(self):
        from mesh.model import NotInitialized

        with self.assertRaises(NotInitialized):
            rulings.append(Path(self._tmp.name) / "nowhere" / ".mesh", **given())


def cli_args(**over):
    g = given(**over)
    args = ["ruling", "record", "--question", g["question"], "--decision", g["decision"], "--by", g["by"],
            "--category", g["category"], "--reversible", "yes" if g["reversible"] else "no",
            "--base-commit", g["base_commit"]]
    for o in g["options"] or ():
        args += ["--option", o]
    for key, flag in (("recommendation", "--recommendation"), ("recommended_by", "--recommended-by"),
                      ("outcome", "--outcome"), ("order", "--order")):
        if g[key] is not None:
            args += [flag, g[key]]
    return args


class CliTests(ProjectCase):
    def cli(self, *argv):
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)}
        return subprocess.run([sys.executable, str(CLI), *argv], capture_output=True, text=True, timeout=30, env=env)

    def test_record_through_the_command_passes_the_eval_rules(self):
        done = self.cli(*cli_args())
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        self.assertEqual(out["record"]["id"], "R-0001")
        self.assertEqual(self.lines(), [out["record"]])
        curated = self.mesh.parent / "curated.jsonl"
        curated.write_text(json.dumps({**out["record"], "clean": True, "eval_priority": 1}) + "\n", encoding="utf-8")
        ev_run = subprocess.run([sys.executable, str(ROOT / "scripts" / "eval_rulings.py"), str(curated)],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(ev_run.returncode, 0, ev_run.stdout)
        self.assertIn("valid: 1 records", ev_run.stdout)

    def test_a_refusal_exits_1_and_lists_the_problems(self):
        done = self.cli(*cli_args(category="operating_model", reversible=True))
        self.assertEqual(done.returncode, 1)
        self.assertEqual(json.loads(done.stdout)["problems"], ["an operating_model ruling is never reversible"])
        self.assertFalse(self.path.exists())

    def test_two_processes_at_once_leave_two_valid_lines(self):
        store = Store(self.mesh)
        with store.locked():  # both start while the lock is held, so both must wait for it
            procs = [
                subprocess.Popen([sys.executable, str(CLI), *cli_args(decision=f"Decision {n}.")],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                 env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.root)})
                for n in (1, 2)
            ]
            time.sleep(0.5)
            self.assertFalse(self.path.exists())
        results = [p.communicate(timeout=30) + (p.returncode,) for p in procs]
        self.assertEqual([r[2] for r in results], [0, 0], results)
        lines = self.lines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(sorted(r["id"] for r in lines), ["R-0001", "R-0002"])
        self.assertEqual(sorted(r["ruling"]["decision"] for r in lines), ["Decision 1.", "Decision 2."])
        self.assertEqual(rulings.validate(lines, profile="record"), [])


class IsolationTests(unittest.TestCase):
    FORBIDDEN = ("projmux", "pane", "tmux", "liveness", "identity", "pin", "confirm")

    def test_the_module_loads_none_of_the_pane_layer(self):
        code = (
            "import sys, json; sys.path.insert(0, sys.argv[1]); import mesh.rulings; "
            "print(json.dumps(sorted(m for m in sys.modules if m.startswith('mesh'))))"
        )
        done = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT)], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        loaded = json.loads(done.stdout)
        self.assertIn("mesh.rulings", loaded)
        self.assertEqual([m for m in loaded if m.split(".")[-1] in self.FORBIDDEN], [])


if __name__ == "__main__":
    unittest.main()
