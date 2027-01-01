"""WO-0096: scripts/audit.sh never skips a phase silently. A phase whose tool is missing prints
`SKIPPED: <phase> (<reason>)`, the last line names every skipped phase, and AUDIT_REQUIRE turns a skip into a
failure. AUDIT_DRY=1 runs only the tool detection and the summary, so these tests start no gate."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from _helpers import ROOT

AUDIT = ROOT / "scripts" / "audit.sh"
# what audit.sh itself needs in dry mode; the tools under test (claude, ruff, uvx) are stubs or absent
BASE_TOOLS = ("bash", "env", "date", "awk", "mktemp", "rm", "dirname", "cat", "sed", "tr")


class AuditSkipTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.ran = self.tmp / "ran"
        for tool in BASE_TOOLS:
            found = shutil.which(tool)
            self.assertIsNotNone(found, f"host lacks {tool}")
            (self.bin / tool).symlink_to(found)

    def tearDown(self):
        self._tmp.cleanup()

    def stub(self, name: str) -> None:
        """A tool that is present; dry mode must only detect it, never run it."""
        p = self.bin / name
        p.write_text(f'#!/bin/sh\necho {name} >> "{self.ran}"\nexit 0\n', encoding="utf-8")
        p.chmod(0o755)

    def audit(self, **env: str) -> subprocess.CompletedProcess:
        full = {"PATH": str(self.bin), "HOME": str(self.tmp), "AUDIT_DRY": "1", **env}
        return subprocess.run(
            [str(self.bin / "bash"), str(AUDIT), "--fast"], env=full, capture_output=True, text=True, timeout=60
        )

    def last_line(self, r: subprocess.CompletedProcess) -> str:
        lines = [x for x in r.stdout.splitlines() if x.strip()]
        return lines[-1] if lines else ""

    def assert_nothing_ran(self):
        ran = self.ran.read_text() if self.ran.exists() else ""
        self.assertEqual(ran, "", "dry mode ran a tool")

    def test_all_present_plain_pass(self):
        self.stub("claude")
        self.stub("ruff")
        r = self.audit()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.last_line(r), "audit: PASS")
        self.assertNotIn("SKIPPED", r.stdout)
        self.assert_nothing_ran()

    def test_uvx_counts_as_linter(self):
        self.stub("claude")
        self.stub("uvx")
        r = self.audit()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.last_line(r), "audit: PASS")
        self.assert_nothing_ran()

    def test_cli_absent(self):
        self.stub("ruff")
        r = self.audit()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("SKIPPED: plugin validate (", r.stdout)
        self.assertNotIn("SKIPPED: lint", r.stdout)
        self.assertEqual(self.last_line(r), "audit: PASS (skipped: plugin validate)")

    def test_linter_absent(self):
        self.stub("claude")
        r = self.audit()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("SKIPPED: lint (", r.stdout)
        self.assertNotIn("SKIPPED: plugin validate", r.stdout)
        self.assertEqual(self.last_line(r), "audit: PASS (skipped: lint)")
        self.assert_nothing_ran()

    def test_both_absent(self):
        r = self.audit()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("SKIPPED: plugin validate (", r.stdout)
        self.assertIn("SKIPPED: lint (", r.stdout)
        self.assertEqual(self.last_line(r), "audit: PASS (skipped: plugin validate, lint)")

    def test_require_turns_skip_into_failure(self):
        self.stub("claude")
        r = self.audit(AUDIT_REQUIRE="lint")
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("lint", r.stderr)
        self.assertIn("AUDIT_REQUIRE", r.stderr)
        self.assertNotIn("audit: PASS", r.stdout)

    def test_require_validate_list(self):
        self.stub("ruff")
        r = self.audit(AUDIT_REQUIRE="lint,validate")
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("plugin validate", r.stderr)
        self.assertNotIn("audit: PASS", r.stdout)

    def test_require_met_passes(self):
        self.stub("claude")
        self.stub("ruff")
        r = self.audit(AUDIT_REQUIRE="validate,lint")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.last_line(r), "audit: PASS")

    def test_require_unknown_phase_is_usage_error(self):
        r = self.audit(AUDIT_REQUIRE="lnit")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("lnit", r.stderr)


if __name__ == "__main__":
    unittest.main()
