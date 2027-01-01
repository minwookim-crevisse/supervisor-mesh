"""WO-0101 F2: a ruling recorded when it is made (DEC-0025). `mesh/rulings.py` holds the eval-case rules that
scripts/eval_rulings.py applies (one copy, not two) and appends rulings to `.mesh/rulings.jsonl`. Fixtures are invented
here."""

import json
import subprocess
import sys
import unittest

from _helpers import ROOT

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import eval_rulings as ev  # noqa: E402

from mesh import rulings  # noqa: E402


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
                     lead_recommendation_full="x" * 1300, question="see /home/someone/x")
        problems = rulings.validate([bad], profile="record")
        self.assertIn("R-0001: category 'nope' not in the enum", problems)
        self.assertIn("R-0001: ruling.decision must be a non-empty string", problems)
        self.assertIn("R-0001: lead_recommendation_full is 1300 characters (at most 1200)", problems)
        self.assertIn("R-0001: redaction: home path", problems)
        self.assertTrue(any("ruling.by 'alice'" in p for p in problems))

    def test_an_unknown_profile_is_an_error(self):
        with self.assertRaises(ValueError):
            rulings.validate([record()], profile="other")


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
