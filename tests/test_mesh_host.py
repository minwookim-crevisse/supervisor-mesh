"""WO-0107: the host seam. `mesh/host.py` holds the pure helpers the core shares with the pane layer (survey C3) and
the neutral records; the core reads them there, never from a pane module. Parsed, not grepped."""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mesh import host, projmux  # noqa: E402
from mesh.model import MeshError  # noqa: E402

SEVEN = {"projmux", "pane", "tmux", "liveness", "identity", "pin", "confirm"}


def imported_modules(name: str) -> set[str]:
    """Every mesh module `mesh/<name>.py` imports, at any depth of the file (lazy imports included)."""
    tree = ast.parse((ROOT / "mesh" / f"{name}.py").read_text(encoding="utf-8"))
    out: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out |= {a.name.split(".")[1] for a in n.names if a.name.startswith("mesh.")}
        elif isinstance(n, ast.ImportFrom):
            mod = n.module or ""
            if n.level == 1 and mod:
                out.add(mod.split(".")[0])
            elif n.level == 1:
                out |= {a.name for a in n.names}
            elif mod == "mesh":
                out |= {a.name for a in n.names}
            elif mod.startswith("mesh."):
                out.add(mod.split(".")[1])
    return out


class NeutralHelpersTests(unittest.TestCase):
    """Survey C3: one definition, re-exported by projmux (the same objects, so every existing reference holds)."""

    def test_host_exports_the_helpers(self):
        for name in ("instant", "CwdRule", "cwd_matches", "HostUnavailable", "AgentFact"):
            self.assertTrue(hasattr(host, name), name)

    def test_projmux_reexports_the_same_objects(self):
        self.assertIs(projmux.instant, host.instant)
        self.assertIs(projmux.CwdRule, host.CwdRule)
        self.assertIs(projmux.cwd_matches, host.cwd_matches)

    def test_projmux_unavailable_is_a_host_unavailable_and_keeps_its_code(self):
        self.assertTrue(issubclass(projmux.ProjmuxUnavailable, host.HostUnavailable))
        self.assertTrue(issubclass(host.HostUnavailable, MeshError))
        self.assertEqual(projmux.ProjmuxUnavailable.code, "projmux_unavailable")
        self.assertEqual(host.HostUnavailable.code, "host_unavailable")

    def test_instant_parses_as_before(self):
        self.assertEqual(host.instant("1970-01-01T00:00:10Z"), 10.0)
        self.assertEqual(host.instant("1970-01-01T00:00:10.5+00:00"), 10.5)
        self.assertIsNone(host.instant("not a time"))
        self.assertIsNone(host.instant(None))

    def test_host_imports_no_pane_module(self):
        self.assertEqual(imported_modules("host") & SEVEN, set())

    def test_status_imports_no_pane_module(self):
        self.assertEqual(imported_modules("status") & SEVEN, set())


class ViewWithoutPaneModulesTests(unittest.TestCase):
    """Survey C2: the project view is pure; the pane facts it shows arrive as plain values in its Snapshot."""

    def test_view_imports_neither_pin_nor_projmux(self):
        self.assertEqual(imported_modules("view") & SEVEN, set())

    def test_the_snapshot_carries_plain_pane_facts(self):
        from dataclasses import fields

        from mesh import view

        names = {f.name for f in fields(view.Snapshot)}
        self.assertTrue({"pm", "pm_offline", "windows", "readiness"} <= names, names)
        self.assertNotIn("agents", names)


if __name__ == "__main__":
    unittest.main()
