"""WO-0045 (D135 step 2): new facts in the project view, one vertical slice at a time. Expected values come from the
design tables (docs/designs/project-view.md Q10/R1/R3, pm-coordination.md D137 T1, session-continuity.md D127 tests)
and from the fixture texts written here, never recomputed from the code under test.

  slice 3  the role list: ONE parser of `AGENTS.md` "Roles in this project", shown by `mesh_status` as `roles` and
           named by spawn-roles (no `[roles]` in config)
  slice 8  D137: every `leads` row gains `uids` (the live agents of that role, sorted; [] none; null projmux
           unavailable) and the view gains `pm: {uid, running}` from the pin and the same one agents answer (T1)
  slice 4  D127: `pm_session: {context, since_event, unused_events}`, read-only, from the per-candidate session hashes
           and projmux's live session of the pinned PM (asked only when that PM is Running, R3); `mesh_metrics`
           gains `pm_context_resets`; `.mesh/` never holds a raw session id (context rule: PM ruling fyi1)
  slice 1  D130: `onboarding: {stage, next_hint}`, the first unfinished stage of the table, from files and the R2 git
           fact (PM rulings Q1-Q4); init scaffolds docs/reference/README.md; `# stack: none` in .mesh/config.toml
  slice 2  `next`: at most 3 `{id, text, operator_only, command}` from the catalogue, first = do now (Q11, U2); ONE
           Part B sentence in the source tree; mesh_init and CLI init print catalogue text (U4)
  slice 5  D128: the "On a fresh session" routine in agents/pm-orchestrator.md; the D93 refusal reason kept on the
           pending action; the lead registration hint on a stall only for the readiness reason (Q5, U5)
  slice 6  A9: a pin on an OFFLINE PM agent (in the agents answer, phase not Running): the refusal and `next[0]` say
           resume first, re-pin second (Q7); a pin absent from the answer keeps today's text (rulings a3, a3-2)
  slice 7  D129: `handoff: {age_s, warn}`; warn only when context is reset and docs/handoff.md is missing or older
           than the since_event's time, or, with since_event null, than the latest event's time (Q6)
"""

import hashlib
import os
import re
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest import mock

from _helpers import ROOT
from _mesh_fakes import projmux_host
from test_mesh_security_wo0023 import Case as SecurityCase
from test_mesh_security_wo0023 import assistant
from test_mesh_state import contract, item_in
from test_mesh_view import Project

sys.path.insert(0, str(ROOT))
from mesh import git as mesh_git  # noqa: E402
from mesh import init, tools  # noqa: E402
from mesh.model import Config, EventUse, Phase  # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def project(self, **kw) -> Project:
        return Project(self.tmp, **kw)

    def status(self, p: Project, pane: str | None = "pane-pm-uid", **args) -> dict:
        out = tools.call(p.ctx(pane), "mesh_status", args)
        self.assertTrue(out.ok, out.data)
        return out.data


# ---------------------------------------------------------------- slice 3: the role list (Q10/R1)
TEMPLATE_SECTION = """# AGENTS
## Roles in this project  <!-- Part B: fill -->
- <role>: <what it owns · canonical docs · data boundary>

## Dispatch rules
- backend: not a role, this is the next section
"""

FILLED = """# AGENTS
intro
- early: a bullet before the heading is not a role

## Roles in this project  <!-- Part B: fill -->
- backend: owns `src/api/`; reads `docs/api.md`
- <role>: <what it owns · canonical docs · data boundary>
- qa: owns `tests/`
  - nested: an indented bullet is not a role line
- `<placeholder>`: a <...> token is never a role
- Not A Role: not a role name
- fe-2: frontend, second team
- qa: a duplicate counts once
text that is not a bullet
* star: only `- ` bullets count
-nospace: needs `- `

## Dispatch rules
- ship: after the next ## heading nothing counts
"""

ROLE_CASES = {  # name -> (AGENTS.md text or None for no file, the role list)
    "no file": (None, ()),
    "no section": ("# AGENTS\n## Dispatch rules\n- backend: x\n", ()),
    "template placeholder only": (TEMPLATE_SECTION, ()),
    "filled": (FILLED, ("backend", "qa", "fe-2")),
    "heading without comment, last section": ("## Roles in this project\n- ops: owns deploys\n", ("ops",)),
    "a ### subheading does not end it": ("## Roles in this project\n### leads\n- docs: d\n## Next\n", ("docs",)),
}


class RoleListTests(Case):
    def write(self, root: Path, text: str | None) -> Path:
        if text is not None:
            (root / "AGENTS.md").write_text(text, encoding="utf-8")
        return root

    def test_the_one_parser_over_the_fixture_texts(self):
        for name, (text, want) in ROLE_CASES.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(init.project_roles(self.write(Path(tmp), text)), want)

    def test_the_shipped_template_has_no_role_and_this_repo_has_three(self):
        self.assertEqual(init.project_roles(ROOT / "templates"), ())
        self.assertEqual(init.project_roles(ROOT), ("orchestrator", "qa", "ship"))

    def test_mesh_status_shows_the_roles_for_any_project(self):
        p = self.project()
        self.write(p.root, FILLED)
        p.seed(item_in(Phase.DRAFT))
        self.assertEqual(self.status(p)["roles"], ["backend", "qa", "fe-2"])

    def test_mesh_status_without_agents_md_or_init_shows_no_roles(self):
        p = self.project(initialized=False)
        self.assertEqual(self.status(p)["roles"], [])

    def test_the_heading_is_parsed_in_one_mesh_module_and_config_has_no_roles(self):
        hits = [f.name for f in sorted((ROOT / "mesh").glob("*.py")) if "Roles in this project" in f.read_text()]
        self.assertEqual(hits, ["init.py"])
        self.assertNotIn("roles", set(Config.__dataclass_fields__))

    def test_spawn_roles_takes_the_role_list_from_mesh_status(self):
        skill = (ROOT / "skills" / "spawn-roles" / "SKILL.md").read_text(encoding="utf-8")
        front, body = skill.split("\n---\n", 1)
        self.assertIn("mcp__plugin_supervisor-mesh_supervisor-mesh__mesh_status", front)
        step2 = body.split("2. ", 1)[1].split("\n3. ", 1)[0]
        self.assertIn("`mesh_status`", step2)
        self.assertIn("`roles`", step2)
        self.assertNotIn("Roles in this project", step2)  # the skill never parses AGENTS.md itself


