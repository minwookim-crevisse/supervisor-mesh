"""WO-0063 (adopt1 PF-020): say where worktrees live, warn when one is in /tmp. Expected values come from the work order
decisions D1-D5 and the PM rulings a1 (Q1 layout, (a) the init row, (b) roots under /tmp), never from the code.

  D1  ONE function computes the durable root ${XDG_CACHE_HOME:-~/.cache}/supervisor-mesh/worktrees/<dir>-<8 hex>;
      mesh_init apply creates it (0700); the dry run lists it as ONE row marked outside the repo, outside the counts
  D2  ONE header line (mirrored in skills/dispatch/SKILL.md); the composed order names the absolute root,
      <root>/<item id>/wt and <root>/<item id>/patches/
  D3  mesh_status `worktrees: {root, outside, root_outside}` from ONE `git worktree list --porcelain`; a hint in
      `next`; a failing git (or no repo) gives null
  D4  the same rule in the lead invariant block, templates/AGENTS.md Cleanup rules and the dispatch skill
  D5  a closed item whose <root>/<item id>/wt is a registered worktree gets a cleanup reminder in `next`

Paths a test creates live in its own tempfile dir; the "/tmp" prefix mesh checks is patched to a test-made dir
(`git.TMP_DIRS`), so a test temp dir under the real /tmp is not flagged unless the test says so.
"""

import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _helpers import ROOT, invariant_block
from _mesh_fakes import projmux_host
from test_mesh_state import contract, item_in
from test_mesh_view import Project
from test_mesh_wire import skill_header

sys.path.insert(0, str(ROOT))
from mesh import dispatch, hints, tools  # noqa: E402
from mesh import git as mgit  # noqa: E402
from mesh.model import Phase, Scope  # noqa: E402

GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "init.defaultBranch=main"]


def git(root: Path, *args: str) -> None:
    subprocess.run([*GIT, "-C", str(root), *args], check=True, timeout=30, capture_output=True,
                   env={**os.environ, **GIT_ENV})  # fmt: skip


def leaf(root: Path) -> str:
    real = os.path.realpath(root)
    return f"{Path(real).name}-{hashlib.sha256(real.encode('utf-8')).hexdigest()[:8]}"


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.faketmp = self.tmp / "faketmp"  # stands in for /tmp
        self.faketmp.mkdir()
        patcher = mock.patch.object(mgit, "TMP_DIRS", (str(self.faketmp),))
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self._tmp.cleanup()


# ================================================================ D1: the durable root
class D1RootTests(Case):
    def test_the_exact_path_with_xdg_cache_home(self):
        root = self.tmp / "proj"
        root.mkdir()
        got = mgit.durable_root(root, {"XDG_CACHE_HOME": "/c/cache", "HOME": "/h"})
        self.assertEqual(got, Path("/c/cache/supervisor-mesh/worktrees") / leaf(root))
        self.assertRegex(got.name, r"^proj-[0-9a-f]{8}$")

    def test_the_exact_path_without_xdg_cache_home_is_under_home_cache(self):
        root = self.tmp / "proj"
        root.mkdir()
        want = Path("/h/.cache/supervisor-mesh/worktrees") / leaf(root)
        self.assertEqual(mgit.durable_root(root, {"HOME": "/h"}), want)
        self.assertEqual(mgit.durable_root(root, {"HOME": "/h", "XDG_CACHE_HOME": ""}), want)  # :- empty is unset
        self.assertEqual(mgit.durable_root(root, {"HOME": "/h", "XDG_CACHE_HOME": "rel"}), want)  # XDG: absolute only

    def test_the_hash_is_of_the_realpath_and_no_home_gives_none(self):
        root = self.tmp / "proj"
        root.mkdir()
        link = self.tmp / "link"
        link.symlink_to(root)
        self.assertEqual(mgit.durable_root(link, {"HOME": "/h"}), mgit.durable_root(root, {"HOME": "/h"}))
        self.assertIsNone(mgit.durable_root(root, {}))

    def test_the_display_form_names_no_absolute_path(self):
        root = self.tmp / "proj"
        root.mkdir()
        want = f"~/.cache/supervisor-mesh/worktrees/{leaf(root)}"
        self.assertEqual(mgit.durable_root_display(root, {"HOME": "/h"}), want)
        self.assertEqual(
            mgit.durable_root_display(root, {"HOME": "/h", "XDG_CACHE_HOME": "/c"}),
            f"$XDG_CACHE_HOME/supervisor-mesh/worktrees/{leaf(root)}",
        )


