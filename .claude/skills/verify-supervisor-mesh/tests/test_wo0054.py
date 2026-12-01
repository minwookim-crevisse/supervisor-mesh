"""WO-0054: the skill gaps the live runs WO-0043, WO-0050 and WO-0060 found. Each class is one Must item of the order;
run against an older smv.py (SMV_UNDER_TEST) to see the red result.

Screen fixtures (tests/fixtures/) are reconstructed from the redacted live captures: `usage-limit-footer.txt` from
WO-0050 panes 067/073 (the footer under the box), `usage-limit-above.txt` from the WO-0060 PM pane bottom (the lines
above the box), `mcp-dialog.txt` from the WO-0050 `/mcp` capture 034 (its kept lines: `MCP servers`, `9 servers`,
`Plugin MCPs`, the tool-count line), with the `Built-in MCPs` section the order names and neutral server names in
the lines that capture did not keep."""
import ast
import json
import os
import subprocess
import unittest
from pathlib import Path

from harness import CHECKOUT, RULE, SKILL, TESTS, Env, load_smv, ready_screen, uid

m = load_smv()
FIX = TESTS / "fixtures"
PREFIX = "mcp__plugin_supervisor-mesh_supervisor-mesh__"
UUID = "0f1e2d3c-4b5a-6978-8a9b-0c1d2e3f4a5b"


def out(r) -> str:
    return r.stdout + r.stderr


def fixture(name: str) -> str:
    return (FIX / name).read_text()


def enters(e: Env) -> int:
    return sum(k == ["Enter"] for k in e.keys_sent())


# ---------------------------------------------------------------- Must 1: send waits for the typed text to render

class SendRender(unittest.TestCase):
    def test_text_rendered_after_some_polls_is_sent(self):
        e = Env(self.addCleanup)
        e.make_run()
        e.pane()["render_after"] = 4  # the box shows the text only from the 4th capture after typing
        e.save()
        r = e.smv("send", "--text", "/context")
        self.assertEqual(r.returncode, 0, out(r))
        self.assertEqual(enters(e), 1)
        log = (e.run_root / "evidence/sends.log").read_text()
        self.assertIn("TYPE /context", log)
        self.assertIn("KEY Enter", log)

    def test_text_never_rendered_is_not_sent_and_no_enter_is_pressed(self):
        e = Env(self.addCleanup)
        e.make_run()
        e.pane()["render_after"] = 10 ** 9
        e.save()
        r = e.smv("send", "--text", "hello", "--render-wait", "2")
        self.assertEqual(r.returncode, 3, out(r))
        self.assertIn("NOT SENT (3)", out(r))
        self.assertIn("2 s", out(r), "the bound is named in the failure")
        self.assertEqual(enters(e), 0, "never an Enter on an unrendered box")
        self.assertEqual(sum(1 for k in e.keys_sent() if k[:1] == ["-l"]), 1, "typed once, never retyped")
        self.assertIn("stopped before Enter #1", (e.run_root / "evidence/notes.md").read_text())

    def test_render_wait_default_is_bounded(self):
        e = Env(self.addCleanup)
        r = e.smv("send", "--help")
        self.assertIn("--render-wait", out(r))
        self.assertTrue(10 <= m.RENDER_WAIT_S <= 15, m.RENDER_WAIT_S)


# ---------------------------------------------------------------- Must 2: usage-limit stop

class UsageLimit(unittest.TestCase):
    def test_screens(self):
        self.assertEqual(m.screen_state(fixture("usage-limit-footer.txt")), "usage-limit")
        self.assertEqual(m.screen_state(fixture("usage-limit-above.txt")), "usage-limit")
        self.assertEqual(m.screen_state(fixture("usage-limit-after-liveness.txt")), "ready",
                         "a completed turn after the limit lines means the pane works again")
        self.assertEqual(m.screen_state(fixture("ready-auto-mode.txt")), "ready")
        self.assertEqual(m.STOP_CODES["usage-limit"], 14)

    def test_wait_send_and_status_stop_with_14(self):
        for name in ("usage-limit-footer.txt", "usage-limit-above.txt"):
            with self.subTest(name):
                e = Env(self.addCleanup)
                e.make_run(screen=fixture(name).replace("❯ \n", "❯ {box}\n"))
                r = e.smv("wait", "--ready", "--timeout", "5", "--poll", "0.2")
                self.assertEqual(r.returncode, 14, out(r))
                self.assertIn("STOP (14)", out(r))
                self.assertIn("resume: ", out(r))
                r = e.smv("send", "--text", "hello")
                self.assertEqual(r.returncode, 14, out(r))
                self.assertEqual(e.keys_sent(), [], "nothing typed into a usage-limited pane")
                r = e.smv("status")
                self.assertEqual(r.returncode, 14, out(r))

    def test_documented(self):
        skill = (SKILL / "SKILL.md").read_text()
        self.assertIn("| 14 |", skill)
        self.assertIn(f"`{m.RESUME['usage-limit']}`", skill)