# ---------------------------------------------------------------- the new keys, last and in this order (Q3)
OLD_KEYS = [
    "ok", "initialized", "identity", "items", "leads", "pending_actions", "companions", "launcher", "last_event",
    "overlaps", "stalls",
]  # fmt: skip
NEW_KEYS = ["roles", "pm", "pm_session", "onboarding", "next", "handoff", "worktrees", "liveness"]  # D143: last


class KeyOrderTests(Case):
    def test_existing_keys_keep_their_order_and_the_new_ones_follow(self):
        p = self.project()
        p.seed(item_in(Phase.DRAFT))
        self.assertEqual(list(self.status(p)), OLD_KEYS + NEW_KEYS)
        self.assertEqual(list(self.status(p, metrics=True)), OLD_KEYS + ["metrics"] + NEW_KEYS)
        p.fakes.set(exit={"projmux get agents -o": 1})
        self.assertEqual(list(self.status(p)), OLD_KEYS + ["projmux"] + NEW_KEYS)


# ---------------------------------------------------------------- slice 8: D137 lead uids and the PM pin (T1)
class LeadUidsTests(Case):
    def build(self, p: Project) -> None:
        p.seed(
            item_in(Phase.DRAFT, contract=contract(version=1, role="frontend")),  # 0 live agents
            item_in(Phase.DRAFT, item_id="WO-0002"),  # backend: 1 live agent
            item_in(Phase.RUNNING, item_id="WO-0003", contract=contract(version=1, role="qa")),  # 2 live agents
        )
        p.agent("be-uid", "backend")
        p.agent("qa-2", "qa")  # registered first: the row is sorted, not in projmux order
        p.agent("qa-1", "qa")
        p.agent("fe-stopped", "frontend", phase="Stopped")  # not Running: not live
        p.agent("fe-other", "frontend", cwd=p.tmp)  # another repo: not this project's agent

    def test_zero_one_and_two_live_agents_give_empty_one_and_two_uids(self):
        p = self.project()
        self.build(p)
        before = p.agents_asked()
        data = self.status(p)
        self.assertEqual(p.agents_asked() - before, 1)  # no new projmux call
        self.assertEqual(
            data["leads"],
            [
                {"role": "backend", "present": True, "uids": ["be-uid"]},
                {"role": "frontend", "present": False, "uids": []},
                {"role": "qa", "present": True, "uids": ["qa-1", "qa-2"]},
            ],
        )

    def test_projmux_unavailable_gives_null_uids(self):
        p = self.project()
        self.build(p)
        p.fakes.set(exit={"projmux get agents -o": 1})
        before = p.agents_asked()
        data = self.status(p)
        self.assertEqual(p.agents_asked() - before, 1)
        self.assertEqual(
            data["leads"],
            [
                {"role": "backend", "present": None, "uids": None},
                {"role": "frontend", "present": None, "uids": None},
                {"role": "qa", "present": None, "uids": None},
            ],
        )


class PmPinTests(Case):
    def pm_of(self, p: Project, pane: str | None = "pane-pm-uid") -> dict:
        before = p.agents_asked()
        data = self.status(p, pane)
        self.assertEqual(p.agents_asked() - before, 1)
        return data["pm"]

    def test_a_running_pinned_agent(self):
        p = self.project()
        p.seed(item_in(Phase.DRAFT))  # pins pm-uid (doc_of)
        self.assertEqual(self.pm_of(p), {"uid": "pm-uid", "running": True})

    def test_an_offline_pinned_agent(self):
        p = self.project(pm=False)
        p.agent("pm-uid", "pm", phase="Offline")
        p.agent("pm-2", "pm")
        p.seed(item_in(Phase.DRAFT))
        self.assertEqual(self.pm_of(p, "pane-pm-2"), {"uid": "pm-uid", "running": False})

    def test_a_pinned_agent_missing_from_the_agents_answer(self):
        p = self.project(pm=False)
        p.agent("pm-2", "pm")
        p.seed(item_in(Phase.DRAFT))
        self.assertEqual(self.pm_of(p, "pane-pm-2"), {"uid": "pm-uid", "running": False})

    def test_running_follows_the_phase_not_the_project_or_the_label(self):
        p = self.project(pm=False)
        p.agent("pm-uid", "pm", cwd=p.tmp)  # Running, but elsewhere: the pin names it, the phase answers
        p.seed(item_in(Phase.DRAFT))
        self.assertEqual(self.pm_of(p, None), {"uid": "pm-uid", "running": True})

    def test_projmux_unavailable_gives_null_running(self):
        p = self.project()
        p.seed(item_in(Phase.DRAFT))
        p.fakes.set(exit={"projmux get agents -o": 1})
        self.assertEqual(self.pm_of(p), {"uid": "pm-uid", "running": None})

    def test_no_pin_and_no_doc_give_null_uid_and_null_running(self):
        p = self.project()
        p.seed(item_in(Phase.DRAFT), pm_uid=None)
        self.assertEqual(self.pm_of(p), {"uid": None, "running": None})
        with tempfile.TemporaryDirectory() as tmp:
            q = Project(Path(tmp), initialized=False)
            self.assertEqual(self.pm_of(q), {"uid": None, "running": None})