class D1InitTests(Case):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "proj"
        self.root.mkdir()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.wt_root = self.home / ".cache" / "supervisor-mesh" / "worktrees" / leaf(self.root)

    def call(self, args):
        from _mesh_fakes import Fakes, parse_caller

        env = Fakes(self.tmp / "fakes").env({"PATH": "/usr/bin:/bin", "HOME": str(self.home)})
        who = parse_caller("pm:pm-uid")
        ctx = tools.Context.for_project(
            self.root, env, clock=lambda: "2026-11-18T00:00:00Z", caller=lambda: who, host=projmux_host(env)
        )
        out = tools.call(ctx, "mesh_init", args)
        self.assertTrue(out.ok, out.data)
        return out.data

    def row(self, data):
        rows = [r for r in data["rows"] if r.get("outside")]
        self.assertEqual(len(rows), 1, data["rows"])
        return rows[0]

    def test_the_dry_run_lists_one_outside_row_creates_nothing_and_keeps_it_out_of_the_counts(self):
        data = self.call({"stack": "none"})
        row = self.row(data)
        self.assertEqual(
            row,
            {
                "action": "CREATE",
                "path": f"~/.cache/supervisor-mesh/worktrees/{leaf(self.root)}",
                "note": "outside the repo: the durable worktree root (mode 0700)",
                "outside": True,
            },
        )
        self.assertFalse((self.home / ".cache").exists())
        repo_creates = sum(1 for r in data["rows"] if r["action"] == "CREATE" and not r.get("outside"))
        self.assertEqual(data["summary"]["create"], repo_creates)
        self.assertNotIn(str(self.tmp), json.dumps(data))

    def test_apply_creates_it_with_mode_0700_and_the_plan_id_is_stable(self):
        plan = self.call({"stack": "none"})["plan_id"]
        self.assertEqual(plan, self.call({"stack": "none"})["plan_id"])
        applied = self.call({"stack": "none", "apply": True, "plan_id": plan})
        self.assertTrue(applied["applied"])
        self.assertTrue(self.wt_root.is_dir())
        self.assertEqual(stat.S_IMODE(self.wt_root.stat().st_mode), 0o700)
        self.assertEqual(self.row(self.call({"stack": "none"}))["action"], "SKIP")

    def test_an_existing_directory_is_fine(self):
        self.wt_root.mkdir(parents=True)
        self.wt_root.chmod(0o750)
        data = self.call({"stack": "none"})
        self.assertEqual((self.row(data)["action"], self.row(data)["note"]), ("SKIP", "exists"))
        applied = self.call({"stack": "none", "apply": True, "plan_id": data["plan_id"]})
        self.assertTrue(applied["applied"])
        self.assertEqual(stat.S_IMODE(self.wt_root.stat().st_mode), 0o750)  # never changed

    def test_init_without_a_worktree_root_lists_no_row(self):
        from mesh import init

        rows = init.mesh_init(self.root, tools.PLUGIN_ROOT, "none", False, None).rows  # no worktree_root passed
        self.assertFalse([r for r in rows if r.outside])


# ================================================================ D3 / D5: mesh_status `worktrees`
class StatusCase(Case):
    def setUp(self):
        super().setUp()
        self.p = Project(self.tmp)
        self.extra: dict[str, str] = {}
        base = self.p.env
        self.p.env = lambda pane="pane-pm-uid": {**base(pane), **self.extra}
        self.wt_root = self.p.home / ".cache" / "supervisor-mesh" / "worktrees" / leaf(self.p.root)

    def repo(self):
        git(self.p.root, "init", "-q")
        git(self.p.root, "commit", "-q", "--allow-empty", "-m", "base")

    def add_wt(self, path: Path) -> str:
        path.parent.mkdir(parents=True, exist_ok=True)
        git(self.p.root, "worktree", "add", "-q", "--detach", str(path), "HEAD")
        return os.path.realpath(path)

    def status(self) -> dict:
        out = tools.call(self.p.ctx(), "mesh_status", {})
        self.assertTrue(out.ok, out.data)
        return out.data

    def ids(self, d) -> list[str]:
        return [e["id"] for e in d["next"]]


MAIN_OUTSIDE_TEXT = (  # PM ruling a2 Q2, verbatim
    "this project's clone is under a temporary directory and a reboot can delete uncommitted work: clone or move it "
    "to a durable path"
)