# ---------------------------------------------------------------- Must 3a: the /mcp dialog is a documented stop

class McpDialog(unittest.TestCase):
    def test_dialog_is_recognised(self):
        text = fixture("mcp-dialog.txt")
        self.assertEqual(m.screen_state(text), "mcp")
        self.assertEqual(m.STOP_CODES["mcp"], 13)

    def test_wait_after_mcp_stops_with_13_not_124_and_mcp_check_passes(self):
        e = Env(self.addCleanup)
        e.make_run()
        e.pane()["screens"]["mcp"] = fixture("mcp-dialog.txt")
        e.pane()["on_enter"] = ["submit-screen:mcp"]
        e.save()
        self.assertEqual(e.smv("send", "--text", "/mcp").returncode, 0)
        r = e.smv("wait", "--timeout", "5", "--poll", "0.2")
        self.assertEqual(r.returncode, 13, out(r))
        self.assertIn("/mcp", out(r))
        r = e.smv("mcp-check")
        self.assertEqual(r.returncode, 0, out(r))
        self.assertEqual(enters(e), 1, "smv pressed nothing in the dialog")


# ---------------------------------------------------------------- Must 3b: config-set on the scratch config only

CONFIG = ('operator_channel = "terminal"\n\n[pane_command]\nrender_wait_s = 3\n\n[verify]\n# prepare = []\n\n'
          '[[verify.commands]]\nargv = ["test", "-f", "x"]\n')


class ConfigSet(unittest.TestCase):
    def setup(self) -> Env:
        e = Env(self.addCleanup)
        e.make_run()
        (e.proj / ".mesh").mkdir()
        (e.proj / ".mesh/config.toml").write_text(CONFIG)
        return e

    def parsed(self, e: Env) -> dict:
        import tomllib
        return tomllib.loads((e.proj / ".mesh/config.toml").read_text())

    def test_set_existing_and_new_keys(self):
        e = self.setup()
        r = e.smv("config-set", "--key", "pane_command.render_wait_s", "--value", "15")
        self.assertEqual(r.returncode, 0, out(r))
        self.assertEqual(self.parsed(e)["pane_command"], {"render_wait_s": 15})
        step = (e.run_root / "evidence/steps").glob("*config-set*")
        text = "".join(p.read_text() for p in step)
        self.assertRegex(text, r"sha256 before [0-9a-f]{64}")
        self.assertRegex(text, r"sha256 after [0-9a-f]{64}")
        self.assertIn("CHANGED pane_command.render_wait_s: 3 -> 15", text)
        r = e.smv("config-set", "--key", "pane_command.proposal_ttl_s", "--value", "3600")
        self.assertEqual(r.returncode, 0, out(r))
        r = e.smv("config-set", "--key", "newtable.flag", "--value", "true")
        self.assertEqual(r.returncode, 0, out(r))
        cfg = self.parsed(e)
        self.assertEqual(cfg["pane_command"], {"render_wait_s": 15, "proposal_ttl_s": 3600})
        self.assertEqual(cfg["newtable"], {"flag": True})
        self.assertEqual(cfg["operator_channel"], "terminal", "nothing else changed")

    def test_refusals_change_nothing(self):
        e = self.setup()
        target = e.base / "outside.toml"
        target.write_text(CONFIG)
        (e.proj / "link.toml").symlink_to(target)
        before = (e.proj / ".mesh/config.toml").read_bytes()
        for extra in (["--file", "../outside.toml"], ["--file", str(target)], ["--file", "link.toml"],
                      ["--file", ".git/config"]):
            r = e.smv("config-set", "--key", "a.b", "--value", "1", *extra)
            self.assertEqual(r.returncode, 2, f"{extra} {out(r)}")
        for key, value in (("verify.commands", "1"), ("a..b", "1"), ("a.b", "not toml"), ("a b.c", "1")):
            r = e.smv("config-set", "--key", key, "--value", value)
            self.assertEqual(r.returncode, 2, f"{key}={value} {out(r)}")
        self.assertEqual((e.proj / ".mesh/config.toml").read_bytes(), before)
        self.assertEqual(target.read_text(), CONFIG)


# ---------------------------------------------------------------- Must 3c/3d: the init allowlist and the recipe