# ---------------------------------------------------------------- slice 4: D127 PM session changes, read-only
def sha(session: str) -> str:
    return hashlib.sha256(session.encode("utf-8")).hexdigest()  # as mesh/cli.py stores a candidate (D123)


A, B, C = "sess-a", "sess-b", "sess-c"
# seq -> (session, proof status, cited by an event use): 1 cited and used, 2 never cited, 3 cited and failed,
# 4 and 5 never cited; the hashes change once (A -> B at seq 4)
LEDGER = {1: (A, "proven", True), 2: (A, "candidate", False), 3: (A, "failed", False), 4: (B, "candidate", False),
          5: (B, "candidate", False)}  # fmt: skip


def event_at(seq: int) -> str:
    """The recorded time of the fixture's event `seq`: 2026-11-18T00:0<seq>:00Z."""
    return f"2026-11-18T00:{seq:02d}:00Z"


def epoch(stamp: str) -> float:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


class PmSessionCase(Case):
    def handoff(self, p: Project, mtime: float | None) -> None:
        """docs/handoff.md with that mtime (None: no file)."""
        path = p.root / "docs" / "handoff.md"
        if mtime is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("waiting for: nothing\n", encoding="utf-8")
        os.utime(path, (mtime, mtime))

    def project_with(self, ledger: dict, live: str | None, **kw) -> Project:
        """The PM agent pinned and Running; the operator events of `ledger` recorded as candidates (seq order) with
        their proof status and uses; projmux reports `live` as the PM's Claude session (None: no session)."""
        p = self.project(**kw)
        p.seed(item_in(Phase.DRAFT))
        for seq, (session, _, _) in sorted(ledger.items()):
            if session is None:
                p.store.record_operator_event(f"prompt {seq}", event_at(seq), "pm-uid")  # in process: no candidate
            else:
                p.store.record_operator_event(f"prompt {seq}", event_at(seq), "pm-uid", candidate=sha(session))
        with p.store.locked() as txn:
            doc = txn.doc
            proofs = dict(doc.event_proofs)
            uses = dict(doc.event_uses)
            for seq, (session, status, cited) in ledger.items():
                if session is not None:
                    why = "transcript_mismatch" if status == "failed" else None
                    proofs[str(seq)] = replace(proofs[str(seq)], status=status, why=why)
                if cited:
                    uses[f"ev-{seq:06d}"] = EventUse(f"ev-{seq:06d}", "reply", "WO-0001", seq)
            txn.commit(replace(doc, event_proofs=proofs, event_uses=uses))
        if live is not None:
            p.fakes.claude_session("pm-uid", live, None)
        return p

    def session_of(self, p: Project, pane: str | None = "pane-pm-uid") -> tuple[dict, int]:
        before = len(p.fakes.calls("projmux", "describe", "agent"))
        data = self.status(p, pane)
        return data["pm_session"], len(p.fakes.calls("projmux", "describe", "agent")) - before


class PmSessionTests(PmSessionCase):
    def test_candidates_under_two_session_hashes_give_reset_since_the_change(self):
        got, asked = self.session_of(self.project_with(LEDGER, B))
        self.assertEqual(got, {"context": "reset", "since_event": 4, "unused_events": 1})
        self.assertEqual(asked, 1)

    def test_a_new_live_session_with_no_event_yet_gives_reset(self):
        got, _ = self.session_of(self.project_with(LEDGER, C))
        self.assertEqual(got, {"context": "reset", "since_event": None, "unused_events": 3})

    def test_back_on_an_older_session_after_a_change_is_still_reset(self):
        got, _ = self.session_of(self.project_with(LEDGER, A))
        self.assertEqual(got, {"context": "reset", "since_event": None, "unused_events": 2})

    def test_the_same_hash_throughout_gives_same(self):
        ledger = {1: (A, "proven", True), 2: (A, "candidate", False)}
        got, _ = self.session_of(self.project_with(ledger, A))
        self.assertEqual(got, {"context": "same", "since_event": 1, "unused_events": 0})

    def test_no_recorded_session_yet_gives_same_with_no_event(self):
        got, asked = self.session_of(self.project_with({}, A))
        self.assertEqual(got, {"context": "same", "since_event": None, "unused_events": 0})
        self.assertEqual(asked, 1)

    def test_events_recorded_in_process_have_no_hash_and_are_skipped(self):
        ledger = {1: (A, "candidate", False), 2: (None, None, False), 3: (B, "candidate", False)}
        got, _ = self.session_of(self.project_with(ledger, B))
        self.assertEqual(got, {"context": "reset", "since_event": 3, "unused_events": 1})


class PmSessionRulingTests(PmSessionCase):
    """PM ruling fyi1 (replaces the first D127 rule): one test per row, and both sides of the handoff boundary."""

    def test_row_3_live_differs_from_the_latest_event_is_reset_with_no_since(self):
        for live in (C, A):  # a new session with no prompt yet; back on an older session before any prompt
            with self.subTest(live), tempfile.TemporaryDirectory() as tmp:
                self.tmp = Path(tmp)
                p = self.project_with(LEDGER, live)
                self.handoff(p, epoch(event_at(9)))  # a fresh handoff changes nothing in row 3
                got, _ = self.session_of(p)
                self.assertEqual((got["context"], got["since_event"]), ("reset", None))

    def test_row_4_a_trailing_run_over_every_event_is_same(self):
        got, _ = self.session_of(self.project_with({1: (A, "proven", True), 2: (A, "candidate", False)}, A))
        self.assertEqual(got, {"context": "same", "since_event": 1, "unused_events": 0})

    def test_row_4_after_a_change_the_handoff_mtime_decides(self):
        since_at = epoch(event_at(4))  # LEDGER, live B: the trailing run starts at seq 4
        cases = {"missing": (None, "reset"), "older": (since_at - 1, "reset"), "equal": (since_at, "same"),
                 "newer": (since_at + 60, "same")}  # fmt: skip
        for name, (mtime, want) in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                self.tmp = Path(tmp)
                p = self.project_with(LEDGER, B)
                self.handoff(p, mtime)
                got, _ = self.session_of(p)
                self.assertEqual(got, {"context": want, "since_event": 4, "unused_events": 1})

    def test_e2_clear_then_resume_back_before_a_prompt(self):
        ledger = {1: (A, "proven", True), 2: (A, "candidate", False)}
        p = self.project_with(ledger, B)  # /clear: a new session, no prompt in it yet
        self.assertEqual(self.session_of(p)[0]["context"], "reset")
        p.fakes.claude_session("pm-uid", A, None)  # resumed back
        self.assertEqual(self.session_of(p)[0], {"context": "same", "since_event": 1, "unused_events": 0})