class D3WorktreesTests(StatusCase):
    def test_a_clean_repo_gives_no_outside_and_no_hint_and_the_key_is_last(self):
        self.repo()
        d = self.status()
        self.assertEqual(list(d)[-2:], ["worktrees", "liveness"])  # D143 W3: liveness after it
        want = {"root": str(self.wt_root), "outside": [], "root_outside": False, "main_outside": False}
        self.assertEqual(d["worktrees"], want)
        self.assertFalse([i for i in self.ids(d) if i.startswith("worktrees.")])

    def test_a_worktree_under_tmp_is_flagged_with_a_move_hint(self):
        self.repo()
        path = self.add_wt(self.faketmp / "x" / "wt")
        d = self.status()
        self.assertEqual(d["worktrees"]["outside"], [path])
        (e,) = [e for e in d["next"] if e["id"] == "worktrees.outside"]
        self.assertFalse(e["operator_only"])
        self.assertIsNone(e["command"])
        for part in ("git worktree move", path, str(self.wt_root) + "/<item id>/wt"):
            self.assertIn(part, e["text"])

    def test_a_worktree_under_tmpdir_and_a_scratchpad_like_path_are_flagged(self):
        self.repo()
        envtmp = self.tmp / "envtmp"
        self.extra["TMPDIR"] = str(envtmp)
        a = self.add_wt(envtmp / "a")
        b = self.add_wt(self.tmp / "claude" / "s1" / "scratchpad" / "b")
        self.assertEqual(sorted(self.status()["worktrees"]["outside"]), sorted([a, b]))

    def test_a_worktree_under_the_durable_root_and_a_mesh_verify_worktree_are_not_flagged(self):
        self.repo()
        self.add_wt(self.wt_root / "WO-0001" / "wt")
        self.add_wt(self.faketmp / "mesh-wt-abc" / "wt")  # mesh's own disposable verify worktree (git.worktree)
        self.assertEqual(self.status()["worktrees"]["outside"], [])

    def test_a_main_worktree_under_tmp_sets_main_outside_and_one_clone_hint_never_a_move_hint(self):
        self.repo()
        with mock.patch.object(mgit, "TMP_DIRS", (str(self.p.root),)):  # only the clone itself is "under /tmp"
            d = self.status()
        self.assertEqual((d["worktrees"]["main_outside"], d["worktrees"]["outside"]), (True, []))
        (e,) = [e for e in d["next"] if e["id"] == "worktrees.main_outside"]
        self.assertEqual(e["text"], MAIN_OUTSIDE_TEXT)
        self.assertEqual((e["operator_only"], e["command"]), (False, None))
        self.assertNotIn("worktrees.outside", self.ids(d))

    def test_a_main_worktree_not_under_tmp_sets_no_main_outside_and_no_clone_hint(self):
        self.repo()
        path = self.add_wt(self.faketmp / "x")
        d = self.status()
        self.assertEqual((d["worktrees"]["main_outside"], d["worktrees"]["outside"]), (False, [path]))
        self.assertNotIn("worktrees.main_outside", self.ids(d))

    def test_a_root_under_tmp_is_flagged_even_with_no_worktree(self):
        self.repo()
        self.extra["XDG_CACHE_HOME"] = str(self.faketmp / "cache")
        d = self.status()
        root = self.faketmp / "cache" / "supervisor-mesh" / "worktrees" / leaf(self.p.root)
        want = {"root": str(root), "outside": [], "root_outside": True, "main_outside": False}
        self.assertEqual(d["worktrees"], want)
        (e,) = [e for e in d["next"] if e["id"] == "worktrees.root_outside"]
        self.assertIn(str(root), e["text"])
        self.assertFalse(e["operator_only"])

    def test_a_worktree_in_a_root_under_tmp_is_flagged_too(self):
        self.repo()
        self.extra["XDG_CACHE_HOME"] = str(self.faketmp / "cache")
        root = self.faketmp / "cache" / "supervisor-mesh" / "worktrees" / leaf(self.p.root)
        path = self.add_wt(root / "WO-0001" / "wt")
        self.assertEqual(self.status()["worktrees"]["outside"], [path])

    def test_not_a_repo_gives_null(self):
        d = self.status()
        self.assertIsNone(d["worktrees"])
        self.assertFalse([i for i in self.ids(d) if i.startswith("worktrees.")])

    def test_a_failing_git_gives_null_never_a_refusal(self):
        self.repo()
        fake = self.p.fakes.bin / "git"
        self.assertFalse(fake.exists())
        fake.write_text("#!/bin/sh\nexit 128\n")
        fake.chmod(0o755)
        self.assertIsNone(self.status()["worktrees"])

    def test_one_git_worktree_list_per_status(self):
        self.repo()
        calls = []
        real = mgit.runner.run

        def spy(argv, *a, **kw):
            calls.append(list(argv))
            return real(argv, *a, **kw)

        with mock.patch.object(mgit.runner, "run", spy):
            self.status()
        self.assertEqual(sum(1 for c in calls if c[1:3] == ["worktree", "list"]), 1)

    def test_the_next_order_main_outside_then_root_outside_then_outside(self):
        self.repo()
        self.extra["XDG_CACHE_HOME"] = str(self.p.root / "cache")  # the root under the clone, both "under /tmp"
        self.add_wt(self.p.root.parent / "y")
        with mock.patch.object(mgit, "TMP_DIRS", (str(self.p.root.parent),)):
            ids = self.ids(self.status())
        self.assertEqual(ids, ["onboarding.reference", "worktrees.main_outside", "worktrees.root_outside"])  # cut at 3

    def test_the_next_order_stage_then_root_outside_then_outside(self):
        self.repo()
        self.extra["XDG_CACHE_HOME"] = str(self.faketmp / "cache")
        self.add_wt(self.faketmp / "y")
        want = ["onboarding.reference", "worktrees.root_outside", "worktrees.outside"]
        self.assertEqual(self.ids(self.status()), want)

    def test_the_hints_are_in_the_catalogue(self):
        ids = [h.id for h in hints.catalogue()]
        for want in ("worktrees.main_outside", "worktrees.outside", "worktrees.root_outside", "worktrees.cleanup"):
            self.assertIn(want, ids)
        self.assertEqual(len(ids), len(set(ids)))