def shipped_init_creates() -> set[str]:
    """What mesh_init apply (stack none) creates in an empty scratch project whose .claude/settings.json already
    exists, read from the checkout's mesh/init.py: COMMON, AGENTS.md, .gitignore and the .mesh files."""
    tree = ast.parse((CHECKOUT / "mesh/init.py").read_text())
    common = next(n.value for n in tree.body if isinstance(n, ast.Assign)
                  and any(getattr(t, "id", None) == "COMMON" for t in n.targets))
    keys = {k.value for k in common.keys}
    return keys | {"AGENTS.md", ".gitignore", ".mesh/state.json", ".mesh/config.toml", ".mesh/.gitignore",
                   ".mesh/bin/mesh"}


class InitAllowlist(unittest.TestCase):
    def test_allow_file_follows_the_shipped_init(self):
        rows = [x.split(" ", 1) for x in (SKILL / "features/mcp-init.allow").read_text().splitlines()
                if x and not x.startswith("#")]
        added = {rel for kind, rel in rows if kind == "ADDED"}
        self.assertEqual(added - {".mesh/state.lock"}, shipped_init_creates())
        self.assertIn(["ADDED", "scripts/verify.sh"], rows)
        self.assertIn(["ADDED", "docs/reference/README.md"], rows)
        self.assertIn(["CHANGED", ".claude/settings.json"], rows)

    def test_mcp_md_create_count_and_work_order_step(self):
        text = (SKILL / "features/mcp.md").read_text()
        n = len(shipped_init_creates())
        self.assertIn(f"summary.create={n}", text)
        self.assertNotIn("summary.create=16", text)
        dispatch = text.index('"Call work_dispatch')
        self.assertIn("docs/work-orders/", text[:dispatch], "a work-order step comes before work_dispatch")
        self.assertIn("/supervisor-mesh:run", text, "and the /supervisor-mesh:run path is named")
        # WO-0063: root_outside is True only for a root under /tmp, TMPDIR or a scratchpad (mesh/view.py); the
        # recipe's root lies in the cache dir, so the expected value is False
        self.assertIn("worktrees.root_outside=False", text)
        self.assertNotIn("worktrees.root_outside=True", text)


# ---------------------------------------------------------------- Must 3e: auto-update-aware plugin-row oracle

ISO = ("run = m.Run.load(None)\nfor name, ok, detail in m.isolation_checks(run, sys.argv[1], 'doctor'):\n"
       "    print(('PASS' if ok else 'FAIL'), name, detail)\n")