class PmSessionUnknownTests(PmSessionCase):
    """R3: `claude_session` is asked only when a pinned PM exists and is Running in the one agents answer; a failure
    gives `unknown` (never a refusal). Without a live hash nothing is `since`; `unused_events` counts the never-cited
    candidates under hashes older than the latest recorded one."""

    UNKNOWN = {"context": "unknown", "since_event": None, "unused_events": 1}  # LEDGER: seq 2 (A); B is the latest

    def test_describe_agent_failing_gives_unknown_and_mesh_status_still_answers(self):
        p = self.project_with(LEDGER, B)
        p.fakes.set(exit={"projmux describe agent uid:pm-uid": 1})
        got, asked = self.session_of(p)
        self.assertEqual((got, asked), (self.UNKNOWN, 1))

    def test_no_session_reported_gives_unknown(self):
        got, asked = self.session_of(self.project_with(LEDGER, None))
        self.assertEqual((got, asked), (self.UNKNOWN, 1))

    def test_no_pin_asks_nothing(self):
        p = self.project_with(LEDGER, B)
        with p.store.locked() as txn:
            txn.commit(replace(txn.doc, pm_uid=None))
        self.assertEqual(self.session_of(p), (self.UNKNOWN, 0))

    def test_a_pinned_pm_that_is_not_running_asks_nothing(self):
        p = self.project_with(LEDGER, B, pm=False)
        p.agent("pm-uid", "pm", phase="Offline")
        self.assertEqual(self.session_of(p, None), (self.UNKNOWN, 0))

    def test_a_pinned_pm_missing_from_the_agents_answer_asks_nothing(self):
        p = self.project_with(LEDGER, B, pm=False)
        self.assertEqual(self.session_of(p, None), (self.UNKNOWN, 0))

    def test_projmux_unavailable_asks_nothing(self):
        p = self.project_with(LEDGER, B)
        p.fakes.set(exit={"projmux get agents -o": 1})
        self.assertEqual(self.session_of(p), (self.UNKNOWN, 0))

    def test_not_initialized_asks_nothing(self):
        p = self.project(initialized=False)
        self.assertEqual(self.session_of(p), ({"context": "unknown", "since_event": None, "unused_events": 0}, 0))

    def test_mesh_status_writes_nothing(self):
        p = self.project_with(LEDGER, C)
        before = {f.name: f.read_bytes() for f in (p.root / ".mesh").iterdir() if f.is_file()}
        self.status(p)
        after = {f.name: f.read_bytes() for f in (p.root / ".mesh").iterdir() if f.is_file()}
        self.assertEqual(after, before)


class PmContextResetsTests(PmSessionCase):
    CASES = {  # name -> (ledger sessions in seq order, pm_context_resets)
        "no event": ((), 0),
        "one session": ((A, A, A), 0),
        "one change": ((A, A, A, B, B), 1),
        "back and forth": ((A, B, A), 2),
        "in-process events are skipped": ((A, None, A, B), 1),
    }

    def test_mesh_metrics_counts_the_session_hash_changes_in_event_order(self):
        for name, (sessions, want) in self.CASES.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                self.tmp = Path(tmp)
                ledger = {i: (s, "candidate", False) for i, s in enumerate(sessions, start=1)}
                p = self.project_with(ledger, None)
                out = tools.call(p.ctx(), "mesh_metrics", {})
                self.assertTrue(out.ok, out.data)
                self.assertEqual(out.data["pm_context_resets"], want)


class NoRawSessionIdTests(SecurityCase):
    """The production path: the hook (a child process) records candidates under two live sessions, `mesh_status`
    (a child process) reads them; no file under `.mesh/` holds either raw session id."""

    FIRST, SECOND = "raw-session-1f2e3d4c", "raw-session-9a8b7c6d"

    def say(self, session, text):
        path = self.transcript(session, assistant("hello", f"a-{text}"))
        self.live_session("pm-uid", session)
        self.hook("pane-pm", text, session=session, transcript=path)

    def test_mesh_dir_holds_hashes_only(self):
        self.fakes.agent("pm-uid", "pm", self.root, pane="pane-pm")
        self.pin()
        self.say(self.FIRST, "one")
        self.say(self.FIRST, "two")
        self.say(self.SECOND, "three")
        self.assertEqual(self.hook_errors(), [])
        self.assertEqual(self.tool("pane-pm", "mesh_status")["pm_session"],
                         {"context": "reset", "since_event": 3, "unused_events": 2})  # fmt: skip
        self.assertEqual(self.tool("pane-pm", "mesh_metrics")["pm_context_resets"], 1)
        files = [f for f in (self.root / ".mesh").rglob("*") if f.is_file()]
        self.assertTrue(files)
        for f in files:
            raw = f.read_bytes()
            for session in (self.FIRST, self.SECOND):
                self.assertNotIn(session.encode(), raw, f.name)
        self.assertIn(sha(self.SECOND).encode(), (self.root / ".mesh" / "state.json").read_bytes())


