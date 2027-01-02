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


class HostSkeletonTests(unittest.TestCase):
    """The Host shape (design 2.3) and the null host (design 2.6): every write refused as an unknown caller is today,
    every read answered. The core never imports the projmux adapter."""

    def setUp(self):
        import tempfile

        from mesh.store import Store

        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "proj"
        self.root.mkdir()
        (Path(self._tmp.name) / "home").mkdir()
        self.env = {"HOME": str(Path(self._tmp.name) / "home"), "PATH": "/nonexistent"}
        Store(self.root / ".mesh").create()

    def tearDown(self):
        self._tmp.cleanup()

    def test_host_exports_the_shape(self):
        for name in ("Host", "NullHost", "NULL_HOST", "Observation", "Delivery"):
            self.assertTrue(hasattr(host, name), name)
        self.assertIsInstance(host.NULL_HOST, host.NullHost)

    def test_the_null_host_answers_nothing_and_refuses_nothing_itself(self):
        from mesh.model import NO_FACTS, Caller

        null = host.NULL_HOST
        self.assertFalse(null.panes)
        self.assertEqual(null.resolver(self.root)(), Caller.unknown())
        self.assertIsNone(null.live_session)
        self.assertFalse(null.popup()(["x"], {}, 1.0))
        self.assertIsNone(null.check_handover(None, "uid", refuse=None, prove=None, confirm=None))
        self.assertIsNone(null.apply_pin(None, None, "uid", None))
        self.assertIs(null.lead_facts(self.root)(frozenset(), None, None, None), NO_FACTS)
        self.assertEqual(null.observe(None, None), host.Observation(pm=(None, None)))
        self.assertFalse(null.transient("registration-readiness-lease-timeout"))
        with self.assertRaises(MeshError) as cm:
            null.deliver("t", "s", "text", "ref")
        self.assertEqual(str(cm.exception), "this context has no project root or projmux adapter")

    def test_a_context_defaults_to_the_null_host(self):
        from mesh import tools

        ctx = tools.Context.for_project(self.root, self.env)
        self.assertIs(ctx.host, host.NULL_HOST)

    def test_null_host_writes_are_refused_as_an_unknown_caller_is_today(self):
        from mesh import tools
        from mesh.model import Caller

        for name, args in (
            ("work_transition", {"item_id": "WO-0001", "verb": "ready"}),
            ("tracker_render", {}),
        ):
            null = tools.call(tools.Context.for_project(self.root, self.env, clock=lambda: "t"), name, args)
            today = tools.call(
                tools.Context.for_project(self.root, self.env, clock=lambda: "t", caller=Caller.unknown), name, args
            )
            self.assertFalse(null.ok, name)
            self.assertEqual(null.data, today.data, name)
            self.assertEqual(null.data["error"]["rule"], "unknown_caller", name)
        self.assertEqual(null.data["error"]["reason"], "caller_not_pm")

    def refused_as_today(self, name: str, args: dict) -> dict:
        """One write through the null host (its own resolver), byte-equal to the same write by an injected
        `Caller.unknown` through the projmux host (today's unknown caller, the adapter present)."""
        from _mesh_fakes import projmux_host

        from mesh import tools
        from mesh.model import Caller

        null = tools.call(tools.Context.for_project(self.root, self.env, clock=lambda: "t"), name, args)
        today_ctx = tools.Context.for_project(
            self.root, self.env, clock=lambda: "t", caller=Caller.unknown, host=projmux_host(self.env)
        )
        today = tools.call(today_ctx, name, args)
        self.assertFalse(null.ok, name)
        self.assertEqual(null.data, today.data, name)
        return null.data["error"]

    def test_null_host_work_tools_are_refused_unknown_caller(self):
        """state.py:376-379: the work verbs refuse an unknown caller; work_dispatch reaches that refusal because
        `_adapters` fails only for a missing root, never for a missing pane layer."""
        new = {"goal": "g", "done_criteria": ["c"], "role": "backend", "type": "feature"}
        for name, args in (
            ("work_new", new),
            ("work_transition", {"item_id": "WO-0001", "verb": "ready"}),
            ("work_dispatch", {"item_id": "WO-0001"}),
        ):
            err = self.refused_as_today(name, args)
            self.assertEqual((err["reason"], err["rule"]), ("unknown_caller", "unknown_caller"), name)

    def test_null_host_pm_tools_are_refused_caller_not_pm(self):
        for name, args in (
            ("mesh_init", {"apply": True, "plan_id": "p"}),
            ("tracker_render", {}),
            ("companions_install", {"event_id": "E-1"}),
            ("pane_command", {"role": "backend", "command": "/x"}),
            ("pane_command", {"role": "backend", "command": "/x", "propose": True}),
        ):
            err = self.refused_as_today(name, args)
            self.assertEqual((err["reason"], err["rule"]), ("caller_not_pm", "unknown_caller"), name)

    def test_the_projmux_host_delivers_and_classifies_through_projmux(self):
        from _mesh_fakes import projmux_host

        sends = []

        class Pmx:
            def send(self, target, source, text, ref):
                sends.append((target, source, text, ref))
                return projmux.Sent(False, 1, "registration-readiness-lease-timeout", "refused")

        ph = projmux_host(self.env)
        ph.pmx = Pmx()
        got = ph.deliver("t-uid", None, "text", "mesh-WO-0001-d1")
        self.assertEqual(got, host.Delivery(False, 1, "registration-readiness-lease-timeout"))
        self.assertEqual(sends, [("t-uid", None, "text", "mesh-WO-0001-d1")])
        for reason in ("registration-readiness-lease-timeout", "no-such-agent", None, ""):
            self.assertEqual(ph.transient(reason), projmux.transient(reason), reason)

    def test_the_lead_facts_live_in_the_adapter(self):
        """C5c: `facts.py` imports no pane module; the projmux half of the provider is the adapter's."""
        from mesh import facts, host_projmux

        self.assertEqual(imported_modules("facts") & SEVEN, set())
        self.assertFalse(hasattr(facts, "projmux_facts"))
        self.assertTrue(callable(host_projmux.projmux_facts))

    def test_the_event_prover_comes_from_the_host(self):
        """D123 through the host's live_session: the null host has none, so a candidate event stays unproven."""
        from _mesh_fakes import projmux_host

        from mesh import tools

        self.assertIsNone(tools.event_prover(tools.Context.for_project(self.root, self.env)))
        ph = projmux_host(self.env)
        self.assertIsNotNone(tools.event_prover(tools.Context.for_project(self.root, self.env, host=ph)))

    def test_the_caller_proof_is_the_resolvers(self):
        """C5d: `layers.proven_caller` asks a resolver that carries `proven` (the projmux host's `PaneResolver`: D108
        ancestry, D109 pin verdict) and takes any other caller as given; layers imports no pane module, not lazily."""
        from mesh import host_projmux, layers, tools
        from mesh.model import Caller

        self.assertEqual(imported_modules("layers") & SEVEN, set())
        self.assertFalse(hasattr(tools, "caller_from_env"))
        asked = []

        class Proving:
            def __call__(self):
                return Caller.pm("as-called")

            def proven(self, store, tool):
                asked.append((store, tool))
                return Caller.unknown("why", "not_descendant")

        self.assertEqual(layers.proven_caller(Proving(), "store", "work_new"), Caller.unknown("why", "not_descendant"))
        self.assertEqual(asked, [("store", "work_new")])
        self.assertEqual(layers.proven_caller(lambda: Caller.pm("inj"), "store"), Caller.pm("inj"))
        resolver = host_projmux.ProjmuxHost(self.env).resolver(self.root)
        self.assertIsInstance(resolver, host_projmux.PaneResolver)
        self.assertTrue(callable(resolver.proven))
        self.assertIs(host_projmux.ProjmuxHost(self.env).resolver(None), Caller.unknown)

    def test_mesh_status_reads_the_pane_side_from_one_host_observation(self):
        """C5e: `mesh_status` asks the host once (`observe`) for the pane-side facts, with the document already read;
        tools reads no liveness module."""
        from mesh import tools
        from mesh.model import Caller

        self.assertNotIn("liveness", imported_modules("tools"))
        seen = []

        class Observing(host.NullHost):
            def observe(self, ctx, doc):
                seen.append(doc)
                return host.Observation(caller=Caller.pm("pm-uid"), agents=(), live={}, pm=("pm-uid", True))

        ctx = tools.Context.for_project(self.root, self.env, clock=lambda: "2026-11-18T00:00:00Z", host=Observing())
        out = tools.call(ctx, "mesh_status", {}).data
        self.assertEqual(len(seen), 1)
        self.assertIsNotNone(seen[0])
        self.assertEqual(out["identity"]["kind"], "pm")
        self.assertEqual(out["pm"], {"uid": "pm-uid", "running": True})
        self.assertNotIn("projmux", out)

    def test_null_host_reads_answer(self):
        from mesh import tools

        ctx = tools.Context.for_project(self.root, self.env, clock=lambda: "2026-11-18T00:00:00Z")
        for name in ("mesh_status", "mesh_metrics", "work_list"):
            self.assertTrue(tools.call(ctx, name, {}).ok, name)
        self.assertEqual(tools.call(ctx, "mesh_status", {}).data["projmux"], "unavailable")

    def test_the_projmux_host_holds_the_adapters(self):
        from _mesh_fakes import projmux_host

        from mesh import tools

        ph = projmux_host(self.env)
        self.assertTrue(ph.panes)
        ctx = tools.Context.for_project(self.root, self.env, host=ph)
        self.assertIs(ctx.host, ph)
        self.assertIsNotNone(ph.pmx)
        self.assertIsNotNone(ph.tmux)
        for gone in ("pmx", "tmux", "pane_caller"):  # C5f: the context holds the host, not its adapters
            self.assertFalse(hasattr(ctx, gone), gone)
        self.assertIs(ctx.origin_caller, ctx.caller)

    def test_tools_imports_no_pane_module(self):
        self.assertEqual(imported_modules("tools") & SEVEN, set())

    def test_cli_imports_no_pane_module(self):
        """C4: the CLI front door reaches the pane layer only through the adapter."""
        self.assertEqual(imported_modules("cli") & SEVEN, set())

    def test_the_hook_and_liveness_bodies_live_in_the_adapter(self):
        """C4: the section-9a hook body and the D143 liveness command bodies are the adapter's; the pure payload
        parsing is in layers (re-exported by cli), so the adapter never imports cli."""
        from mesh import cli, host_projmux, layers

        for name in ("record_event", "liveness_report", "liveness_once", "liveness_units"):
            self.assertTrue(callable(getattr(host_projmux, name, None)), name)
        for name in ("operator_prompt", "is_coordination_envelope", "COORDINATION_KIND"):
            self.assertIs(getattr(cli, name), getattr(layers, name), name)
        self.assertNotIn("cli", imported_modules("host_projmux"))

    def test_no_core_module_imports_the_adapter(self):
        entry = {"cli", "mcp_server"}
        for path in sorted((ROOT / "mesh").glob("*.py")):
            if path.stem in entry | {"host_projmux"}:
                continue
            self.assertNotIn("host_projmux", imported_modules(path.stem), path.name)
        self.assertEqual(imported_modules("host") & (SEVEN | {"host_projmux"}), set())