class PluginRowOracle(unittest.TestCase):
    ROW = {"id": "skill-x@official", "scope": "user", "version": "1.0.0", "installedAt": "2026-01-01T00:00:00Z",
           "lastUpdated": "2026-01-01T00:00:00Z", "enabled": True,
           "installPath": "/c/plugins/cache/official/skill-x/1.0.0"}
    BUILTIN = {"id": "cc-plugin-sec-default@builtin", "scope": "user", "version": "1", "enabled": True,
               "installPath": "/c/builtin/sec"}

    def setup(self, rows=None) -> Env:
        e = Env(self.addCleanup)
        e.state["plugin_rows"] = rows or [dict(self.ROW), dict(self.BUILTIN)]
        e.save()
        ip = e.cfg / "plugins/installed_plugins.json"
        ip.write_text(json.dumps({"version": 2, "plugins": {"skill-x@official": [
            {"scope": "user", "installPath": self.ROW["installPath"], "version": "1.0.0", "gitCommitSha": "a" * 40,
             "installedAt": self.ROW["installedAt"], "lastUpdated": self.ROW["lastUpdated"]}]}}))
        e.make_run()
        return e

    def iso(self, e: Env) -> tuple[int, str]:
        r = e.py(ISO, f"t{os.urandom(3).hex()}")
        self.assertEqual(r.returncode, 0, out(r))
        return sum(1 for x in r.stdout.splitlines() if x.startswith("FAIL")), r.stdout

    def update(self, e: Env, **row) -> None:
        e.load()
        e.state["plugin_rows"][0].update(row)
        e.save()

    def auto_update(self, e: Env) -> None:
        self.update(e, version="1.1.0", lastUpdated="2026-11-26T01:46:59Z",
                    installPath="/c/plugins/cache/official/skill-x/1.1.0")
        ip = e.cfg / "plugins/installed_plugins.json"
        data = json.loads(ip.read_text())
        data["plugins"]["skill-x@official"][0].update(version="1.1.0", gitCommitSha="b" * 40,
                                                      lastUpdated="2026-11-26T01:46:59Z",
                                                      installPath="/c/plugins/cache/official/skill-x/1.1.0")
        ip.write_text(json.dumps(data))

    def test_auto_update_is_info(self):
        e = self.setup()
        self.auto_update(e)
        fails, text = self.iso(e)
        self.assertEqual(fails, 0, text)
        self.assertIn("auto-update", text)
        self.assertIn("skill-x@official", text)

    def test_other_changes_still_fail(self):
        cases = {"installedAt": {"installedAt": "2026-11-26T00:00:00Z"}, "enabled": {"enabled": False},
                 "scope": {"scope": "project"}, "unversioned path": {"installPath": "/elsewhere/skill-x/1.1.0",
                                                                     "version": "1.1.0"}}
        for name, change in cases.items():
            with self.subTest(name):
                e = self.setup()
                self.update(e, **change)
                fails, text = self.iso(e)
                self.assertGreater(fails, 0, text)

    def test_added_or_removed_rows_fail(self):
        e = self.setup()
        e.load()
        e.state["plugin_rows"].append({**self.ROW, "id": "new@official"})
        e.save()
        self.assertGreater(self.iso(e)[0], 0)
        e = self.setup()
        e.load()
        e.state["plugin_rows"] = [r for r in e.state["plugin_rows"] if r["id"] != "skill-x@official"]
        e.save()
        self.assertGreater(self.iso(e)[0], 0)

    def allow_file(self, e: Env, ids, expires="none") -> Path:
        p = e.home / ".config/supervisor-mesh-qa/isolation-allow.toml"
        p.parent.mkdir(parents=True, exist_ok=True)
        body = f'written_by = "operator"\nexpires = "{expires}"\n' + "".join(
            f'\n[[plugin_row_missing]]\nid = "{i}"\n' for i in ids)
        p.write_text(body)
        p.chmod(0o600)
        return p

    def drop_builtin(self, e: Env) -> None:
        e.load()
        e.state["plugin_rows"] = [r for r in e.state["plugin_rows"] if not r["id"].endswith("@builtin")]
        e.save()

    def test_builtin_row_missing_fails_unless_the_operator_allows_it(self):
        e = self.setup()
        self.drop_builtin(e)
        fails, text = self.iso(e)
        self.assertGreater(fails, 0, text)
        self.assertIn("cc-plugin-sec-default@builtin", text, "the missing row stays visible")
        p = self.allow_file(e, ["cc-plugin-sec-default@builtin"])
        before = p.read_bytes()
        fails, text = self.iso(e)
        self.assertEqual(fails, 0, text)
        self.assertIn("excused by the operator", text)
        self.assertIn("cc-plugin-sec-default@builtin", text, "still visible as an info line")
        self.assertEqual(p.read_bytes(), before, "smv never edits the operator's file")

    def test_operator_allow_is_narrow(self):
        e = self.setup()
        self.drop_builtin(e)
        self.allow_file(e, ["cc-plugin-sec-default@builtin"], expires="2020-01-01T00:00:00Z")
        self.assertGreater(self.iso(e)[0], 0, "an expired allow file excuses nothing")
        e = self.setup()
        e.load()
        e.state["plugin_rows"] = [r for r in e.state["plugin_rows"] if r["id"] != "skill-x@official"]
        e.save()
        self.allow_file(e, ["skill-x@official"])
        self.assertGreater(self.iso(e)[0], 0, "only a managed/builtin row can be excused")


# ---------------------------------------------------------------- Must 4: operator-written trust delegation

def trust_screen(path: str, yes: bool) -> str:
    return "\n".join(["", RULE, " Accessing workspace:", "", f" {path}", "",
                      " Quick safety check: Is this a project you created or one you trust?", "",
                      " Security guide", "", (" ❯ No, exit" if not yes else "   No, exit"),
                      ("   Yes, I trust this folder" if not yes else " ❯ Yes, I trust this folder"), "",
                      " Enter to confirm · Esc to cancel"])