# ---------------------------------------------------------------- slice 1: D130 onboarding stages
STAGES = ("scaffold", "reference", "understand", "stack", "part_b", "roles", "first_commit", "first_goal", "done")
FILLED_AGENTS = "# Demo project\n\n## Roles in this project\n- backend: owns src/\n\n## Dispatch rules\n- none\n"
CHECKED = "# Part B\n- [x] **Project name** -> AGENTS.md\n- [x] **Role list** -> AGENTS.md\n"
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "init.defaultBranch=main"]


def put(root: Path, rel: str, text: str = "x\n") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def git(root: Path, *args: str) -> None:
    subprocess.run([*GIT, *args], cwd=root, check=True, capture_output=True)


def done_upto(p: Project, n: int) -> None:
    """The project tree with stages 1..n of the D130 table done (stage 1 is `.mesh/state.json`: the fixture's)."""
    root = p.root
    steps = [
        lambda: None,  # 1 scaffold: Project(initialized=True)
        lambda: put(root, "docs/reference/notes.md"),  # 2 a file besides README.md (Q2)
        lambda: put(root, "docs/reference/SUMMARY.md"),  # 3 the PM summary
        lambda: put(root, "pyproject.toml", "[project]\nname = 'demo'\n"),  # 4 a stack manifest (Q3)
        lambda: (put(root, "docs/harness/part-b-checklist.md", CHECKED), put(root, "AGENTS.md", FILLED_AGENTS)),  # 5
        lambda: p.agent("be-uid", "backend"),  # 6 a live lead for every listed role (Q4)
        lambda: (git(root, "init", "-q"), git(root, "add", "AGENTS.md", ".mesh/state.json"),
                 git(root, "commit", "-qm", "harness")),  # 7 (R2)  # fmt: skip
        lambda: p.seed(item_in(Phase.DRAFT)),  # 8 a work item
    ]
    put(root, "docs/reference/README.md")
    put(root, "docs/harness/part-b-checklist.md", "# Part B\n- [ ] **Project name** -> AGENTS.md\n")
    put(root, "AGENTS.md", "# <PROJECT NAME>\n\n## Roles in this project  <!-- Part B: fill -->\n- <role>: x\n")
    for step in steps[:n]:
        step()


class OnboardingStageTests(Case):
    def stage(self, p: Project) -> dict:
        return self.status(p)["onboarding"]

    def test_uninitialized_is_scaffold(self):
        got = self.stage(self.project(initialized=False))
        self.assertEqual(got["stage"], "scaffold")
        self.assertIn("/supervisor-mesh:init", got["next_hint"])

    def test_both_sides_of_every_stage_boundary(self):
        for n in range(1, 9):
            with self.subTest(done=n), tempfile.TemporaryDirectory() as tmp:
                p = Project(Path(tmp), initialized=n > 1)  # stage 1 not done: no .mesh/state.json
                done_upto(p, n - 1)
                self.assertEqual(self.stage(p)["stage"], STAGES[n - 1], "stage n not done yet")
            with self.subTest(done=n, side="after"), tempfile.TemporaryDirectory() as tmp:
                p = Project(Path(tmp))
                done_upto(p, n)
                self.assertEqual(self.stage(p)["stage"], STAGES[n], "stage n done")
        with tempfile.TemporaryDirectory() as tmp:
            p = Project(Path(tmp))
            done_upto(p, 8)
            self.assertEqual(self.stage(p), {"stage": "done", "next_hint": None})

    def at(self, n: int) -> Project:
        p = self.project()
        done_upto(p, n)
        return p

    def test_reference_readme_alone_is_not_done(self):
        self.assertEqual(self.stage(self.at(1))["stage"], "reference")

    def test_stack_by_package_json_or_the_exact_none_line(self):
        for name, rel, text, want in (
            ("package.json", "package.json", "{}\n", "part_b"),
            ("stack none", ".mesh/config.toml", 'operator_channel = "terminal"\n# stack: none\n', "part_b"),
            ("another comment", ".mesh/config.toml", "#stack: none\n# stack: none, maybe\n", "stack"),
            ("no manifest, no line", ".mesh/config.toml", 'operator_channel = "terminal"\n', "stack"),
        ):
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                p = Project(Path(tmp))
                done_upto(p, 3)
                put(p.root, rel, text)
                self.assertEqual(self.stage(p)["stage"], want)

    def test_part_b_names_the_first_unchecked_item_then_the_first_blank(self):
        p = self.at(4)
        put(p.root, "docs/harness/part-b-checklist.md", "- [x] a\n- [ ] **Ship role** -> AGENTS.md\n- [ ] later\n")
        got = self.stage(p)
        self.assertEqual(got["stage"], "part_b")
        self.assertIn("**Ship role** -> AGENTS.md", got["next_hint"])
        self.assertNotIn("later", got["next_hint"])
        put(p.root, "docs/harness/part-b-checklist.md", CHECKED)
        put(p.root, "AGENTS.md", "# Demo <!-- a comment is no blank -->\n## Data anchor\n- <the store id>\n- <b>\n")
        got = self.stage(p)
        self.assertEqual(got["stage"], "part_b")
        self.assertIn("<the store id>", got["next_hint"])
        self.assertNotIn("<b>", got["next_hint"])

    def test_part_b_without_the_checklist_is_not_done(self):
        p = self.at(5)
        (p.root / "docs/harness/part-b-checklist.md").unlink()
        self.assertEqual(self.stage(p)["stage"], "part_b")

    def test_roles_need_a_live_lead_for_every_listed_role(self):
        p = self.at(5)
        put(p.root, "AGENTS.md", FILLED_AGENTS.replace("- backend: owns src/", "- backend: a\n- qa: b"))
        p.agent("be-uid", "backend")
        got = self.stage(p)
        self.assertEqual(got["stage"], "roles")
        self.assertIn("qa", got["next_hint"])
        self.assertIn("/supervisor-mesh:spawn-roles", got["next_hint"])
        p.agent("qa-uid", "qa")
        self.assertEqual(self.stage(p)["stage"], "first_commit")
        p.fakes.set(exit={"projmux get agents -o": 1})
        self.assertEqual(self.stage(p)["stage"], "roles")  # unknown is not done

    def test_an_empty_role_list_is_not_done(self):
        p = self.at(5)
        put(p.root, "AGENTS.md", "# Demo\n## Roles in this project\n\n## Dispatch rules\n")
        self.assertEqual(self.stage(p)["stage"], "roles")

    def test_first_commit_needs_both_files_in_head(self):
        p = self.at(6)
        git(p.root, "init", "-q")
        self.assertEqual(self.stage(p)["stage"], "first_commit")  # a repo with no commit
        git(p.root, "add", "AGENTS.md")
        git(p.root, "commit", "-qm", "agents only")
        self.assertEqual(self.stage(p)["stage"], "first_commit")
        git(p.root, "add", ".mesh/state.json")
        self.assertEqual(self.stage(p)["stage"], "first_commit")  # staged is not committed
        git(p.root, "commit", "-qm", "state")
        self.assertEqual(self.stage(p)["stage"], "first_goal")

    def test_the_first_goal_hint_is_the_run_command(self):
        got = self.stage(self.at(7))
        self.assertEqual(got["stage"], "first_goal")
        self.assertIn("/supervisor-mesh:run", got["next_hint"])