class EntryPointHostSelectionTests(unittest.TestCase):
    """Design 2.5 / D-4 and PM condition 2: an entry point selects the null host ONLY when the adapter module itself is
    absent, says so in one stderr line (nothing on stdout, nothing in state), and otherwise fails loudly. Each entry
    point runs as the plugin runs it (`python3 <plugin>/mesh/<entry>.py`) from a copy of mesh/ with files deleted."""

    ABSENT = ("host_projmux",)

    def setUp(self):
        import tempfile

        from mesh.store import Store

        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "proj"
        self.root.mkdir()
        (Path(self._tmp.name) / "home").mkdir()
        self.env = {
            "HOME": str(Path(self._tmp.name) / "home"),
            "PATH": "/nonexistent",
            "CLAUDE_PROJECT_DIR": str(self.root),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        Store(self.root / ".mesh").create()

    def tearDown(self):
        self._tmp.cleanup()

    def entry(self, module: str, args: list[str], absent=ABSENT, stdin: str = ""):
        import shutil
        import subprocess

        plugin = Path(self._tmp.name) / ("plugin-" + "-".join(absent))
        if not plugin.exists():
            (plugin / "mesh").mkdir(parents=True)
            for path in (ROOT / "mesh").glob("*.py"):
                if path.stem not in absent:
                    shutil.copy2(path, plugin / "mesh" / path.name)
        return subprocess.run(
            [sys.executable, str(plugin / "mesh" / f"{module}.py"), *args],
            input=stdin, capture_output=True, text=True, env=self.env, cwd=str(self.root), timeout=60,
        )  # fmt: skip

    def mesh_files(self) -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in sorted((self.root / ".mesh").rglob("*")) if p.is_file()}

    def assert_one_notice(self, err: str):
        self.assertEqual(err.splitlines(), [f"supervisor-mesh: {host.NULL_HOST_NOTICE}"], err)

    def test_the_mcp_server_starts_with_the_null_host_and_says_so_once(self):
        import json

        lines = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "work_list", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "work_new", "arguments": {
                "goal": "g", "done_criteria": ["c"], "role": "backend", "type": "feature"}}},
        ]  # fmt: skip
        proc = self.entry("mcp_server", [], stdin="".join(json.dumps(m) + "\n" for m in lines))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assert_one_notice(proc.stderr)
        replies = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, 2, 3, 4])
        self.assertEqual(len(replies[1]["result"]["tools"]), 11)
        self.assertFalse(replies[2]["result"]["isError"])
        refused = replies[3]["result"]
        self.assertTrue(refused["isError"])
        self.assertEqual(refused["structuredContent"]["error"]["reason"], "unknown_caller")

    def test_the_cli_runs_a_tool_with_the_null_host_and_says_so_once(self):
        import json

        proc = self.entry("cli", ["work_list"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assert_one_notice(proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["ok"])
        proc = self.entry("cli", ["work_new", "--goal", "g", "--role", "backend", "--type", "feature",
                                  "--done-criteria", '["c"]'])  # fmt: skip
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assert_one_notice(proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["error"]["reason"], "unknown_caller")

    def test_the_hook_records_nothing_and_exits_0_without_the_adapter(self):
        """PM ruling D-1."""
        before = self.mesh_files()
        payload = '{"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": "approve"}'
        proc = self.entry("cli", ["event", "record", "--source", "terminal"], stdin=payload)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assert_one_notice(proc.stderr)
        self.assertEqual(self.mesh_files(), before)

    def test_liveness_prints_one_line_and_exits_2_without_the_adapter(self):
        """PM ruling D-1: a usage exit, no refusal code."""
        before = self.mesh_files()
        for args in (["liveness"], ["liveness", "--once"], ["liveness", "install"]):
            proc = self.entry("cli", args)
            self.assertEqual(proc.returncode, 2, (args, proc.stderr))
            self.assertEqual(proc.stdout, "", args)
            self.assert_one_notice(proc.stderr)
        self.assertEqual(self.mesh_files(), before)

    def test_an_adapter_present_but_broken_fails_loudly(self):
        """D-4: only the adapter module itself being absent selects the null host; a missing pane module under a
        present adapter is a broken install and fails at start."""
        for module, args in (("cli", ["work_list"]), ("mcp_server", [])):
            proc = self.entry(module, args, absent=("projmux",))
            self.assertNotEqual(proc.returncode, 0, module)
            self.assertIn("Error", proc.stderr, module)
            self.assertNotIn(host.NULL_HOST_NOTICE, proc.stderr, module)

    def test_the_selection_lives_in_the_entry_points(self):
        """Never in the core: no core module names the adapter (checked above); both entry points guard it."""
        for name in ("cli", "mcp_server"):
            text = (ROOT / "mesh" / f"{name}.py").read_text(encoding="utf-8")
            self.assertTrue('exc.name != "mesh.host_projmux"' in text, name)


if __name__ == "__main__":
    unittest.main()