class TrustDelegation(unittest.TestCase):
    def setup(self, shown: str | None = None) -> Env:
        e = Env(self.addCleanup)
        e.make_run()
        path = shown or os.path.realpath(e.proj)
        e.pane()["screens"].update(trust=trust_screen(path, False), yes=trust_screen(path, True))
        e.pane()["screen"] = "trust"
        e.pane()["on_key"] = {"Down": ["screen:yes"]}
        e.pane()["on_enter"] = ["screen:main"]
        e.save()
        return e

    def delegation(self, e: Env, paths, expires="none") -> Path:
        p = e.home / ".config/supervisor-mesh-qa/trust-delegation.toml"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f'written_by = "operator"\nexpires = "{expires}"\npaths = {json.dumps(paths)}\n')
        p.chmod(0o600)
        return p

    def wait(self, e: Env) -> subprocess.CompletedProcess:
        return e.smv("wait", "--ready", "--timeout", "8", "--poll", "0.2")

    def test_no_file_stops_as_before(self):
        e = self.setup()
        r = self.wait(e)
        self.assertEqual(r.returncode, 10, out(r))
        self.assertEqual(e.keys_sent(), [])
        self.assertFalse((e.home / ".config/supervisor-mesh-qa").exists(), "smv never creates the file")

    def test_matching_delegation_presses_yes_after_verifying(self):
        e = self.setup()
        p = self.delegation(e, [str(e.scratch) + "/*"])
        before, mtime = p.read_bytes(), p.stat().st_mtime_ns
        r = self.wait(e)
        self.assertEqual(r.returncode, 0, out(r))
        self.assertEqual(e.keys_sent(), [["Down"], ["Enter"]])
        presses = e.run_json()["trust_presses"]
        self.assertEqual(len(presses), 1)
        self.assertEqual(presses[0]["written_by"], "operator")
        self.assertIn("trust delegation", (e.run_root / "evidence/notes.md").read_text())
        log = (e.run_root / "evidence/sends.log").read_text()
        self.assertIn("KEY Down", log)
        self.assertIn("KEY Enter", log)
        self.assertEqual((p.read_bytes(), p.stat().st_mtime_ns), (before, mtime), "the file is only read")

    def test_non_matching_expired_or_loose_files_stop(self):
        for name, kw in (("other prefix", {"paths": ["/nowhere/*"]}),
                         ("expired", {"paths": ["/*"], "expires": "2020-01-01T00:00:00Z"})):
            with self.subTest(name):
                e = self.setup()
                self.delegation(e, **kw)
                r = self.wait(e)
                self.assertEqual(r.returncode, 10, out(r))
                self.assertEqual(e.keys_sent(), [])
        e = self.setup()
        self.delegation(e, ["/*"]).chmod(0o666)
        self.assertEqual(self.wait(e).returncode, 10, "a group/world-writable file is not the operator's word")

    def test_symlink_escape_stops(self):
        e = self.setup()
        outside = e.base / "outside"
        outside.mkdir()
        link = e.run_root / "link"  # inside the run dir and the delegated prefix, pointing outside both
        link.symlink_to(outside)
        e.pane()["screens"].update(trust=trust_screen(str(link), False), yes=trust_screen(str(link), True))
        e.save()
        self.delegation(e, [str(e.scratch) + "/*"])
        r = self.wait(e)
        self.assertEqual(r.returncode, 10, out(r))
        self.assertEqual(e.keys_sent(), [])

    def test_stop_capture_keeps_the_workspace_line_inside_the_run_dir(self):
        e = Env(self.addCleanup)
        e.env["HOME"] = str(e.base)  # the run dir lies under HOME, and the home dir's name is a local literal
        (e.lead / ".scrub-local").write_text(e.base.name + "\n")
        e.make_run()
        real = os.path.realpath(e.proj)
        e.pane()["screens"]["trust"] = trust_screen(real, False)
        e.pane()["screen"] = "trust"
        e.save()
        self.assertEqual(self.wait(e).returncode, 10)
        cap = "".join(p.read_text() for p in (e.run_root / "evidence/panes").glob("*stop-trust*"))
        self.assertIn("Accessing workspace:", cap)
        self.assertIn("~/scratch/" + e.run_root.name + "/proj", cap)
        self.assertNotIn(e.base.name, cap, "the literal itself never reaches the evidence")


# ---------------------------------------------------------------- Must 5a: mcp-calls spans every transcript

def mcp_records(tools, t0: int, tag: str) -> list[dict]:
    recs = []
    for n, tool in enumerate(tools):
        tid = f"toolu_{tag}{n}"
        recs.append({"type": "assistant", "timestamp": f"2099-01-01T00:{t0 + n:02d}:00.000Z", "message": {
            "content": [{"type": "tool_use", "id": tid, "name": PREFIX + tool, "input": {}}]}})
        recs.append({"type": "user", "timestamp": f"2099-01-01T00:{t0 + n:02d}:01.000Z", "message": {"content": [
            {"type": "tool_result", "tool_use_id": tid, "content": [{"type": "text", "text": json.dumps(
                {"ok": True, "note": f"SMV-MARKER-SPAN-{tag}"})}]}]}})
    return recs


class TranscriptSpan(unittest.TestCase):
    def test_all_tools_spans_a_clear(self):
        from harness import MESH_TOOLS
        e = Env(self.addCleanup)
        t1, t2 = e.base / "s1.jsonl", e.base / "s2.jsonl"
        t1.write_text("".join(json.dumps(r) + "\n" for r in mcp_records(MESH_TOOLS[:8], 0, "a")))
        pm = e.make_run(pm_transcript=t1)
        e.pane()["on_enter"] = ["submit"]
        e.save()
        self.assertEqual(e.smv("send", "--text", "/clear").returncode, 0)  # smv records the transcript it saw
        t2.write_text("".join(json.dumps(r) + "\n" for r in mcp_records(MESH_TOOLS[8:], 30, "b")))
        e.load()
        e.state["agents"][0]["status"]["sessionRef"]["claude"]["transcriptPath"] = str(t2)
        e.save()
        r = e.smv("mcp-calls", "--all-tools")
        self.assertEqual(r.returncode, 0, out(r))
        meta = json.loads((e.run_root / f"evidence/transcripts/{pm['metadata']['uid']}.meta.json").read_text())
        self.assertEqual(len({x.get("path") for x in meta["reads"] if x.get("path")}), 2, meta)
        hits = subprocess.run(["grep", "-rlF", "SMV-MARKER-SPAN", str(e.run_root / "evidence")],
                              capture_output=True, text=True)
        self.assertEqual(hits.stdout, "", "redaction rules hold for every transcript")