class InitScaffoldTests(Case):
    def test_init_scaffolds_docs_reference_readme_from_the_template(self):
        root = self.tmp / "proj"
        root.mkdir()
        result = init.scaffold(root, "none", dry_run=False)
        self.assertIn(("CREATE", "docs/reference/README.md"), [(r.action, r.path) for r in result.rows])
        self.assertEqual(
            (root / "docs/reference/README.md").read_text(encoding="utf-8"),
            (ROOT / "templates/docs/reference/README.md").read_text(encoding="utf-8"),
        )

    def test_mesh_init_writes_the_stack_none_line_only_for_an_explicit_none(self):
        for stack, want in (("none", True), ("python", False), ("ts", False)):
            with self.subTest(stack), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                plan = init.mesh_init(root, tools.PLUGIN_ROOT, stack, False, None).plan_id
                init.mesh_init(root, tools.PLUGIN_ROOT, stack, True, plan)
                lines = (root / ".mesh/config.toml").read_text(encoding="utf-8").splitlines()
                self.assertEqual("# stack: none" in lines, want)


class OnboardingTextTests(unittest.TestCase):
    def test_init_skill_preflight_resume_and_next_step(self):
        skill = (ROOT / "skills/init/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("/reload-plugins", skill)
        self.assertRegex(skill, r"(?s)initialized.{0,200}resume.{0,200}first unfinished stage")
        self.assertRegex(skill, r"writes nothing until")
        step7 = skill.split("7. **Next step.**", 1)[1].split("\n## ", 1)[0]
        self.assertIn("/supervisor-mesh:run", step7)
        self.assertIn("docs/reference/", step7)
        self.assertNotIn("dispatch", step7)

    def test_the_cli_next_line_names_reference_and_run_not_dispatch(self):
        from mesh import hints

        self.assertIn("/supervisor-mesh:run", hints.CLI_NEXT)
        self.assertIn("docs/reference/", hints.CLI_NEXT)
        self.assertNotIn("dispatch", hints.CLI_NEXT)


# ---------------------------------------------------------------- slice 2: `next` and the catalogue
class NextTests(Case):
    def next_of(self, p: Project, pane: str | None = "pane-pm-uid") -> list:
        return self.status(p, pane)["next"]

    def test_entries_have_the_q11_shape_and_at_most_three(self):
        p = self.project()
        done_upto(p, 7)
        p.seed(item_in(Phase.RUNNING, contract=contract(version=1, role="qa")))  # a stall: qa has no live lead
        nxt = self.next_of(p)
        self.assertLessEqual(len(nxt), 3)
        self.assertTrue(nxt)
        for entry in nxt:
            self.assertEqual(list(entry), ["id", "text", "operator_only", "command"])

    def test_the_first_entry_is_the_onboarding_stage_while_setup_is_open(self):
        p = self.project(initialized=False)
        first = self.next_of(p)[0]
        self.assertEqual(first["id"], "onboarding.scaffold")
        self.assertEqual((first["operator_only"], first["command"]), (True, "/supervisor-mesh:init"))
        self.assertEqual(first["text"], self.status(p)["onboarding"]["next_hint"])

    def test_stalls_follow_the_stage_and_a_finished_setup_shows_only_stalls(self):
        p = self.project()
        self.enterContext(mock.patch.object(mesh_git, "TMP_DIRS", ()))  # WO-0063 a2 Q1: a temp repo is not flagged
        done_upto(p, 8)
        self.assertEqual(self.next_of(p), [])
        p.seed(item_in(Phase.RUNNING, item_id="WO-0002", contract=contract(version=1, role="qa")))
        (entry,) = self.next_of(p)
        self.assertEqual(entry["id"], "stall.lead_absent")
        self.assertIn("WO-0002", entry["text"])

    def test_catalogue_ids_are_unique_and_operator_only_hints_name_a_slash_command(self):
        from mesh import hints

        catalogue = hints.catalogue()
        ids = [h.id for h in catalogue]
        self.assertEqual(len(ids), len(set(ids)))
        for h in catalogue:
            if h.operator_only:
                self.assertTrue(h.command and h.command.startswith("/"), h.id)
            else:
                self.assertIsNone(h.command, h.id)


class PartBSentenceTests(Case):
    def test_the_part_b_sentence_occurs_once_in_the_shipped_tree(self):
        from mesh import hints

        hits = []
        for top in ("mesh", "skills", "agents", "templates"):
            for f in sorted((ROOT / top).rglob("*")):
                if f.is_file() and f.suffix in (".py", ".md", ".sh", ".toml", ".json", ".yml", ".cjs"):
                    hits += [str(f.relative_to(ROOT))] * f.read_text(encoding="utf-8").count(hints.PART_B)
        self.assertEqual(hits, ["mesh/hints.py"])
        for old in ("(Part B — never invent these)", "(Part B: ask the operator, never invent values)"):
            for top in ("mesh", "skills", "agents", "templates"):
                for f in (ROOT / top).rglob("*.py"):
                    self.assertNotIn(old, f.read_text(encoding="utf-8"), f)

    def test_cli_init_prints_the_catalogue_line_with_its_prefix(self):
        from mesh import hints

        root = self.tmp / "proj"
        root.mkdir()
        text = init.render_text(init.scaffold(root, "none", dry_run=True))
        self.assertIn("\n# " + hints.CLI_NEXT + "\n", text)
        self.assertIn(hints.PART_B, hints.CLI_NEXT)

    def test_mesh_init_next_carries_the_same_sentence(self):
        from mesh import hints

        p = self.project(initialized=False)
        env = p.env()
        ctx = tools.Context.for_project(p.root, env, clock=lambda: "2026-11-18T01:00:00Z", host=projmux_host(env))
        plan = tools.call(ctx, "mesh_init", {"stack": "none"}).data["plan_id"]
        out = tools.call(ctx, "mesh_init", {"stack": "none", "apply": True, "plan_id": plan})
        self.assertTrue(out.ok, out.data)
        self.assertIn(hints.PART_B, out.data["next"])


# ---------------------------------------------------------------- slice 5: D128
class FreshSessionRoutineTests(unittest.TestCase):
    def section(self) -> str:
        text = (ROOT / "agents/pm-orchestrator.md").read_text(encoding="utf-8")
        self.assertIn("\n## On a fresh session\n", text)
        return text.split("\n## On a fresh session\n", 1)[1].split("\n## ", 1)[0]

    def test_the_five_steps_in_order(self):
        sec = self.section()
        steps = [line for line in sec.splitlines() if re.match(r"\d\. ", line)]
        self.assertEqual([s[:2] for s in steps], ["1.", "2.", "3.", "4.", "5."])
        for n, must in enumerate(("decision log", "`mesh_status`", "`docs/handoff.md`", "pending action", "Slack")):
            self.assertIn(must, steps[n], n + 1)
        self.assertIn("docs/reference/", sec)  # the PM restore order reads the background docs (D130)

    def test_it_names_exactly_the_slack_command_and_no_configurable_watcher(self):
        sec = self.section()
        self.assertEqual(re.findall(r"python3 [^`]*", sec), ["python3 scripts/slack/slack_bridge.py watch"])
        for banned in ("config.toml", "[watchers]", "watcher list", "any watcher"):
            self.assertNotIn(banned, sec)


READINESS = "registration-readiness-lease-timeout"  # fullmatches projmux._TRANSIENT[0]


class LeadRegistrationHintTests(Case):
    def build(self, reasons: list, *, window: str | None = "win-1") -> Project:
        p = self.project()
        p.seed(item_in(Phase.READY, contract=contract(version=1)))
        p.agent("be-uid", "backend")
        if window:
            st = p.fakes.load()
            a = next(x for x in st["agents"] if x["metadata"]["uid"] == "be-uid")
            a["metadata"]["ownerRef"] = {"kind": "Window", "uid": window}
            p.fakes.save()
        p.store.config_path.write_text("[dispatch]\nretry = 1\nbackoff_s = 0\n")
        put(p.root, "docs/work-orders/WO-0001.md", "# WO-0001\n")
        p.fakes.set(send_plan=[[1, r] for r in reasons])
        out = tools.call(p.ctx(), "work_dispatch", {"item_id": "WO-0001"})
        self.assertTrue(out.ok, out.data)
        return p

    def stall(self, p: Project) -> dict:
        (row,) = self.status(p)["stalls"]
        self.assertEqual((row["kind"], row["item_id"]), ("dispatch_unsent", "WO-0001"))
        return row

    def test_the_reason_of_every_attempt_stays_on_the_pending_action(self):
        p = self.build([READINESS, READINESS])
        (action,) = p.store.read().doc.items["WO-0001"].pending_actions
        self.assertEqual(action.payload["attempts"], f"{READINESS},{READINESS}")

    def test_a_readiness_refusal_gives_the_resume_hint_with_agent_and_window(self):
        row = self.stall(self.build([READINESS, READINESS]))
        self.assertEqual(row["hint"], "in that pane: /exit, then projmux agent resume uid:be-uid -w uid:win-1")

    def test_without_a_window_in_the_agents_answer_the_hint_has_no_w(self):
        row = self.stall(self.build([READINESS, READINESS], window=None))
        self.assertEqual(row["hint"], "in that pane: /exit, then projmux agent resume uid:be-uid")

    def test_the_latest_attempt_decides(self):
        row = self.stall(self.build([READINESS, "unknown-target"]))
        self.assertNotIn("hint", row)

    def test_another_transient_refusal_gives_no_hint(self):
        row = self.stall(self.build(["route-stale", "explicit-reply-route-stale"]))
        self.assertNotIn("hint", row)

    def test_the_hint_is_the_do_now_entry_of_that_stall(self):
        p = self.build([READINESS, READINESS])
        self.enterContext(mock.patch.object(mesh_git, "TMP_DIRS", ()))  # WO-0063 a2 Q1: a temp repo is not flagged
        done_upto(p, 5)  # files only; the backend lead is live and WO-0001 exists (stages 6 and 8)
        git(p.root, "init", "-q")
        git(p.root, "add", "AGENTS.md", ".mesh/state.json")
        git(p.root, "commit", "-qm", "harness")
        (entry,) = self.status(p)["next"]
        self.assertEqual(entry["id"], "stall.lead_registration")
        self.assertEqual((entry["operator_only"], entry["command"]), (True, "/exit"))
        self.assertIn("projmux agent resume uid:be-uid -w uid:win-1", entry["text"])


# ---------------------------------------------------------------- slice 6: A9 resume before re-pin
TODAY_NOT_PINNED = (  # the caller_not_pm refusal text at the base (08ed4ae), for a pin absent from the answer
    "tracker_render is a PM tool; this pane is not the pinned PM (D109). To move the pin: stop the pinned PM, the "
    "operator types `re-pin <this agent's uid>` in this pane, then this PM runs mesh_init apply and the operator "
    "confirms the popup code (D114) (rule: not_pinned_pm)"
)


class ResumeBeforeRepinTests(Case):
    def build(self, pinned_phase: str | None) -> Project:
        """A new PM agent pm-2 is the one live role=pm pane; the pin stays on pm-uid, present with `pinned_phase`
        (None: absent from the agents answer)."""
        p = self.project(pm=False)
        if pinned_phase is not None:
            p.agent("pm-uid", "pm", phase=pinned_phase)
        p.agent("pm-2", "pm")
        p.seed(item_in(Phase.DRAFT))
        return p

    def refusal(self, p: Project) -> dict:
        out = tools.call(p.ctx("pane-pm-2"), "tracker_render", {"dry_run": True})
        self.assertFalse(out.ok)
        return out.data["error"]

    def test_an_offline_pin_refusal_says_resume_first_then_the_re_pin_steps_without_a_uid(self):
        err = self.refusal(self.build("Offline"))
        self.assertEqual((err["reason"], err["rule"]), ("caller_not_pm", "not_pinned_pm"))
        msg = err["message"]
        for uid in ("pm-uid", "pm-2"):  # rulings a3-2: a refusal stays uid-free
            self.assertNotIn(uid, msg)
        steps = [
            "projmux agent resume uid:<pinned uid>",
            "after the other PM pane is closed",
            "never while a live agent already runs that session",
            "1. type `re-pin <your agent uid>` in this pane",
            "2. right after it, with no other prompt in between, ask the PM to run mesh_init apply",
            "3. type the popup code",
        ]
        at = [msg.index(step) for step in steps]
        self.assertEqual(at, sorted(at))  # resume first, then the steps in order
        self.assertTrue(msg.endswith("your agent uid is in mesh_status next (rule: not_pinned_pm)"), msg)

    def test_a_pin_absent_from_the_answer_keeps_todays_text(self):
        self.assertEqual(self.refusal(self.build(None))["message"], TODAY_NOT_PINNED)

    def test_next_0_is_the_resume_for_an_offline_pin_only(self):
        cases = {  # name -> (pinned phase, calling pane, the uid the steps name, or None for no pm.resume entry)
            "offline, the new PM asks": ("Offline", "pane-pm-2", "pm-2"),
            "offline, a lead asks": ("Offline", "pane-be-uid", None),
            "absent from the answer": (None, "pane-pm-2", False),
            "running": ("Running", "pane-pm-uid", False),
        }
        for name, (phase, pane, own) in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                self.tmp = Path(tmp)
                p = self.build(phase)
                p.agent("be-uid", "backend")
                nxt = self.status(p, pane)["next"]
                if own is False:
                    self.assertNotIn("pm.resume", [e["id"] for e in nxt])
                    continue
                first = nxt[0]
                self.assertEqual((first["id"], first["operator_only"], first["command"]), ("pm.resume", False, None))
                text = first["text"]
                steps = [
                    "the pinned PM agent pm-uid is offline",
                    "projmux agent resume uid:pm-uid",
                    "after the other PM pane is closed",
                    f"1. type `re-pin {own or '<the new PM agent' + chr(39) + 's uid>'}` in this pane",
                    "2. right after it, with no other prompt in between, ask the PM to run mesh_init apply",
                    "3. type the popup code",
                ]
                at = [text.index(step) for step in steps]
                self.assertEqual(at, sorted(at))
                if own:
                    self.assertIn(f"this agent (uid {own})", text)

# ---------------------------------------------------------------- slice 7: D129 handoff age and warning
class HandoffTests(PmSessionCase):
    NOW_S = epoch("2026-11-18T01:00:00Z")  # the fixture clock (test_mesh_view.NOW)

    def handoff_of(self, ledger: dict, live: str | None, mtime: float | None) -> tuple[dict, str]:
        p = self.project_with(ledger, live)
        self.handoff(p, mtime)
        data = self.status(p)
        return data["handoff"], data["pm_session"]["context"]

    def test_the_age_in_seconds_and_null_when_missing(self):
        self.assertEqual(self.handoff_of({}, A, None), ({"age_s": None, "warn": False}, "same"))
        with tempfile.TemporaryDirectory() as tmp:
            self.tmp = Path(tmp)
            self.assertEqual(self.handoff_of({}, A, self.NOW_S - 120)[0], {"age_s": 120, "warn": False})

    def test_the_warning_table(self):
        e4, e5 = epoch(event_at(4)), epoch(event_at(5))  # LEDGER: the run under B starts at 4; 5 is the latest
        cases = {  # name -> (live, handoff mtime, context, warn)
            "reset since 4, missing": (B, None, "reset", True),
            "reset since 4, older": (B, e4 - 1, "reset", True),
            "since 4, equal: same": (B, e4, "same", False),
            "row 3, missing": (C, None, "reset", True),
            "row 3, older than the latest event": (C, e5 - 1, "reset", True),
            "row 3, equal to the latest event": (C, e5, "reset", False),
            "row 3, newer": (C, e5 + 30, "reset", False),
            "unknown, missing": (None, None, "unknown", False),
        }
        for name, (live, mtime, context, warn) in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                self.tmp = Path(tmp)
                got, ctx = self.handoff_of(LEDGER, live, mtime)
                self.assertEqual((ctx, got["warn"]), (context, warn))


if __name__ == "__main__":
    unittest.main()