class D5CleanupTests(StatusCase):
    def test_a_closed_item_with_its_worktree_registered_gets_a_cleanup_reminder(self):
        self.repo()
        closed = (item_in(Phase.CLOSED, "WO-0001"), item_in(Phase.CLOSED, "WO-0002"))
        self.p.seed(*closed, item_in(Phase.RUNNING, "WO-0003"))
        path = self.add_wt(self.wt_root / "WO-0001" / "wt")
        self.add_wt(self.wt_root / "WO-0003" / "wt")  # not closed: no reminder
        d = self.status()
        cleanup = [e for e in d["next"] if e["id"] == "worktrees.cleanup"]
        self.assertEqual(len(cleanup), 1, d["next"])
        for part in ("WO-0001", f"git worktree remove {path}", "git worktree prune"):
            self.assertIn(part, cleanup[0]["text"])
        self.assertFalse(cleanup[0]["operator_only"])
        self.assertTrue((self.wt_root / "WO-0001" / "wt").is_dir())  # no automatic removal

    def test_nothing_for_a_closed_item_without_a_worktree(self):
        self.repo()
        self.p.seed(item_in(Phase.CLOSED, "WO-0001"))
        (self.wt_root / "WO-0001" / "wt").mkdir(parents=True)  # a directory, not a registered worktree
        self.assertNotIn("worktrees.cleanup", self.ids(self.status()))


# ================================================================ D2: the dispatch header
D2_LINE = (
    "Worktrees: yours goes at <durable root>/<item id>/wt and intermediate patches at <durable root>/<item id>/patches/"
    " (the durable root is named below), never under /tmp or a session scratchpad; at each GREEN slice of a long"
    " attempt, save git diff there as a patch."
)