# ---------------------------------------------------------------- Must 5b: mesh_status extractor

class MeshStatusExtract(unittest.TestCase):
    def test_new_keys_with_uids_mapped(self):
        e = Env(self.addCleanup)
        t = e.base / "pm.jsonl"
        pm = e.make_run(pm_transcript=t)
        pm_uid = pm["metadata"]["uid"]
        qa = e.agent("qa", labels={"role": "qa"}, creator=pm_uid)
        e.load()
        e.state["agents"].append(qa)
        e.save()
        qa_uid = qa["metadata"]["uid"]
        status = {"ok": True, "initialized": True, "identity": {"kind": "pm", "role": "pm"}, "roles": ["pm", "qa"],
                  "leads": [{"role": "qa", "present": True, "uids": [qa_uid]}],
                  "pm": {"uid": pm_uid, "running": True},
                  "pm_session": {"context": "reset", "since_event": 13, "unused_events": 12},
                  "onboarding": {"stage": "roles", "next_hint": "onboarding.roles"},
                  "next": [{"id": "onboarding.roles", "text": f"resume uid:{pm_uid} then spawn",
                            "operator_only": True, "command": "/supervisor-mesh:spawn-roles"}],
                  "handoff": {"age_s": None, "warn": True}, "items": {"draft": ["SMV-MARKER-GOAL"]},
                  "worktrees": {"root": str(e.home / ".cache/supervisor-mesh/worktrees/proj-1a2b3c4d"),
                                "outside": [], "root_outside": False, "main_outside": True}}
        metrics = {"ok": True, "pm_context_resets": 1, "operator_interventions": 3}
        recs = []
        for n, (tool, body) in enumerate((("mesh_status", status), ("mesh_metrics", metrics))):
            recs.append({"type": "assistant", "timestamp": f"2099-01-01T00:0{n}:00.000Z", "message": {"content": [
                {"type": "tool_use", "id": f"toolu_{n}", "name": PREFIX + tool, "input": {}}]}})
            recs.append({"type": "user", "timestamp": f"2099-01-01T00:0{n}:01.000Z", "message": {"content": [
                {"type": "tool_result", "tool_use_id": f"toolu_{n}",
                 "content": [{"type": "text", "text": json.dumps(body)}]}]}})
        t.write_text("".join(json.dumps(r) + "\n" for r in recs))
        r = e.smv("mesh-status", "--label", "e1", "--expect", "onboarding.stage=roles",
                  "--expect", "next[0].operator_only=True", "--expect", "pm.uid=pm", "--expect", "leads[0].uids[0]=qa",
                  "--expect", "pm_session.context=reset", "--expect", "handoff.warn=True",
                  "--expect", "metrics.pm_context_resets=1", "--expect", "worktrees.root_outside=False",
                  "--expect", "worktrees.main_outside=True",
                  "--expect", "worktrees.root=~/.cache/supervisor-mesh/worktrees/proj-1a2b3c4d")
        self.assertEqual(r.returncode, 0, out(r))
        ext = (e.run_root / "evidence/state/ms-e1.json").read_text()
        for raw in (pm_uid, qa_uid, "SMV-MARKER-GOAL", str(e.home)):
            self.assertNotIn(raw, ext)
        self.assertIn('"unmapped": 0', ext)
        r = e.smv("mesh-status", "--label", "e2", "--expect", "onboarding.stage=done")
        self.assertEqual(r.returncode, 1, out(r))

    def test_unmapped_uid_fails(self):
        e = Env(self.addCleanup)
        t = e.base / "pm.jsonl"
        e.make_run(pm_transcript=t)
        body = {"ok": True, "pm": {"uid": uid("agent"), "running": False}, "next": [], "leads": []}
        t.write_text(json.dumps({"type": "assistant", "timestamp": "2099-01-01T00:00:00.000Z", "message": {
            "content": [{"type": "tool_use", "id": "toolu_x", "name": PREFIX + "mesh_status", "input": {}}]}}) + "\n"
            + json.dumps({"type": "user", "timestamp": "2099-01-01T00:00:01.000Z", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "toolu_x",
                 "content": [{"type": "text", "text": json.dumps(body)}]}]}}) + "\n")
        r = e.smv("mesh-status", "--label", "x")
        self.assertEqual(r.returncode, 1, out(r))
        self.assertIn("<UNMAPPED>", out(r))


