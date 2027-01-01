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