class D2HeaderTests(unittest.TestCase):
    def test_one_new_header_line_mirrored_in_the_skill(self):
        self.assertIn(D2_LINE, dispatch.HEADER.split("\n"))
        self.assertEqual(dispatch.HEADER, skill_header())
        for unsafe in ("`", "$"):
            self.assertNotIn(unsafe, dispatch.HEADER)

    def test_the_composed_order_names_the_absolute_root_worktree_and_patches(self):
        item = item_in(Phase.READY, contract=contract(version=1))
        wt = Path("/c/cache/supervisor-mesh/worktrees/proj-0123abcd")
        text = dispatch.compose(item, Path("/work/proj"), "mesh-WO-0001-d1", wt)
        self.assertTrue(text.startswith(dispatch.HEADER + "\n\n"))
        self.assertIn(
            f"Durable root: {wt} (worktree {wt}/WO-0001/wt, patches {wt}/WO-0001/patches/)", text.split("\n")
        )
        self.assertNotIn("Durable root:", dispatch.compose(item, Path("/work/proj"), "mesh-WO-0001-d1"))

    @staticmethod
    def size(cache: str, project: str, path_len: int, root: str) -> int:
        wt = Path(cache) / "supervisor-mesh" / "worktrees" / (project + "-0123abcd")
        long = Scope(
            read_set=tuple(f"docs/read/{n}.md" for n in range(40)),
            report="docs/reports/" + "r" * path_len + ".md",
            work_order="docs/work-orders/" + "w" * path_len + ".md",
        )
        item = item_in(Phase.READY, "WO-9999", contract=contract(version=99, goal="g" * 3000, scope=long))
        return len(dispatch.compose(item, Path(root), "mesh-WO-9999-d99", wt).encode("utf-8"))

    def test_the_longest_realistic_order_stays_well_inside_max_message(self):
        # a 30-byte user name, a 40-byte project name, 80-byte work-order and report names: measured 2461 bytes
        home = "/home/" + "u" * 24
        realistic = self.size(home + "/.cache", "p" * 40, 80, home + "/projects/" + "p" * 40)
        self.assertLessEqual(realistic, dispatch.MAX_MESSAGE - 1536, realistic)  # >= 1.5 KB headroom
        # far past realistic (a 186-byte cache dir, 60-byte project name, 120-byte names): measured 3136 bytes
        extreme = self.size("/" + "/".join(["d" * 30] * 6), "p" * 60, 120, "/" + "/".join(["h" * 30] * 4))
        self.assertLessEqual(extreme, dispatch.MAX_MESSAGE, extreme)

    def test_work_dispatch_sends_the_root_line(self):
        from test_mesh_wire import WorkDispatchTests  # the dispatch fixture, used here as a helper only

        name = "test_dispatch_records_the_pending_send_then_sends_the_composed_order_after_the_commit"
        case = WorkDispatchTests(name)
        case.setUp()
        try:
            case.fakes.agent("be-uid", "backend", case.root)
            result = case.dispatch()
            self.assertTrue(result.ok, result.data)
            wt = case.home / ".cache" / "supervisor-mesh" / "worktrees" / leaf(case.root)
            self.assertIn(f"Durable root: {wt} (worktree {wt}/WO-0001/wt", json.dumps(case.sends()))
        finally:
            case.tearDown()


# ================================================================ D4: the rule in text
RULE = "the durable root"


class D4TextTests(unittest.TestCase):
    def test_every_lead_invariant_block_has_the_line_once(self):
        template = invariant_block((ROOT / "templates/agents/role-lead.md").read_text(encoding="utf-8"))
        lines = [ln for ln in template.splitlines() if "worktree" in ln.lower() and RULE in ln]
        self.assertEqual(len(lines), 1, lines)
        for part in ("intermediate patches", "/tmp", "session scratchpad", "dispatch header"):
            self.assertIn(part, lines[0])
        for p in sorted((ROOT / "agents").glob("role-lead-*.md")):
            self.assertEqual(invariant_block(p.read_text(encoding="utf-8")), template, p.name)

    def test_the_agents_template_cleanup_rules_and_restore_order(self):
        text = (ROOT / "templates/AGENTS.md").read_text(encoding="utf-8")
        cleanup = text.split("## Cleanup rules (GC)\n", 1)[1]
        lines = [ln for ln in cleanup.splitlines() if "worktree" in ln.lower() and RULE in ln]
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("${XDG_CACHE_HOME:-~/.cache}/supervisor-mesh/worktrees/", lines[0])
        self.assertIn("/tmp", lines[0])
        restore = text.split("## Restore order", 1)[1].split("\n## ", 1)[0]
        self.assertIn("docs/reference/", restore)

    def test_the_dispatch_skill_constraints_say_it(self):
        text = (ROOT / "skills/dispatch/SKILL.md").read_text(encoding="utf-8")
        hits = [ln for ln in text.splitlines() if "${XDG_CACHE_HOME:-~/.cache}/supervisor-mesh/worktrees/" in ln]
        self.assertEqual(len(hits), 1, hits)
        for part in ("worktrees and intermediate patches go under the durable root", "/tmp", "session scratchpad"):
            self.assertIn(part, hits[0])

    def test_no_absolute_home_path_in_the_edited_files(self):
        files = [ROOT / p for p in ("templates/AGENTS.md", "skills/dispatch/SKILL.md", "templates/agents/role-lead.md")]
        for p in [*files, *sorted((ROOT / "agents").glob("role-lead-*.md"))]:
            text = p.read_text(encoding="utf-8")
            self.assertNotIn("/home/", text, p.name)
            self.assertNotIn(str(Path.home()), text, p.name)


if __name__ == "__main__":
    unittest.main()