# ---------------------------------------------------------------- Must 5c: IDENTICAL oracles allow the hook's writes

def mesh_doc(seq: int, ops: int, phase: str = "ready") -> dict:
    return {"schema_version": 2, "seq": seq, "next_id": 2, "last_operator_seq": seq, "legacy": {}, "event_uses": {},
            "proposals": {}, "operator_event_sha256": {str(n): "h" * 64 for n in range(1, ops + 1)},
            "event_proofs": {str(n): {"candidate": "c"} for n in range(1, ops + 1)},
            "items": {"WO-0001": {"id": "WO-0001", "phase": phase, "contract": {"version": 1}, "history": []}}}


class HookWrites(unittest.TestCase):
    def write(self, e: Env, ops: int, phase: str = "ready", refusals: int = 0) -> None:
        mesh = e.proj / ".mesh"
        mesh.mkdir(exist_ok=True)
        (mesh / "state.json").write_text(json.dumps(mesh_doc(ops, ops, phase)))
        (mesh / "events.jsonl").write_text("".join(json.dumps({"type": "operator", "id": f"ev-{n:06d}", "seq": n,
                                                               "agent_uid": e.run_json()["pm"]}) + "\n"
                                                   for n in range(1, ops + 1)))
        (mesh / "refusals.jsonl").write_text("".join(json.dumps({"subject": "work_new", "code": "x"}) + "\n"
                                                     for _ in range(refusals)))

    def snap(self, e: Env, label: str) -> None:
        self.assertEqual(e.smv("state-check", "--label", label).returncode, 0)
        self.assertEqual(e.smv("hash", "--label", label).returncode, 0)

    def base(self) -> Env:
        e = Env(self.addCleanup)
        e.make_run()
        (e.proj / "AGENTS.md").write_text("x\n")
        self.write(e, 2)
        self.snap(e, "a")
        return e

    def diff(self, e: Env, n: int) -> subprocess.CompletedProcess:
        return e.smv("hash-diff", "a", "b", "--hook-events", str(n), "--state-before", "a", "--state-after", "b")

    def test_exactly_the_hooks_writes_pass(self):
        e = self.base()
        self.write(e, 3)
        self.snap(e, "b")
        self.assertEqual(e.smv("hash-diff", "a", "b").returncode, 1, "the literal oracle stays DIFFERENT")
        r = self.diff(e, 1)
        self.assertEqual(r.returncode, 0, out(r))
        self.assertIn("ONLY HOOK WRITES", out(r))

    def test_anything_more_fails(self):
        cases = {"two events": dict(ops=4), "item changed": dict(ops=3, phase="draft"),
                 "refusal added": dict(ops=3, refusals=1)}
        for name, kw in cases.items():
            with self.subTest(name):
                e = self.base()
                self.write(e, **kw)
                self.snap(e, "b")
                self.assertEqual(self.diff(e, 1).returncode, 1, name)
        e = self.base()
        self.write(e, 3)
        (e.proj / "AGENTS.md").write_text("changed\n")
        self.snap(e, "b")
        self.assertEqual(self.diff(e, 1).returncode, 1, "another file changed")

    def test_state_extract_must_match_the_hash_lists(self):
        e = self.base()
        self.write(e, 3)
        self.assertEqual(e.smv("state-check", "--label", "b").returncode, 0)
        self.write(e, 4)  # the hash list is taken after a second event: the extract no longer describes it
        self.assertEqual(e.smv("hash", "--label", "b").returncode, 0)
        self.assertEqual(self.diff(e, 1).returncode, 1)


# ---------------------------------------------------------------- Must 5d: operator stand-in send

class StandIn(unittest.TestCase):
    def test_stand_in_is_recorded(self):
        e = Env(self.addCleanup)
        e.make_run()
        r = e.smv("send", "--text", "/supervisor-mesh:spawn-roles qa", "--operator-stand-in",
                  "spawn-roles is operator_only; smv types it for the operator")
        self.assertEqual(r.returncode, 0, out(r))
        self.assertIn("(operator stand-in)", (e.run_root / "evidence/sends.log").read_text())
        self.assertIn("operator stand-in", (e.run_root / "evidence/notes.md").read_text())
        rec = e.run_json()["stand_ins"]
        self.assertEqual(len(rec), 1)
        self.assertEqual(rec[0]["text"], "/supervisor-mesh:spawn-roles qa")
        r = e.smv("send", "--text", "hello", "--operator-stand-in", " ")
        self.assertEqual(r.returncode, 2, "a stand-in names its reason")


# ---------------------------------------------------------------- Must 5e: second PM pane, delete-pane, resume

class PaneHelpers(unittest.TestCase):
    def test_second_pm_pane_is_recorded_and_cleaned_up(self):
        e = Env(self.addCleanup)
        e.make_run()
        e.state["tmux"]["%8"] = {"screens": {"main": ready_screen()}, "screen": "main", "box": "", "on_enter": []}
        e.save()
        r = e.smv("pm-pane", "--name", "pm2", "--timeout", "20")
        self.assertEqual(r.returncode, 0, out(r))
        new = e.load()["created"][0]
        args = e.calls("projmux", "create", "claude")[0]
        self.assertIn("role=pm", args)
        self.assertTrue(any(x.startswith("smv-run=") for x in args))
        data = e.run_json()
        self.assertIn(new, data["created"]["agents"])
        self.assertEqual([x["uid"] for x in data["extra_pms"]], [new])
        e.smv("cleanup", "--dry-run")
        self.assertTrue(any(a[:3] == ["delete", "agent", f"uid:{new}"] for a in e.calls("projmux")))

    def session_world(self, holder: str | None) -> tuple[Env, str]:
        e = Env(self.addCleanup)
        pm = e.make_run()
        pm["status"]["sessionRef"]["claude"]["sessionId"] = UUID
        e.state["agents"][0] = pm
        if holder:
            other = e.agent("other", phase=holder)
            other["status"]["sessionRef"]["claude"]["sessionId"] = UUID
            e.state["agents"].append(other)
        e.state["tmux"]["%9"] = {"screens": {"main": ready_screen()}, "screen": "main", "box": "", "on_enter": []}
        e.save()
        return e, pm["metadata"]["uid"]

    def test_delete_pane_then_resume(self):
        e, pm = self.session_world(None)
        r = e.smv("resume", "--agent", "pm")
        self.assertEqual(r.returncode, 1, "a Running agent is never resumed: " + out(r))
        r = e.smv("delete-pane", "--agent", "pm")
        self.assertEqual(r.returncode, 0, out(r))
        self.assertTrue(any("--yes" in a for a in e.calls("projmux", "delete", "pane")))
        r = e.smv("resume", "--agent", "pm", "--timeout", "20")
        self.assertEqual(r.returncode, 0, out(r))
        self.assertEqual(e.load()["resumed"], [pm])
        steps = "".join(p.read_text() for p in (e.run_root / "evidence/steps").glob("*.txt"))
        self.assertNotIn(UUID, steps, "the session id never reaches a step file")

    def test_resume_refused_while_another_live_agent_holds_the_session(self):
        e, _ = self.session_world("Running")
        self.assertEqual(e.smv("delete-pane", "--agent", "pm").returncode, 0)
        r = e.smv("resume", "--agent", "pm")
        self.assertEqual(r.returncode, 1, out(r))
        self.assertIn("hold that session", out(r))
        self.assertEqual(e.calls("projmux", "agent", "resume"), [])

    def test_delete_pane_plan_naming_more_is_refused(self):
        e, _ = self.session_world(None)
        e.state["delete_pane_plan_extra"] = f"\n  cascade agent/x uid={uid('agent')}"
        e.save()
        r = e.smv("delete-pane", "--agent", "pm")
        self.assertNotEqual(r.returncode, 0, out(r))
        self.assertFalse(any("--yes" in a for a in e.calls("projmux", "delete", "pane")))


# ---------------------------------------------------------------- Must 5f / 5h: step redaction, git ls-tree

class StepRedaction(unittest.TestCase):
    def test_session_uuid_is_replaced_in_step_files(self):
        e = Env(self.addCleanup)
        e.make_run()
        (e.proj / "warn.txt").write_text(f"warning: session {UUID} is held\nplain\n")
        self.assertEqual(e.smv("cmd", "--label", "uuid", "--", "cat", "warn.txt").returncode, 0)
        steps = "".join(p.read_text() for p in (e.run_root / "evidence/steps").glob("*uuid*"))
        self.assertNotIn(UUID, steps)
        self.assertIn("warning: session <session-id> is held", steps)
        self.assertIn("plain", steps)

    def test_git_ls_tree_is_allowed(self):
        e = Env(self.addCleanup)
        e.make_run()
        r = e.smv("cmd", "--label", "ls-tree", "--cwd", "repo", "--", "git", "ls-tree", "-r", "--name-only", "HEAD")
        self.assertEqual(r.returncode, 0, out(r))
        self.assertIn("mesh/tools.py", out(r))
        self.assertEqual(e.smv("cmd", "--label", "x", "--", "git", "commit", "-m", "x").returncode, 2)


if __name__ == "__main__":
    unittest.main()
