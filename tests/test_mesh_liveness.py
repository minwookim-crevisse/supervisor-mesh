"""WO-0071 / D143 W2: the cause label of a STALLED lead's pane, from one plain capture.

The label is never the trigger (W1 raises the stall) and never "not stalled". A limit line counts only by POSITION:
in the footer under the active input box, in the bottom lines when no box is on screen, or (PM ruling Q7) above the
box only as an exact system entry within the latest turn; a model reply above the box that mentions a limit is
`idle_prompt` (the false positive adopt1 saw).

Fixtures (tests/fixtures/liveness/), provenance:
- from evidence (the repo verifier's fixtures, themselves reconstructed from redacted live captures, WO-0054):
  `usage-limit-footer.txt` (WO-0050 panes, the footer under the box), `limit-lines-above-box.txt` (WO-0060 PM pane),
  `old-limit-above-done-turn.txt` (the verifier's `usage-limit-after-liveness.txt`: limit lines, then a newer turn),
  `idle-prompt.txt` (a turn-done screen), `dialog-trust.txt` (the trust dialog; the wrapped run-dir path replaced by
  a neutral one);
- real Claude Code 2.1.354 captures (WO-0074 / WO-0076, prose, titles and branch neutralised; rule, marker and footer
  lines byte-exact): `dialog-resume-picker.txt` (the `/resume` session picker), `idle-draft-box.txt` (an unsent
  multi-line draft: the top rule reads `─── ↑ 1 more ───` and no `❯` line is on screen), `dialog-menu.txt` (the
  plugin scope menu with the lowercase 2.1.354 footer);
- constructed: `spend-limit-footer.txt` (the spend-limit line of the WO-0060 capture moved into the footer),
  `usage-limit-in-place.txt` (the footer limit lines with no box), `dialog-permission.txt`, `dialog-resume.txt`
  (the large-session resume prompt, a different dialog from the picker; wording not captured in this repo),
  `idle-reply-mentions-limit.txt`, `unknown-shell.txt`.
Redaction inputs that look like home paths, emails or tokens are built at run time (the scrub gate)."""

import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from mesh import defaults, liveness, store, tools  # noqa: E402
from mesh.model import InvalidArgs, LivenessConfig, Phase  # noqa: E402
from mesh.projmux import instant  # noqa: E402
from mesh.tmux import Tmux  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "liveness"
LABELS = {"usage_limit", "spend_limit", "dialog", "idle_prompt", "no_session", "pane_dead", "unknown"}


def fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


class LabelPerFixture(unittest.TestCase):
    CASES = (
        ("usage-limit-footer.txt", "usage_limit", "Usage limit reached"),
        ("usage-limit-in-place.txt", "usage_limit", "Usage limit reached"),
        ("spend-limit-footer.txt", "spend_limit", "spend limit"),
        ("dialog-trust.txt", "dialog", "Accessing workspace:"),
        ("dialog-permission.txt", "dialog", "Do you want to proceed?"),
        ("dialog-resume.txt", "dialog", "Resume from summary"),
        ("dialog-menu.txt", "dialog", "enter to select"),  # WO-0076 B: refreshed, the 2.1.354 lowercase footer
        ("dialog-resume-picker.txt", "dialog", "Resume session ("),  # WO-0076 F4
        ("idle-draft-box.txt", "idle_prompt", "↑ 1 more"),  # WO-0076 A
        ("idle-prompt.txt", "idle_prompt", "❯"),
        ("unknown-shell.txt", "unknown", "dev@host"),
    )

    def test_each_fixture_gets_its_label_and_the_matched_line(self):
        for name, label, needle in self.CASES:
            with self.subTest(name):
                got, line = liveness.cause(fixture(name))
                self.assertEqual(got, label)
                self.assertIsNotNone(line)
                self.assertIn(needle, line)

    def test_the_labels_are_exactly_the_design_set(self):
        self.assertEqual(set(liveness.LABELS), LABELS)


class Position(unittest.TestCase):
    def test_a_reply_that_mentions_a_limit_above_the_box_is_idle_prompt(self):
        label, line = liveness.cause(fixture("idle-reply-mentions-limit.txt"))
        self.assertEqual(label, "idle_prompt")
        self.assertNotIn("limit", line)  # the matched line is the prompt line, not the reply

    def test_the_same_reply_with_a_limit_footer_is_usage_limit(self):
        footer = "  ⚠ Usage limit reached · limit resets 3:40pm"
        screen = fixture("idle-reply-mentions-limit.txt").rstrip("\n") + "\n" + footer + "\n"
        label, line = liveness.cause(screen)
        self.assertEqual(label, "usage_limit")
        self.assertTrue(line.startswith("⚠ Usage limit reached"))

    def test_system_limit_lines_above_the_box_in_the_latest_turn_count(self):
        # Q7: the real WO-0060 PM pane. Its latest turn holds the system entries `⎿ ... spend limit ·`,
        # `● Usage limit reached ·` and `● Automatic continue stopped ·`; spend beats usage, as in the footer.
        label, line = liveness.cause(fixture("limit-lines-above-box.txt"))
        self.assertEqual(label, "spend_limit")
        self.assertTrue(line.startswith("⎿"), line)

    def test_an_old_limit_line_above_a_newer_completed_turn_is_idle_prompt(self):
        label, line = liveness.cause(fixture("old-limit-above-done-turn.txt"))
        self.assertEqual(label, "idle_prompt")
        self.assertNotIn("limit", line)

    def test_only_the_exact_system_entry_forms_count_above_the_box(self):
        def above(*rows: str) -> str:
            return fixture("idle-prompt.txt").replace("✻ Brewed for 1m 31s · done 1:04 PM", "\n".join(rows))

        cases = (
            (("● Usage limit reached · set to continue automatically at 5:30pm",), "usage_limit"),
            (("● Automatic continue stopped · your login changed or ended · send a prompt to continue",),
             "usage_limit"),
            (("  ⎿  You've hit your individual spend limit · run /usage-credits",), "spend_limit"),
            (("● The lead hit its Usage limit reached · twice today.",), "idle_prompt"),  # prose, not the entry
            (("● You've hit your individual spend limit · ask your admin",), "idle_prompt"),  # not a ⎿ line
            (("  Usage limit reached · limit resets 3:40pm",), "idle_prompt"),  # no system mark
            (("● Usage limit reached · set to continue automatically at 5:30pm", "❯ go on", "● ok"), "idle_prompt"),
            (("● Usage limit reached · set to continue automatically at 5:30pm", *[f"● line {i}" for i in range(12)]),
             "idle_prompt"),  # beyond 12 non-empty lines
        )
        for rows, label in cases:
            with self.subTest(rows=rows):
                self.assertEqual(liveness.cause(above(*rows))[0], label)

    def test_spend_beats_usage_in_the_same_footer(self):
        screen = fixture("spend-limit-footer.txt").rstrip("\n") + "\n  Usage limit reached · limit resets 3:40pm\n"
        self.assertEqual(liveness.cause(screen)[0], "spend_limit")

    def test_a_resume_dialog_that_mentions_usage_limits_is_a_dialog(self):
        self.assertEqual(liveness.cause(fixture("dialog-resume.txt"))[0], "dialog")

    def test_a_running_turn_is_unknown_never_idle(self):
        screen = fixture("idle-prompt.txt").replace("✻ Brewed for 1m 31s", "✶ Thinking… (esc to interrupt)")
        label, line = liveness.cause(screen)
        self.assertEqual(label, "unknown")
        self.assertIn("esc to interrupt", line)

    def test_ansi_styled_capture_is_read_as_plain(self):
        styled = fixture("usage-limit-footer.txt").replace("Usage limit reached", "\x1b[33mUsage limit reached\x1b[0m")
        label, line = liveness.cause(styled)
        self.assertEqual(label, "usage_limit")
        self.assertNotIn("\x1b", line)


class CallerFacts(unittest.TestCase):
    def test_no_capture_or_a_dead_pane_is_pane_dead(self):
        self.assertEqual(liveness.cause(None), ("pane_dead", None))
        self.assertEqual(liveness.cause(fixture("idle-prompt.txt"), pane_alive=False), ("pane_dead", None))
        self.assertEqual(liveness.cause(None, no_session=True), ("pane_dead", None))

    def test_no_session_from_the_caller_replaces_idle_and_unknown(self):
        self.assertEqual(liveness.cause(fixture("idle-prompt.txt"), no_session=True), ("no_session", None))
        self.assertEqual(liveness.cause(fixture("unknown-shell.txt"), no_session=True), ("no_session", None))

    def test_a_blocker_on_screen_beats_no_session(self):
        self.assertEqual(liveness.cause(fixture("dialog-resume.txt"), no_session=True)[0], "dialog")
        self.assertEqual(liveness.cause(fixture("usage-limit-footer.txt"), no_session=True)[0], "usage_limit")


class NeverNotStalled(unittest.TestCase):
    def test_every_input_gets_a_label_from_the_set(self):
        screens = [fixture(p.name) for p in sorted(FIX.glob("*.txt"))] + ["", "\n\n", "garbage", "❯", "─" * 40]
        for screen in screens:
            for alive in (True, False):
                for no_session in (True, False):
                    label, line = liveness.cause(screen, pane_alive=alive, no_session=no_session)
                    self.assertIn(label, LABELS)
                    self.assertTrue(line is None or isinstance(line, str))

    def test_an_empty_screen_is_unknown_with_no_line(self):
        self.assertEqual(liveness.cause(""), ("unknown", None))


class Redaction(unittest.TestCase):
    HOME = "/" + "home" + "/someone/"
    MAIL = "someone" + "@" + "example.com"
    UUID = "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"
    TOKEN = "sk-" + "ant-" + "abcDEF0123456789abcDEF"

    def test_paths_emails_ids_and_tokens_are_masked(self):
        line = f"⚠ Usage limit reached · {self.HOME}proj/x.md {self.MAIL} {self.UUID} {self.TOKEN} ~/work/p"
        out = liveness.redact(line)
        for secret in (self.HOME, "someone", self.UUID, self.TOKEN, "~/work"):
            self.assertNotIn(secret, out)
        self.assertIn("Usage limit reached", out)
        self.assertIn("<path>", out)
        self.assertIn("<email>", out)
        self.assertIn("<id>", out)
        self.assertIn("<token>", out)

    def test_ansi_is_stripped_and_the_line_is_truncated(self):
        out = liveness.redact("\x1b[2m" + "x" * 300 + "\x1b[0m")
        self.assertNotIn("\x1b", out)
        self.assertLessEqual(len(out), liveness.LINE_MAX)

    def test_the_matched_line_is_redacted(self):
        screen = fixture("usage-limit-footer.txt").replace("clau.de/wrap-up", self.HOME + "proj " + self.UUID)
        label, line = liveness.cause(screen)
        self.assertEqual(label, "usage_limit")
        self.assertNotIn(self.HOME, line)
        self.assertNotIn(self.UUID, line)

    def test_a_shell_prompt_home_path_is_masked(self):
        self.assertEqual(liveness.cause(fixture("unknown-shell.txt"))[1], "dev@host:<path>")



# ================================================================ W1 signal, W6 held items, W7 unknown (pure core)
# Expected values from the design tables (W1: transcript / subagent file / screen moved or not, item phase, N on both
# sides) and the PM rulings Q1 (liveness_seen lines), Q2 (derived episodes), W7 (three blind passes).
NOW = "2026-12-21T12:00:00Z"
NOW_S = 1797854400.0  # NOW as epoch seconds
CFG = LivenessConfig()  # stall_after_min 20, no held items
MIN = 60.0


def iso(seconds_before_now: float) -> str:
    return liveness.iso(NOW_S - seconds_before_now)


def facts(**kw) -> "liveness.LeadFacts":
    base = dict(role="backend", uid="be-uid", present=True, item_ids=("WO-0001",), transcript_mtime=NOW_S - 60 * MIN,
                subagent_mtime=None, transcript_known=True, screen=IDLE, screen_known=True, pane_alive=True,
                delivered_at=None)  # fmt: skip
    return liveness.LeadFacts(**{**base, **kw})


IDLE = fixture("idle-prompt.txt")
IDLE_HASH = liveness.screen_sha256(IDLE)


def seen(sha: str, before_s: float, uid: str = "be-uid") -> dict:
    return {"type": "liveness_seen", "lead_uid": uid, "item_ids": ["WO-0001"], "sha256": sha, "at": iso(before_s)}


def alert(before_s: float, *, uid="be-uid", items=("WO-0001",), cause="idle_prompt", sha=None) -> dict:
    line = {"type": "stall_alert", "lead_uid": uid, "item_ids": list(items), "cause": cause, "at": iso(before_s)}
    return line if sha is None else {**line, "sha256": sha}


def unknown(*uids: str, before_s: float = 0) -> dict:
    return {"type": "liveness_unknown", "lead_uids": list(uids), "at": iso(before_s)}


class W1Signal(unittest.TestCase):
    def assess(self, f, history=(), cfg=CFG):
        return liveness.assess(f, list(history), NOW_S, cfg)

    def test_the_transcript_on_both_sides_of_n(self):
        row, _ = self.assess(facts(transcript_mtime=NOW_S - 20 * MIN + 1), [seen(IDLE_HASH, 90 * MIN)])
        self.assertEqual(row["state"], "live")
        row, _ = self.assess(facts(transcript_mtime=NOW_S - 20 * MIN), [seen(IDLE_HASH, 90 * MIN)])
        self.assertEqual(row["state"], "stalled")
        self.assertEqual(row["last_activity"], iso(20 * MIN))
        self.assertEqual(row["since"], NOW)  # last activity + N

    def test_a_subagent_transcript_alone_keeps_the_lead_live(self):
        row, line = self.assess(facts(subagent_mtime=NOW_S - 5 * MIN), [seen(IDLE_HASH, 90 * MIN)])
        self.assertEqual((row["state"], row["last_activity"]), ("live", iso(5 * MIN)))
        self.assertIsNone(line)  # its files moved: no liveness_seen line (Q1)

    def test_an_unchanged_screen_dates_from_its_latest_seen_line(self):
        row, line = self.assess(facts(), [seen("0" * 64, 200 * MIN), seen(IDLE_HASH, 30 * MIN)])
        self.assertEqual(row["state"], "stalled")
        self.assertEqual(row["last_activity"], iso(30 * MIN))
        self.assertEqual(row["since"], iso(10 * MIN))
        self.assertEqual((row["cause"], row["cause_line"]), ("idle_prompt", "❯"))
        self.assertIsNone(line)

    def test_a_changed_screen_is_activity_now_and_writes_one_seen_line(self):
        row, line = self.assess(facts(), [seen("0" * 64, 30 * MIN)])
        self.assertEqual((row["state"], row["last_activity"]), ("live", NOW))
        self.assertEqual(line, {"type": "liveness_seen", "lead_uid": "be-uid", "item_ids": ["WO-0001"],
                                "sha256": IDLE_HASH, "at": NOW})  # fmt: skip

    def test_a_first_sight_counts_as_a_change(self):
        row, line = self.assess(facts())
        self.assertEqual(row["state"], "live")
        self.assertEqual(line["sha256"], IDLE_HASH)

    def test_moving_files_still_record_a_changed_screen(self):  # WO-0076 F1 (was: no line while the files move)
        row, line = self.assess(facts(transcript_mtime=NOW_S - 60), [seen("0" * 64, 30 * MIN)])
        self.assertEqual(row["state"], "live")
        self.assertEqual((line["sha256"], line["at"]), (IDLE_HASH, NOW))
        _, line = self.assess(facts(transcript_mtime=NOW_S - 60), [seen(IDLE_HASH, 30 * MIN)])
        self.assertIsNone(line)  # bounded: only a hash that differs from the lead's last recorded one

    def test_after_an_alert_the_screen_is_compared_with_the_alert_hash(self):
        history = [seen("0" * 64, 60 * MIN), alert(25 * MIN, sha=IDLE_HASH)]
        row, line = self.assess(facts(), history)
        self.assertEqual(row["state"], "stalled")  # same as the alert's screen: not moved
        self.assertEqual(row["last_activity"], iso(60 * MIN))  # the transcript; the alert's screen dates nothing
        self.assertIsNone(line)
        row, line = self.assess(facts(), [seen(IDLE_HASH, 60 * MIN), alert(25 * MIN, sha="1" * 64)])
        self.assertEqual(row["state"], "live")  # differs from the alert's screen
        self.assertIsNotNone(line)

    def test_a_lead_without_running_or_verifying_items_is_never_stalled(self):
        row, line = self.assess(facts(item_ids=(), transcript_mtime=NOW_S - 999 * MIN), [seen(IDLE_HASH, 999 * MIN)])
        self.assertEqual((row["state"], row["cause"], row["item_ids"]), ("live", None, []))
        self.assertIsNone(line)

    def test_an_absent_lead(self):
        row, line = self.assess(facts(uid=None, present=False))
        self.assertEqual(row, {"role": "backend", "uid": None, "state": "absent", "since": None, "last_activity": None,
                               "cause": None, "cause_line": None, "item_ids": ["WO-0001"],
                               "screen_baseline": False, "draft": False})  # fmt: skip
        self.assertIsNone(line)

    def test_the_row_shape(self):
        row, _ = self.assess(facts(), [seen(IDLE_HASH, 30 * MIN)])
        self.assertEqual(list(row), ["role", "uid", "state", "since", "last_activity", "cause", "cause_line",
                                     "item_ids", "screen_baseline", "draft"])  # fmt: skip

    def test_screen_baseline_marks_a_state_that_rests_on_a_first_seen_screen(self):
        row, _ = self.assess(facts())  # no line to compare with, files quiet: live only because of the first sight
        self.assertTrue(row["screen_baseline"])
        row, _ = self.assess(facts(transcript_mtime=NOW_S - 60))  # the transcript moved: not resting on the screen
        self.assertFalse(row["screen_baseline"])
        row, _ = self.assess(facts(), [seen("0" * 64, 30 * MIN)])  # a real change against a seen line
        self.assertFalse(row["screen_baseline"])


class W1Cause(unittest.TestCase):
    def stalled(self, **kw):
        f = facts(**kw)
        history = [seen(liveness.screen_sha256(f.screen), 30 * MIN)] if f.screen else []
        row, _ = liveness.assess(f, history, NOW_S, CFG)
        self.assertEqual(row["state"], "stalled")
        return row["cause"]

    def test_the_screen_cause(self):
        self.assertEqual(self.stalled(screen=fixture("usage-limit-footer.txt")), "usage_limit")

    def test_a_gone_pane_is_pane_dead(self):
        self.assertEqual(self.stalled(screen=None, pane_alive=False), "pane_dead")

    def test_no_transcript_is_no_session(self):
        self.assertEqual(self.stalled(transcript_mtime=None), "no_session")

    def test_a_transcript_older_than_a_delivered_order_is_no_session(self):
        self.assertEqual(self.stalled(delivered_at=NOW_S - 50 * MIN), "no_session")
        self.assertEqual(self.stalled(delivered_at=NOW_S - 70 * MIN), "idle_prompt")  # it wrote after the order


class W6Held(unittest.TestCase):
    def doc(self):
        from test_mesh_state import contract, doc_of, item_in

        return doc_of(
            item_in(Phase.RUNNING, "WO-0001"),
            item_in(Phase.VERIFYING, "WO-0002"),
            item_in(Phase.READY, "WO-0003"),
            item_in(Phase.RUNNING, "WO-0004", contract=contract(role="frontend")),
            item_in(Phase.DRAFT, "WO-0005", contract=contract(role="qa")),
        )

    def test_targets_running_and_verifying_items_per_live_lead(self):
        got = liveness.targets(self.doc(), {"backend": ("be-2", "be-1"), "docs": ("do-1",)}, CFG)
        self.assertEqual(got, [
            ("backend", "be-1", True, ("WO-0001", "WO-0002")),
            ("backend", "be-2", True, ("WO-0001", "WO-0002")),
            ("docs", "do-1", True, ()),
            ("frontend", None, False, ("WO-0004",)),
            ("qa", None, False, ()),
        ])  # fmt: skip

    def test_held_items_are_never_watched(self):
        cfg = LivenessConfig(held_items=("WO-0001", "WO-0004"))
        got = liveness.targets(self.doc(), {"backend": ("be-1",)}, cfg)
        self.assertEqual([t[3] for t in got], [("WO-0002",), (), ()])

    def test_projmux_unavailable_gives_present_none(self):
        got = liveness.targets(self.doc(), None, CFG)
        self.assertEqual([(t[0], t[1], t[2]) for t in got], [("backend", None, None), ("frontend", None, None),
                                                             ("qa", None, None)])  # fmt: skip

    def test_a_held_only_lead_is_not_stalled(self):
        row, _ = liveness.assess(facts(item_ids=()), [seen(IDLE_HASH, 90 * MIN)], NOW_S, CFG)
        self.assertEqual(row["state"], "live")


class W6Config(unittest.TestCase):
    def test_defaults(self):
        cfg = liveness.config_from_toml("")
        self.assertEqual((cfg.stall_after_min, cfg.held_items), (20, ()))

    def test_values_and_range(self):
        cfg = liveness.config_from_toml('[liveness]\nstall_after_min = 5\nheld_items = ["WO-0007"]\n')
        self.assertEqual((cfg.stall_after_min, cfg.held_items), (5, ("WO-0007",)))
        self.assertEqual(liveness.config_from_toml("[liveness]\nstall_after_min = 240\n").stall_after_min, 240)
        for bad in ("stall_after_min = 4", "stall_after_min = 241", "stall_after_min = true",
                    'stall_after_min = "20"', "stall_after_min = 20.5", 'held_items = "WO-0001"',
                    "held_items = [1]", 'held_items = ["not-an-id"]'):  # fmt: skip
            with self.subTest(bad):
                with self.assertRaises(InvalidArgs):
                    liveness.config_from_toml(f"[liveness]\n{bad}\n")

    def test_the_section_is_outside_the_verify_hash_and_documented_in_the_default_config(self):
        text = defaults.config_toml(None)
        self.assertIn("# [liveness]", text)
        self.assertIn("# stall_after_min = 20", text)
        self.assertIn("# held_items = []", text)
        with_section = text + "\n[liveness]\nstall_after_min = 30\n"
        self.assertEqual(store.parse_config(with_section).verify_hash(), store.parse_config(text).verify_hash())

    def test_read_config_reads_the_file_per_call_and_a_missing_file_is_the_defaults(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(liveness.read_config(root), LivenessConfig())
            (root / ".mesh").mkdir()
            (root / ".mesh" / "config.toml").write_text("[liveness]\nstall_after_min = 7\n", encoding="utf-8")
            self.assertEqual(liveness.read_config(root).stall_after_min, 7)
            (root / ".mesh" / "config.toml").write_text("[liveness]\nstall_after_min = 9\n", encoding="utf-8")
            self.assertEqual(liveness.read_config(root).stall_after_min, 9)


class W7Unknown(unittest.TestCase):
    def test_a_failed_probe_with_nothing_moved_is_unknown_never_stalled(self):
        for kw in ({"transcript_known": False}, {"screen_known": False, "screen": None}):
            with self.subTest(kw):
                row, line = liveness.assess(facts(**kw), [seen(IDLE_HASH, 90 * MIN)], NOW_S, CFG)
                self.assertEqual((row["state"], row["cause"]), ("unknown", None))
                self.assertIsNone(line)

    def test_a_moved_signal_is_live_even_when_another_probe_failed(self):
        row, _ = liveness.assess(facts(transcript_known=False), [seen("0" * 64, 90 * MIN)], NOW_S, CFG)
        self.assertEqual(row["state"], "live")
        row, _ = liveness.assess(facts(screen_known=False, screen=None, transcript_mtime=NOW_S - 60), [], NOW_S, CFG)
        self.assertEqual(row["state"], "live")

    def test_projmux_unavailable_is_unknown(self):
        row, _ = liveness.assess(facts(uid=None, present=None, transcript_known=False, screen_known=False), [], NOW_S,
                                 CFG)  # fmt: skip
        self.assertEqual(row["state"], "unknown")

    def test_one_unknown_line_per_pass_and_one_recovery_line(self):
        rows = [{"role": "backend", "uid": "be-uid", "state": "unknown"}, {"role": "qa", "uid": None,
                "state": "unknown"}, {"role": "docs", "uid": "do-1", "state": "live"}]  # fmt: skip
        self.assertEqual(liveness.unknown_line(rows, [], NOW),
                         {"type": "liveness_unknown", "lead_uids": ["be-uid", "role:qa"], "at": NOW})  # fmt: skip
        ok = [{"role": "backend", "uid": "be-uid", "state": "live"}]
        self.assertEqual(liveness.unknown_line(ok, [unknown("be-uid", before_s=120)], NOW),
                         {"type": "liveness_unknown", "lead_uids": [], "at": NOW})  # fmt: skip
        self.assertIsNone(liveness.unknown_line(ok, [unknown(before_s=240)], NOW))
        self.assertIsNone(liveness.unknown_line(ok, [], NOW))

    def test_three_blind_passes_in_a_row_are_due_once(self):
        row = {"role": "backend", "uid": "be-uid", "state": "unknown", "item_ids": ["WO-0001"]}
        two = [unknown("be-uid", before_s=240), unknown("be-uid", before_s=120)]
        self.assertEqual(liveness.due_alerts([row], two + [unknown("be-uid")], CFG),
                         [{"kind": "watch_blind", "lead_uid": "be-uid", "role": "backend", "item_ids": ["WO-0001"],
                           "cause": "watch_blind", "episode": iso(240)}])  # fmt: skip
        self.assertEqual(liveness.due_alerts([row], two, CFG), [])  # two passes only
        broken = [unknown("be-uid", before_s=360), unknown(before_s=240), unknown("be-uid", before_s=120),
                  unknown("be-uid")]  # fmt: skip
        self.assertEqual(liveness.due_alerts([row], broken, CFG), [])  # a recovery line ends the run
        done = [*two, unknown("be-uid", before_s=60), alert(30, cause="watch_blind"), unknown("be-uid")]
        self.assertEqual(liveness.due_alerts([row], done, CFG), [])  # alerted once in this run


class Q2Episodes(unittest.TestCase):
    ROW = {"role": "backend", "uid": "be-uid", "state": "stalled", "last_activity": iso(30 * MIN),
           "cause": "usage_limit", "item_ids": ["WO-0001", "WO-0002"]}  # fmt: skip

    def test_a_new_stall_is_due_for_its_items(self):
        self.assertEqual(liveness.due_alerts([self.ROW], [], CFG),
                         [{"kind": "stall", "lead_uid": "be-uid", "role": "backend",
                           "item_ids": ["WO-0001", "WO-0002"], "cause": "usage_limit",
                           "episode": iso(30 * MIN)}])  # fmt: skip

    def test_an_alert_at_or_after_the_last_activity_covers_its_item(self):
        history = [alert(30 * MIN, items=("WO-0001",))]
        self.assertEqual(liveness.due_alerts([self.ROW], history, CFG)[0]["item_ids"], ["WO-0002"])
        history.append(alert(10 * MIN, items=("WO-0002",)))
        self.assertEqual(liveness.due_alerts([self.ROW], history, CFG), [])

    def test_activity_after_the_alert_starts_a_new_episode(self):
        self.assertEqual(len(liveness.due_alerts([self.ROW], [alert(31 * MIN, items=("WO-0001", "WO-0002"))], CFG)), 1)

    def test_live_absent_and_unknown_rows_are_never_due_as_stalls(self):
        for state in ("live", "absent", "unknown"):
            self.assertEqual(liveness.due_alerts([{**self.ROW, "state": state}], [], CFG), [])


class DecidePass(unittest.TestCase):
    def test_one_pass_returns_rows_lines_and_due_without_io(self):
        p = liveness.decide([facts(), facts(role="qa", uid=None, present=None, transcript_known=False,
                                            screen_known=False)], [seen(IDLE_HASH, 30 * MIN)], NOW, CFG)  # fmt: skip
        self.assertEqual([r["state"] for r in p.rows], ["stalled", "unknown"])
        self.assertEqual(p.lines, ({"type": "liveness_unknown", "lead_uids": ["role:qa"], "at": NOW},))
        self.assertEqual([d["kind"] for d in p.due], ["stall"])



# ================================================================ W3 `mesh_status.liveness` and `mesh liveness --json`
# Through the production tool and CLI paths with the fake projmux / tmux of tests/_mesh_fakes.py (never the real ones).
class W3Case(unittest.TestCase):
    def setUp(self):
        import tempfile

        from test_mesh_view import NOW as VIEW_NOW
        from test_mesh_view import Project

        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.p = Project(self.tmp)
        self.now_s = instant(VIEW_NOW)

    def tearDown(self):
        self._tmp.cleanup()

    def lead(self, screen: str, *, transcript_age_min: float | None = 60, items=(("WO-0001", Phase.RUNNING),)):
        from test_mesh_state import contract, item_in

        self.p.agent("be-uid", "backend")
        st = self.p.fakes.load()
        pane = next(x for x in st["panes"] if x["status"]["activation"]["agentUID"] == "be-uid")
        pane["status"]["activation"]["runtimeID"] = "%5"
        st["tmux"]["%5"] = {"screen": screen, "box": ""}
        self.p.fakes.save()
        transcript = None
        if transcript_age_min is not None:
            transcript = self.tmp / "sessions" / "s1.jsonl"
            transcript.parent.mkdir(exist_ok=True)
            transcript.write_text("{}\n", encoding="utf-8")
            t = self.now_s - transcript_age_min * 60
            os.utime(transcript, (t, t))
        self.p.fakes.claude_session("be-uid", "s1", transcript)
        self.p.seed(*(item_in(ph, i, contract=contract(role="backend")) for i, ph in items))

    def capture_hash(self) -> str:
        return liveness.screen_sha256(Tmux(self.p.env()).capture("%5"))

    def seen_line(self, sha: str, minutes_ago: float) -> None:
        line = {"type": "liveness_seen", "lead_uid": "be-uid", "item_ids": ["WO-0001"], "sha256": sha,
                "at": liveness.iso(self.now_s - minutes_ago * 60)}  # fmt: skip
        with open(self.p.store.events_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line) + "\n")

    def status(self) -> dict:
        out = tools.call(self.p.ctx(), "mesh_status", {})
        self.assertTrue(out.ok, out.data)
        return out.data


class W3Status(W3Case):
    def test_a_stalled_lead_on_a_usage_limit_footer(self):
        self.lead(fixture("usage-limit-footer.txt"))
        self.seen_line(self.capture_hash(), 30)
        before = self.p.store.events_path.read_bytes()
        d = self.status()
        self.assertEqual(list(d)[-1], "liveness")
        row = next(r for r in d["liveness"] if r["role"] == "backend")
        self.assertEqual((row["uid"], row["state"], row["cause"], row["item_ids"]),
                         ("be-uid", "stalled", "usage_limit", ["WO-0001"]))  # fmt: skip
        self.assertEqual(row["last_activity"], liveness.iso(self.now_s - 30 * 60))
        self.assertTrue(row["cause_line"].startswith("⚠ Usage limit reached"))
        # Q3: read-only. No events line, nothing typed, one `get agents`
        self.assertEqual(self.p.store.events_path.read_bytes(), before)
        self.assertEqual(self.p.fakes.calls("tmux", "send-keys"), [])
        self.assertEqual(self.p.agents_asked(), 1)

    def test_a_moving_transcript_is_live(self):
        self.lead(IDLE, transcript_age_min=1)
        row = next(r for r in self.status()["liveness"] if r["role"] == "backend")
        self.assertEqual(row["state"], "live")

    def test_a_failing_projmux_describe_with_nothing_moved_is_unknown_and_not_a_refusal(self):
        self.lead(IDLE)
        self.seen_line(self.capture_hash(), 30)
        self.p.fakes.set(exit={"projmux describe agent uid:be-uid": 1})
        row = next(r for r in self.status()["liveness"] if r["role"] == "backend")
        self.assertEqual((row["state"], row["cause"]), ("unknown", None))

    def test_a_failing_capture_with_nothing_moved_is_unknown(self):
        self.lead(IDLE)
        self.p.fakes.set(exit={"tmux -L projmux capture-pane": 1})
        row = next(r for r in self.status()["liveness"] if r["role"] == "backend")
        self.assertEqual(row["state"], "unknown")

    def test_subagent_transcripts_are_read_next_to_the_transcript(self):
        self.lead(IDLE)
        self.seen_line(self.capture_hash(), 30)
        sub = self.tmp / "sessions" / "s1" / "subagents" / "agent-a.jsonl"
        sub.parent.mkdir(parents=True)
        sub.write_text("{}\n", encoding="utf-8")
        os.utime(sub, (self.now_s - 120, self.now_s - 120))
        row = next(r for r in self.status()["liveness"] if r["role"] == "backend")
        self.assertEqual((row["state"], row["last_activity"]), ("live", liveness.iso(self.now_s - 120)))

    def test_held_items_from_the_config_are_skipped(self):
        self.lead(IDLE)
        self.seen_line(self.capture_hash(), 30)
        (self.p.root / ".mesh" / "config.toml").write_text('[liveness]\nheld_items = ["WO-0001"]\n', encoding="utf-8")
        row = next(r for r in self.status()["liveness"] if r["role"] == "backend")
        self.assertEqual((row["state"], row["item_ids"]), ("live", []))

    def test_an_absent_lead_and_an_uninitialized_project(self):
        from test_mesh_state import contract, item_in

        self.p.seed(item_in(Phase.RUNNING, "WO-0001", contract=contract(role="frontend")))
        rows = self.status()["liveness"]
        self.assertEqual([(r["role"], r["uid"], r["state"]) for r in rows], [("frontend", None, "absent")])
        (self.p.root / ".mesh" / "state.json").unlink()
        self.assertEqual(self.status()["liveness"], [])


class W3Cli(W3Case):
    def run_cli(self, *argv):
        import subprocess

        env = {**self.p.env(), "CLAUDE_PROJECT_DIR": str(self.p.root)}
        return subprocess.run([sys.executable, str(ROOT / "mesh" / "cli.py"), *argv], capture_output=True, text=True,
                              timeout=60, env=env, cwd=self.tmp)  # fmt: skip

    def test_liveness_json_prints_the_rows_and_writes_nothing(self):
        self.lead(IDLE, transcript_age_min=1)
        out = self.run_cli("liveness", "--json")
        self.assertEqual(out.returncode, 0, out.stderr)
        rows = json.loads(out.stdout)
        self.assertEqual([(r["role"], r["uid"], r["state"]) for r in rows], [("backend", "be-uid", "live")])
        self.assertFalse(self.p.store.events_path.exists())
        self.assertIn("liveness", self.run_cli("--help").stdout)

    def test_an_invalid_liveness_config_is_a_usage_error(self):
        self.lead(IDLE)
        (self.p.root / ".mesh" / "config.toml").write_text("[liveness]\nstall_after_min = 1\n", encoding="utf-8")
        out = self.run_cli("liveness", "--json")
        self.assertEqual(out.returncode, 2)
        self.assertIn("stall_after_min", out.stderr)
        self.assertEqual(out.stdout, "")



class CauseLineRedaction(unittest.TestCase):
    def test_a_session_id_and_a_home_path_in_a_matched_limit_line_are_masked(self):
        home = "/" + "home" + "/someone/proj/.claude/projects/x"
        sid = "6f1c2b9e-1a2b-4c3d-8e9f-0a1b2c3d4e5f"
        screen = fixture("usage-limit-footer.txt").replace("clau.de/wrap-up", f"{home} session {sid}")
        row, _ = liveness.assess(facts(screen=screen), [seen(liveness.screen_sha256(screen), 30 * MIN)], NOW_S, CFG)
        self.assertEqual(row["cause"], "usage_limit")
        self.assertNotIn(home, row["cause_line"])
        self.assertNotIn(sid, row["cause_line"])
        self.assertIn("<path>", row["cause_line"])
        self.assertIn("<id>", row["cause_line"])


# ================================================================ store: the liveness writer and reader (PM ruling Q8)
class StoreLivenessLines(unittest.TestCase):
    def setUp(self):
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.store = store.Store(Path(self._tmp.name) / ".mesh")
        self.store.create()

    def tearDown(self):
        self._tmp.cleanup()

    def test_only_the_three_liveness_types_are_appended_and_read_back_in_order(self):
        for t in ("liveness_seen", "liveness_unknown", "stall_alert"):
            self.store.append_liveness({"type": t, "at": NOW})
        self.assertEqual([x["type"] for x in self.store.event_lines()],
                         ["liveness_seen", "liveness_unknown", "stall_alert"])  # fmt: skip
        self.assertEqual(oct(self.store.events_path.stat().st_mode & 0o777), "0o600")

    def test_any_other_type_is_refused_and_nothing_is_written(self):
        for t in ("operator", "receipt", "hook_error", None, "liveness"):
            with self.subTest(t):
                with self.assertRaises(InvalidArgs):
                    self.store.append_liveness({"type": t, "seq": 1})
        self.assertEqual(self.store.event_lines(), [])
        self.assertEqual(self.store.operator_events(), [])


# ================================================================ W5 + W4: `mesh liveness --once`
class World:
    """Every process `--once` starts goes through `runner.run`: this fake answers projmux, tmux and the Slack bridge
    and records every argv. Never the real tools."""

    def __init__(self, root: Path, screen: str):
        self.root, self.screen, self.argv = root, screen, []
        self.flags = {"%5": ""}  # tmux pane -> attention_state
        self.transcript = None
        self.fail = set()  # argv prefixes (space-joined) that exit 1
        self.sent = []
        self.envs = []  # (argv, env) of every call
        self.options = {}  # tmux pane -> {user option: value}
        self.toggle_to = "source"  # "source": projmux's rule (reply -> "", else -> reply); None: no change
        self.send_result = None  # a scripted Result for `agent message send`

    def run(self, argv, timeout=None, cwd=None, env=None):
        from mesh.runner import Result

        argv = list(argv)
        self.argv.append(argv)
        self.envs.append((argv, dict(env or {})))
        joined = " ".join(argv)
        if any(joined.startswith(f) for f in self.fail):
            return Result(1, "", "scripted failure")
        tool, args = Path(argv[0]).name, argv[1:]
        if tool == "projmux":
            if args[:2] == ["get", "agents"]:
                return Result(0, json.dumps({"items": [
                    {"metadata": {"uid": "pm-uid", "name": "pm", "labels": {"role": "pm"}},
                     "spec": {"workspace": {"cwd": str(self.root)}}, "status": {"phase": "Running", "paneRef": "p-pm"}},
                    {"metadata": {"uid": "be-uid", "name": "be", "labels": {"role": "backend"}},
                     "spec": {"workspace": {"cwd": str(self.root)}}, "status": {"phase": "Running", "paneRef": "p-be"}},
                ]}))  # fmt: skip
            if args[:2] == ["get", "panes"]:
                return Result(0, json.dumps({"items": [{"metadata": {"uid": "p-be"}, "status": {"activation": {
                    "agentUID": "be-uid", "runtimeID": "%5"}}}]}))  # fmt: skip
            if args[:2] == ["describe", "agent"]:
                ref = {"sessionId": "s1", "transcriptPath": str(self.transcript)} if self.transcript else {}
                return Result(0, json.dumps({"status": {"sessionRef": {"claude": ref}}}))
            if args[0] == "attention" and not (env or {}).get("TMUX", "").startswith(SOCKET + ","):
                return Result(1, "", "error connecting to the default socket")  # QA WO-0074: no TMUX, no server
            if args[:2] == ["attention", "list"]:
                return Result(0, json.dumps([{"pane": p, "attention_state": s} for p, s in self.flags.items()]))
            if args[:2] == ["attention", "toggle"]:
                if self.toggle_to == "source":  # internal/app/attention.go: set "reply", or clear a flagged pane
                    self.flags[args[2]] = "" if self.flags.get(args[2]) == "reply" else "reply"
                elif self.toggle_to is not None:
                    self.flags[args[2]] = self.toggle_to
                return Result(0, "")
            if args[:3] == ["agent", "message", "send"]:
                self.sent.append(args)
                if self.send_result is not None:  # "{ref}" in a scripted receipt stands for this send's ref
                    r, ref = self.send_result, args[args.index("--message-ref") + 1]
                    return Result(r.code, r.out.replace("{ref}", ref), r.err, timed_out=r.timed_out)
                return Result(0, f"{args[args.index('--message-ref') + 1]}\tdelivered")
        if tool == "tmux" and "capture-pane" in args:
            return Result(0, self.screen)
        if tool == "tmux" and args[:3] == ["-L", "projmux", "set-option"]:
            opts = args[3:]
            pane = opts[opts.index("-t") + 1]
            if "-u" in opts:
                self.options.get(pane, {}).pop(opts[-1], None)
            else:
                self.options.setdefault(pane, {})[opts[-2]] = opts[-1]
            return Result(0, "")
        if tool.startswith("python") and args[:2] == ["scripts/slack/slack_bridge.py", "send"]:
            self.slack_text = Path(cwd, args[2]).read_text(encoding="utf-8")
            self.slack_mode = oct(Path(cwd, args[2]).stat().st_mode & 0o777)
            return Result(0, "")
        return Result(2, "", "fake: unsupported")


ALLOWED = (
    ("projmux", "get", "agents"), ("projmux", "get", "panes"), ("projmux", "describe", "agent"),
    ("projmux", "attention", "list"), ("projmux", "attention", "toggle"), ("projmux", "agent", "message", "send"),
    ("tmux", "-L", "projmux", "capture-pane"), ("python3", "scripts/slack/slack_bridge.py", "send"),
    ("tmux", "-L", "projmux", "set-option", "-p"),  # WO-0076 Q11: the watch's own @mesh_stall marker, nothing else
)  # fmt: skip
SOCKET = f"/tmp/tmux-{os.getuid()}/projmux"  # tmux's own rule for `-L projmux` (no TMUX_TMPDIR set)
FORBIDDEN_WORDS = ("send-keys", "resume", "relaunch", "clear", "approve", "turn", "kill", "respawn")


class OnceCase(unittest.TestCase):
    def setUp(self):
        import tempfile

        from test_mesh_state import contract, doc_of, item_in

        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "proj"
        self.root.mkdir()
        self.store = store.Store(self.root / ".mesh")
        self.store.create()
        with self.store.locked() as txn:
            txn.commit(doc_of(item_in(Phase.RUNNING, "WO-0001", contract=contract(role="backend"))))
        self.world = World(self.root, fixture("usage-limit-footer.txt"))
        self.world.transcript = self.root / "s1.jsonl"
        self.world.transcript.write_text("{}\n", encoding="utf-8")
        self.age(60)
        self.env = {"PATH": "/usr/bin:/bin", "HOME": self._tmp.name}

    def tearDown(self):
        self._tmp.cleanup()

    def age(self, minutes: float) -> None:
        t = NOW_S - minutes * 60
        os.utime(self.world.transcript, (t, t))

    def once(self, now: str = NOW) -> dict:
        from unittest import mock

        with mock.patch("mesh.runner.run", self.world.run):
            return liveness.once(self.root, self.env, now)

    def alerts(self) -> list[dict]:
        return [x for x in self.store.event_lines() if x.get("type") == "stall_alert"]

    def stall(self) -> None:
        """Two passes: the first sees the screen (a baseline, live), the second, N later, finds nothing moved."""
        self.once(liveness.iso(NOW_S - 25 * MIN))
        self.assertEqual(self.alerts(), [])
        self.once()


class W4Alert(OnceCase):
    def test_one_stall_alerts_once_attention_pm_message_and_one_line(self):
        self.stall()
        [line] = self.alerts()
        self.assertEqual({k: line[k] for k in ("lead_uid", "role", "item_ids", "cause", "pm_sent", "at")},
                         {"lead_uid": "be-uid", "role": "backend", "item_ids": ["WO-0001"], "cause": "usage_limit",
                          "pm_sent": True, "at": NOW})  # fmt: skip
        self.assertEqual(line["sha256"], liveness.screen_sha256(self.world.screen))
        self.assertNotIn("attention_skipped", line)
        self.assertNotIn("slack", line)  # not set up
        self.assertEqual(self.world.flags["%5"], "reply")  # toggled once: projmux's flag is "reply"
        [msg] = self.world.sent
        self.assertEqual(msg[3], "uid:pm-uid")
        self.assertEqual(msg[msg.index("--source") + 1], "uid:pm-uid")  # WO-0076 F3 / Q10: a self-message
        ref = msg[msg.index("--message-ref") + 1]
        text = msg[msg.index("--") + 1]
        self.assertTrue(ref.startswith("mesh-liveness-"))
        self.assertLess(len(text.encode("utf-8")), 1024)
        for want in ("backend", "be-uid", "WO-0001", "usage_limit", "operator", "mesh liveness watch"):
            self.assertIn(want, text)
        self.assertNotIn("/" + "home" + "/", text)

    def test_a_second_pass_on_the_same_facts_alerts_nothing(self):
        self.stall()
        sent = len(self.world.sent)
        self.once(liveness.iso(NOW_S + 120))
        self.assertEqual((len(self.alerts()), len(self.world.sent)), (1, sent))

    def test_live_again_then_stalled_again_is_a_new_episode_with_a_new_ref(self):
        self.stall()
        self.age(-30)  # the transcript moves 30 min after NOW: live again
        self.once(liveness.iso(NOW_S + 30 * MIN + 60))
        self.assertEqual(len(self.alerts()), 1)
        self.once(liveness.iso(NOW_S + 55 * MIN))  # quiet for 25 min since
        self.assertEqual(len(self.alerts()), 2)
        refs = [m[m.index("--message-ref") + 1] for m in self.world.sent]
        self.assertEqual(len(set(refs)), 2)

    def test_an_already_flagged_pane_is_not_toggled_and_clear_is_never_called(self):
        self.world.flags["%5"] = "busy"  # Q11: 'reply' is toggled now; busy or an operator flag never is
        self.stall()
        self.assertEqual(self.world.flags["%5"], "busy")
        self.assertEqual(self.alerts()[0]["attention_skipped"], "busy")  # ruling Q9: the state, not toggled
        self.assertTrue(self.alerts()[0]["pm_sent"])
        self.assertFalse([a for a in self.world.argv if a[1:3] == ["attention", "toggle"]])
        self.assertFalse([a for a in self.world.argv if "clear" in a])

    def test_a_failing_attention_list_is_recorded_and_the_rest_goes_on(self):
        self.world.fail.add("projmux attention list")
        self.stall()
        [line] = self.alerts()
        self.assertTrue(line["attention_skipped"])
        self.assertTrue(line["pm_sent"])

    def test_no_pinned_pm_skips_the_message_and_records_it(self):
        from dataclasses import replace

        with self.store.locked() as txn:
            txn.commit(replace(txn.doc, pm_uid=None))
        self.stall()
        [line] = self.alerts()
        self.assertEqual((line["pm_sent"], line["pm_skipped"]), (False, "no_pinned_pm"))
        self.assertEqual(self.world.sent, [])

    def test_slack_only_when_the_bridge_and_both_env_keys_exist(self):
        bridge = self.root / "scripts" / "slack" / "slack_bridge.py"
        bridge.parent.mkdir(parents=True)
        bridge.write_text("# bridge\n", encoding="utf-8")
        (self.root / ".env").write_text("SLACK_BOT_TOKEN=x\n", encoding="utf-8")  # one key only: not set up
        self.stall()
        self.assertNotIn("slack", self.alerts()[0])
        self.assertFalse([a for a in self.world.argv if "slack_bridge.py" in " ".join(a)])

    def test_slack_send_through_a_0600_temp_file_under_mesh_that_is_deleted(self):
        bridge = self.root / "scripts" / "slack" / "slack_bridge.py"
        bridge.parent.mkdir(parents=True)
        bridge.write_text("# bridge\n", encoding="utf-8")
        secret = "value-" + "never-shown"
        (self.root / ".env").write_text(f"SLACK_BOT_TOKEN={secret}\nSLACK_CHANNEL_ID={secret}\n", encoding="utf-8")
        self.stall()
        [line] = self.alerts()
        self.assertEqual(line["slack"], "sent")
        [argv] = [a for a in self.world.argv if "slack_bridge.py" in " ".join(a)]
        self.assertEqual(argv[:3], ["python3", "scripts/slack/slack_bridge.py", "send"])
        self.assertTrue(argv[3].startswith(".mesh/") and not Path(argv[3]).name.startswith(".env"))
        self.assertEqual(self.world.slack_mode, "0o600")
        self.assertFalse((self.root / argv[3]).exists())
        self.assertNotIn(secret, self.world.slack_text)
        self.assertNotIn(secret, self.store.events_path.read_text(encoding="utf-8"))

    def test_a_failing_slack_send_is_quiet_and_recorded(self):
        bridge = self.root / "scripts" / "slack" / "slack_bridge.py"
        bridge.parent.mkdir(parents=True)
        bridge.write_text("# bridge\n", encoding="utf-8")
        (self.root / ".env").write_text("SLACK_BOT_TOKEN=a\nSLACK_CHANNEL_ID=b\n", encoding="utf-8")
        self.world.fail.add("python3 scripts/slack/slack_bridge.py")
        self.stall()
        self.assertEqual(self.alerts()[0]["slack"], "failed")
        self.assertFalse(list((self.root / ".mesh").glob("liveness-alert-*")))

    def test_three_blind_passes_alert_watch_blind_once(self):
        self.world.fail.add("projmux describe agent")
        self.world.fail.add("tmux -L projmux capture-pane")
        for k in range(4):
            self.once(liveness.iso(NOW_S + k * 120))
        blind = [x for x in self.alerts() if x["cause"] == "watch_blind"]
        self.assertEqual(len(blind), 1)
        self.assertEqual(len([x for x in self.store.event_lines() if x["type"] == "liveness_unknown"]), 4)


class W5OnceHoldsNoState(OnceCase):
    def test_once_writes_only_events_lines_and_never_state(self):
        before = self.store.state_path.read_bytes()
        files = sorted(p.name for p in (self.root / ".mesh").iterdir())
        self.stall()
        self.assertEqual(self.store.state_path.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in (self.root / ".mesh").iterdir()), sorted({*files, "events.jsonl"}))
        types = {x["type"] for x in self.store.event_lines()}
        self.assertLessEqual(types, {"liveness_seen", "liveness_unknown", "stall_alert"})

    def test_every_process_once_starts_is_on_the_read_only_allowlist_plus_toggle_send_and_slack(self):
        bridge = self.root / "scripts" / "slack" / "slack_bridge.py"
        bridge.parent.mkdir(parents=True)
        bridge.write_text("# bridge\n", encoding="utf-8")
        (self.root / ".env").write_text("SLACK_BOT_TOKEN=a\nSLACK_CHANNEL_ID=b\n", encoding="utf-8")
        self.stall()
        seen_prefixes = set()
        for argv in self.world.argv:
            names = [Path(argv[0]).name, *argv[1:]]
            match = next((a for a in ALLOWED if tuple(names[: len(a)]) == a), None)
            self.assertIsNotNone(match, argv)
            seen_prefixes.add(match)
            for word in FORBIDDEN_WORDS:
                self.assertFalse(any(word in x for x in names[:4]), argv)
            if "set-option" in names:
                self.assertEqual(names[-2:] if "-u" not in names else names[-1:],
                                 ["@mesh_stall", names[-1]] if "-u" not in names else ["@mesh_stall"])  # fmt: skip
        self.assertEqual(seen_prefixes, set(ALLOWED))  # the test exercised every allowed call

    def test_the_cli_once_prints_a_summary_and_exits_0(self):
        import contextlib
        import io
        from unittest import mock

        from mesh import cli

        out = io.StringIO()
        env = {**self.env, "CLAUDE_PROJECT_DIR": str(self.root)}
        with mock.patch("mesh.runner.run", self.world.run), contextlib.redirect_stdout(out):
            code = cli.main(["liveness", "--once"], env)
        self.assertEqual(code, 0)
        summary = json.loads(out.getvalue())
        self.assertEqual(sorted(summary), ["alerts", "lines", "rows"])


class NoRecoveryInTheCode(unittest.TestCase):
    """W4: the watch never types, resumes, relaunches, answers or clears. Parsed, not grepped: the identifiers called
    and every string in a list literal (an argv) of mesh/liveness.py."""

    def test_no_forbidden_call_or_argv_word(self):
        import ast

        tree = ast.parse((ROOT / "mesh" / "liveness.py").read_text(encoding="utf-8"))
        called = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                f = node.func
                called.add(f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", ""))
        for bad in ("type_literal", "enter", "clear_line", "popup", "send_keys", "clear", "resume", "relaunch",
                    "attention_clear", "answer"):  # fmt: skip
            self.assertNotIn(bad, called)
        for node in ast.walk(tree):
            if isinstance(node, ast.List):  # an argv is a list; the classifier's label tuples are not argv
                for el in node.elts:
                    if isinstance(el, ast.Constant) and isinstance(el.value, str):
                        for word in FORBIDDEN_WORDS:
                            self.assertNotIn(word, el.value.lower(), el.value)

    def test_the_projmux_attention_adapter_has_no_clear(self):
        from mesh import projmux

        self.assertFalse([n for n in dir(projmux.Projmux) if "clear" in n])



# ================================================================ W8: `mesh liveness install|uninstall` (ruling Q6)
class FakeSystemctl:
    """The only runner the install tests use: records argv, answers systemctl. Never the real systemctl."""

    def __init__(self, usable: bool = True):
        self.usable, self.argv = usable, []

    def __call__(self, argv, timeout=None, cwd=None, env=None):
        from mesh.runner import Result

        self.argv.append(list(argv))
        if argv[:1] != ["systemctl"]:
            return Result(2, "", "unexpected program")
        return Result(0 if self.usable else 1, "", "")


class W8Case(unittest.TestCase):
    def setUp(self):
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = self.base / "proj"
        (self.root / ".mesh" / "bin").mkdir(parents=True)
        (self.root / ".mesh" / "bin" / "mesh").write_text("#!/bin/sh\n", encoding="utf-8")
        self.xdg = self.base / "xdg"
        self.secret = "do-not-" + "embed-me"
        # Q9: fake tool dirs; the temp-dir refusal is switched off here (the test tree lives under the temp dir) and
        # tested on its own in W8SearchPath
        self.bin_a, self.bin_b, self.empty = self.base / "bin-a", self.base / "bin-b", self.base / "no-tools"
        for d, names in ((self.bin_a, ("python3", "projmux")), (self.bin_b, ("tmux", "git")), (self.empty, ())):
            d.mkdir(mode=0o755)
            d.chmod(0o755)
            for n in names:
                (d / n).write_text("#!/bin/sh\n", encoding="utf-8")
                (d / n).chmod(0o755)
        path = os.pathsep.join(str(d) for d in (self.bin_a, self.empty, self.bin_b))
        self.env = {"HOME": str(self.base / "home"), "XDG_CONFIG_HOME": str(self.xdg), "SOME_TOKEN": self.secret,
                    "PATH": path}  # fmt: skip
        self.unit_dir = self.xdg / "systemd" / "user"
        self.out: list[str] = []
        from unittest import mock

        self.enterContext(mock.patch.object(liveness, "TEMP_ROOTS", ("/nonexistent-temp-root",)))

    def tearDown(self):
        self._tmp.cleanup()

    def install(self, run=None, **kw):
        self.run = run or FakeSystemctl()
        return liveness.install(self.root, self.env, run=self.run, out=self.out.append, **kw)

    def uninstall(self, run=None, **kw):
        self.run = run or FakeSystemctl()
        return liveness.uninstall(self.root, self.env, run=self.run, out=self.out.append, **kw)


class W8Units(W8Case):
    def test_the_unit_names_use_the_durable_root_key(self):
        from mesh import git as mesh_git

        key = mesh_git.durable_root(self.root, self.env).name  # <dir name>-<sha8 of the realpath>
        self.assertEqual(liveness.unit_names(self.root), (f"supervisor-mesh-liveness-{key}.service",
                                                          f"supervisor-mesh-liveness-{key}.timer"))  # fmt: skip

    def test_the_units(self):
        svc, tmr = liveness.unit_names(self.root)
        units = liveness.render_units(self.root, self.env)
        real = os.path.realpath(self.root)
        service, timer = units[svc], units[tmr]
        for want in ("Type=oneshot", f"WorkingDirectory={real}", f"ExecStart={real}/.mesh/bin/mesh liveness --once"):
            self.assertIn(want + "\n", service)
        for want in ("OnBootSec=2min", "OnUnitActiveSec=2min", "Persistent=false", f"Unit={svc}",
                     "WantedBy=timers.target"):  # fmt: skip
            self.assertIn(want + "\n", timer)
        self.assertIn(f"ExecSearchPath={os.path.realpath(self.bin_a)}:{os.path.realpath(self.bin_b)}\n", service)
        for text in (service, timer):
            self.assertNotIn(self.env["PATH"], text)  # never the whole PATH
            self.assertNotIn(str(self.empty), text)  # a PATH dir holding no tool is left out
            self.assertNotIn("Environment", text)
            self.assertNotIn(self.secret, text)
            self.assertNotIn("<", text)  # every placeholder filled

    def test_the_templates_are_placeholders_only(self):
        for name in ("liveness.service", "liveness.timer"):
            text = (ROOT / "templates" / "systemd" / name).read_text(encoding="utf-8")
            self.assertIn("<", text)
            self.assertNotIn("/" + "home" + "/", text)
            self.assertNotIn("supervisor-mesh-liveness-", text)  # the unit name is filled in, never baked


class W8Install(W8Case):
    def test_without_yes_it_prints_both_units_and_stops(self):
        self.assertEqual(self.install(), 0)
        printed = "\n".join(self.out)
        for name, text in liveness.render_units(self.root, self.env).items():
            self.assertIn(name, printed)
            self.assertIn(text, printed)
        self.assertEqual(self.run.argv, [])
        self.assertFalse(self.unit_dir.exists())

    def test_dry_run_with_yes_prints_only(self):
        self.assertEqual(self.install(yes=True, dry_run=True), 0)
        self.assertEqual(self.run.argv, [])
        self.assertFalse(self.unit_dir.exists())

    def test_yes_writes_both_units_then_reloads_and_enables_the_timer(self):
        svc, tmr = liveness.unit_names(self.root)
        self.assertEqual(self.install(yes=True), 0)
        self.assertEqual(self.run.argv, [["systemctl", "--user", "show-environment"],
                                         ["systemctl", "--user", "daemon-reload"],
                                         ["systemctl", "--user", "enable", "--now", tmr]])  # fmt: skip
        units = liveness.render_units(self.root, self.env)
        for name in (svc, tmr):
            self.assertEqual((self.unit_dir / name).read_text(encoding="utf-8"), units[name])
        self.assertTrue(liveness.units_installed(self.root, self.env))

    def test_systemd_absent_is_refused_and_nothing_is_written(self):
        with self.assertRaises(liveness.LivenessRefused) as cm:
            self.install(run=FakeSystemctl(usable=False), yes=True)
        self.assertEqual(cm.exception.code, "systemd_absent")
        self.assertFalse(self.unit_dir.exists())

    def test_a_missing_launcher_is_refused_on_yes(self):
        (self.root / ".mesh" / "bin" / "mesh").unlink()
        with self.assertRaises(liveness.LivenessRefused) as cm:
            self.install(yes=True)
        self.assertEqual(cm.exception.code, "launcher_missing")

    def test_a_project_path_with_shell_or_systemd_special_characters_is_refused(self):
        for bad in ("a b", "a'b", 'a"b', "a$b", "a`b", "a;b", "a&b", "a|b", "a%b", "a\\b", "a\nb", "a*b", "a@b"):
            with self.subTest(repr(bad)):
                root = self.base / bad
                (root / ".mesh" / "bin").mkdir(parents=True)
                with self.assertRaises(liveness.LivenessRefused) as cm:
                    liveness.install(root, self.env, run=FakeSystemctl(), out=self.out.append, dry_run=True)
                self.assertEqual(cm.exception.code, "unsafe_path")

    def test_uninstall_disables_removes_and_reloads(self):
        self.install(yes=True)
        svc, tmr = liveness.unit_names(self.root)
        self.assertEqual(self.uninstall(dry_run=True), 0)  # the plan only
        self.assertEqual(self.run.argv, [])
        self.assertTrue((self.unit_dir / tmr).exists())
        self.assertEqual(self.uninstall(yes=True), 0)
        self.assertEqual(self.run.argv, [["systemctl", "--user", "show-environment"],
                                         ["systemctl", "--user", "disable", "--now", tmr],
                                         ["systemctl", "--user", "daemon-reload"]])  # fmt: skip
        self.assertFalse((self.unit_dir / svc).exists() or (self.unit_dir / tmr).exists())
        self.assertFalse(liveness.units_installed(self.root, self.env))


class W8OperatorOnly(W8Case):
    def test_no_mcp_tool_installs(self):
        names = list(tools.REGISTRY)
        self.assertFalse([n for n in names if "liveness" in n or n in ("install", "uninstall")])
        self.assertNotIn("liveness.install", (ROOT / "mesh" / "tools.py").read_text(encoding="utf-8"))
        self.assertNotIn("liveness.uninstall", (ROOT / "mesh" / "tools.py").read_text(encoding="utf-8"))

    def test_the_hint_is_operator_only_and_in_the_catalogue(self):
        from mesh import hints

        self.assertIn(hints.LIVENESS_INSTALL, hints.catalogue())
        self.assertTrue(hints.LIVENESS_INSTALL.operator_only)
        self.assertIn(".mesh/bin/mesh liveness install", hints.LIVENESS_INSTALL.text)

    def test_the_skills_name_the_operator_step_and_what_an_alert_means(self):
        init_md = (ROOT / "skills" / "init" / "SKILL.md").read_text(encoding="utf-8")
        run_md = (ROOT / "skills" / "run" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn(".mesh/bin/mesh liveness install", init_md)
        self.assertIn("--yes", init_md)
        self.assertIn("stall_alert", run_md)
        self.assertIn("the operator recovers", run_md)

    def test_the_cli_prints_without_yes_and_a_refusal_exits_1(self):
        import contextlib
        import io
        from unittest import mock

        from mesh import cli

        env = {**self.env, "CLAUDE_PROJECT_DIR": str(self.root)}
        out, err = io.StringIO(), io.StringIO()
        never = mock.Mock(side_effect=AssertionError("no process without --yes"))
        with mock.patch("mesh.runner.run", never), contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["liveness", "install"], env), 0)
        self.assertIn("OnUnitActiveSec=2min", out.getvalue())
        with mock.patch("mesh.runner.run", FakeSystemctl(usable=False)), contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["liveness", "install", "--yes"], env), 1)
        self.assertIn("systemd_absent", err.getvalue())


class W8StatusHint(W3Case):
    def test_next_names_the_install_while_a_watched_lead_has_no_timer(self):
        self.lead(IDLE, transcript_age_min=1)
        ids = [e["id"] for e in self.status()["next"]]
        self.assertIn("liveness.install", ids)
        unit_dir = Path(self.p.env()["HOME"]) / ".config" / "systemd" / "user"
        unit_dir.mkdir(parents=True)
        (unit_dir / liveness.unit_names(self.p.root)[1]).write_text("x", encoding="utf-8")
        self.assertNotIn("liveness.install", [e["id"] for e in self.status()["next"]])



class W8SearchPath(W8Case):
    """Ruling Q9: ExecSearchPath= holds only the directories of the tools the --once path runs, each one checked."""

    def test_exactly_the_tool_dirs_in_tool_order_deduplicated(self):
        self.assertEqual(liveness.search_path(self.env), [os.path.realpath(self.bin_a), os.path.realpath(self.bin_b)])
        self.assertEqual(liveness.ONCE_TOOLS, ("python3", "projmux", "tmux", "git"))

    def test_the_line_is_printed_with_the_units_on_a_dry_run(self):
        self.install(dry_run=True)
        self.assertIn("ExecSearchPath=", "\n".join(self.out))

    def test_a_missing_tool_is_refused_naming_it(self):
        (self.bin_b / "tmux").unlink()
        with self.assertRaises(liveness.LivenessRefused) as cm:
            self.install(dry_run=True)
        self.assertEqual(cm.exception.code, "tool_missing")
        self.assertIn("tmux", str(cm.exception))

    def test_tmp_mnt_scratchpad_and_writable_dirs_are_refused(self):
        from unittest import mock

        for bad in ("/mnt/c/tools", "/opt/x/scratchpad/bin", "/var/claude-1000/s/1/scratchpad"):
            with self.subTest(bad):
                with self.assertRaises(liveness.LivenessRefused) as cm:
                    liveness.check_tool_dir(bad)
                self.assertEqual(cm.exception.code, "unsafe_tool_dir")
        with mock.patch.object(liveness, "TEMP_ROOTS", ("/tmp",)):
            with self.assertRaises(liveness.LivenessRefused) as cm:
                liveness.check_tool_dir("/tmp/tools/bin")
            self.assertEqual(cm.exception.code, "unsafe_tool_dir")
        for mode in (0o777, 0o775, 0o757):
            with self.subTest(oct(mode)):
                self.bin_b.chmod(mode)
                with self.assertRaises(liveness.LivenessRefused) as cm:
                    self.install(dry_run=True)
                self.assertEqual(cm.exception.code, "unsafe_tool_dir")
        self.bin_b.chmod(0o755)

    def test_a_scratch_tree_under_the_temp_dir_is_refused(self):
        from unittest import mock

        with mock.patch.object(liveness, "TEMP_ROOTS", ("/var/tmpx",)):
            with self.assertRaises(liveness.LivenessRefused):
                liveness.check_tool_dir("/var/tmpx/claude-1000/bin")



# ================================================================ WO-0076: the rework after QA's live run (WO-0074)
class F1JustFinishedTurn(unittest.TestCase):
    """QA: a lead that had just finished a turn (transcript fresh, screen settled) alerted at about 2N, because no
    liveness_seen line was written while the transcript was fresh and the first quiet pass took the screen as a
    first sight. Passes every 2 min, N = 5."""

    def test_the_stall_fires_at_the_last_real_change_plus_n_plus_at_most_one_pass(self):
        cfg = LivenessConfig(stall_after_min=5)
        t0 = NOW_S - 60 * MIN  # the turn ends: the last transcript write, the screen settles
        hist: list[dict] = []
        fired = None
        seen_lines = 0
        for k in range(10):
            now = t0 + (1 + 2 * k) * MIN  # the first pass 1 min after the turn, then every 2 min
            p = liveness.decide([facts(transcript_mtime=t0)], hist, liveness.iso(now), cfg)
            mine = [x for x in p.lines if x.get("type") == "liveness_seen"]
            self.assertLessEqual(len(mine), 1)  # one line per lead per pass, at most
            seen_lines += len(mine)
            hist.extend(p.lines)
            if p.due and fired is None:
                fired = now
                hist.extend({"type": "stall_alert", "lead_uid": "be-uid", "item_ids": d["item_ids"],
                             "cause": d["cause"], "sha256": d["sha256"], "at": liveness.iso(now)} for d in p.due)
        self.assertIsNotNone(fired)
        self.assertLessEqual(fired - t0, 5 * MIN + 2 * MIN)  # last real change + N + one pass
        self.assertEqual(seen_lines, 1)  # the settled screen is recorded once, on the first (fresh) pass

    def test_a_changing_screen_while_the_files_are_fresh_is_recorded_each_time_it_changes(self):
        a, b = fixture("idle-prompt.txt"), fixture("dialog-trust.txt")
        hist: list[dict] = []
        for k, screen in enumerate((a, a, b, b, a)):
            now = NOW_S + k * 2 * MIN
            p = liveness.decide([facts(transcript_mtime=now - 30, screen=screen)], hist, liveness.iso(now), CFG)
            hist.extend(p.lines)
        self.assertEqual([x["sha256"] for x in hist], [liveness.screen_sha256(s) for s in (a, b, a)])


class F4AndDraft(unittest.TestCase):
    def test_the_picker_footer_forms_match_case_insensitively(self):
        base = fixture("dialog-resume-picker.txt")
        for old, new in (("enter to resume", "Enter To Resume"), ("esc to close", "ESC TO CLOSE")):
            with self.subTest(new):
                self.assertEqual(liveness.cause(base.replace(old, new))[0], "dialog")
        for form in ("  Resume Session (2 of 9)", "  ⌕ Type to search", "  enter to resume", "  esc to close"):
            with self.subTest(form):
                self.assertEqual(liveness.cause("some output\n\n" + form + "\n")[0], "dialog")

    def test_the_lowercase_menu_footer_is_a_dialog(self):
        self.assertEqual(liveness.cause("  ❯ Install for you\n    Not now\n\n  enter to select · esc to go back\n")[0],
                         "dialog")  # fmt: skip

    def test_a_draft_box_is_idle_prompt_with_the_draft_flag_never_empty(self):
        screen = fixture("idle-draft-box.txt")
        self.assertTrue(liveness.draft(screen))
        for name in ("idle-prompt.txt", "dialog-resume-picker.txt", "usage-limit-footer.txt", "unknown-shell.txt"):
            self.assertFalse(liveness.draft(fixture(name)), name)
        row, _ = liveness.assess(facts(screen=screen), [seen(liveness.screen_sha256(screen), 30 * MIN)], NOW_S, CFG)
        self.assertEqual((row["state"], row["cause"], row["draft"]), ("stalled", "idle_prompt", True))
        self.assertNotIn("unsent example draft", row["cause_line"])  # the matched line is the rule, not the draft

    def test_a_limit_footer_under_a_draft_box_still_wins(self):
        screen = fixture("idle-draft-box.txt").replace("⏵⏵ auto mode on (shift+tab to cycle)",
                                                       "Usage limit reached · resets 3pm")  # fmt: skip
        self.assertEqual(liveness.cause(screen)[0], "usage_limit")

    def test_pane_command_classify_is_unchanged_on_the_new_fixtures(self):
        from mesh import tmux

        self.assertEqual(tmux.RULE_RE.pattern, r"^\s*[─━╭╰]{8,}")  # shared with pane_command: not widened
        self.assertIsNone(tmux._box_span(fixture("idle-draft-box.txt").split("\n")))


class F3PmMessage(OnceCase):
    def test_the_exact_send_argv(self):  # Q12: the argv the lead probes live
        from mesh import projmux

        self.assertEqual(projmux.send_argv("pm-uid", "pm-uid", "TEXT", "mesh-liveness-0123456789abcdef"),
                         ["agent", "message", "send", "uid:pm-uid", "--source", "uid:pm-uid",
                          "--message-ref", "mesh-liveness-0123456789abcdef", "--", "TEXT"])  # fmt: skip
        self.stall()
        [argv] = [a for a in self.world.argv if a[1:4] == ["agent", "message", "send"]]
        text, ref = argv[-1], argv[argv.index("--message-ref") + 1]
        self.assertEqual(argv, ["projmux", *projmux.send_argv("pm-uid", "pm-uid", text, ref)])

    def test_a_failed_send_records_a_fixed_error_class_never_text(self):
        from mesh.runner import Result

        cases = (
            (Result(1, "", "agent message send: source authority unavailable: not inside a managed Agent Pane"),
             "source_unavailable"),
            (Result(1, "{ref}\trefused\ttarget-busy\t"), "refused"),
            (Result(1, "{ref}\texpired\tturn-ended\t"), "expired"),
            (Result(1, "{ref}\tstale\troute-stale\t"), "stale"),
            (Result(1, "{ref}\tfailed\twrite-error\t"), "failed"),
            (Result(None, "", "", timed_out=True), "unavailable"),
            (Result(1, "", "something else entirely"), "failed"),
        )  # fmt: skip
        for res, want in cases:
            with self.subTest(want):
                self.tearDown()
                self.setUp()
                self.world.send_result = res
                self.stall()
                [line] = self.alerts()
                self.assertEqual((line["pm_sent"], line["pm_error"]), (False, want))
                self.assertIn(line["pm_error"], liveness.PM_ERRORS)

    def test_a_delivered_message_has_no_error(self):
        self.stall()
        self.assertNotIn("pm_error", self.alerts()[0])

    def test_the_message_is_a_coordination_envelope_never_an_operator_event(self):
        """Q10: projmux delivers a peer message into the PM pane as a coordination envelope; the PM-pane hook's
        operator_prompt (the gate of cli.record_event / pin.hook_decision) never records it."""
        from mesh import cli

        self.stall()
        text = self.world.sent[0][self.world.sent[0].index("--") + 1]
        envelope = {"kind": "projmux-coordination", "from": "uid:pm-uid", "source": "claimed", "body": text}
        for prompt in (json.dumps(envelope), json.dumps(envelope, indent=2)):
            payload = {"hook_event_name": "UserPromptSubmit", "session_id": "s-1", "prompt": prompt}
            self.assertIsNone(cli.operator_prompt(payload))


class F2NoTmuxAndMarker(OnceCase):
    def setUp(self):
        super().setUp()
        self.env = {**self.env, "TMUX": "/tmp/tmux-0/default,1,2", "TMUX_PANE": "%9",
                    "PMX_INTERNAL_ACTIVATION_PANE_UID": "p-x"}  # fmt: skip

    def projmux_envs(self):
        return [(a, e) for a, e in self.world.envs if Path(a[0]).name == "projmux"]

    def test_no_projmux_call_relies_on_the_callers_tmux_and_attention_names_the_projmux_socket(self):
        self.stall()
        for argv, env in self.projmux_envs():
            self.assertNotIn("TMUX_PANE", env, argv)
            self.assertFalse([k for k in env if k.startswith("PMX_INTERNAL_")], argv)
            if argv[1] == "attention":
                self.assertEqual(env["TMUX"], SOCKET + ",0,0", argv)
            else:
                self.assertNotIn("TMUX", env, argv)
        self.assertEqual(self.alerts()[0]["attention_after"], "reply")

    def test_the_socket_follows_tmux_tmpdir(self):
        from mesh import projmux

        self.assertEqual(projmux.projmux_socket({"TMUX_TMPDIR": "/run/user/7/"}),
                         f"/run/user/7/tmux-{os.getuid()}/projmux")  # fmt: skip
        self.assertEqual(projmux.projmux_socket({}), SOCKET)

    def test_the_marker_is_set_on_alert_and_only_it_is_cleared_when_live_again(self):
        self.world.options["%5"] = {"@projmux_attention_state": "x", "@other": "y"}
        self.stall()
        self.assertEqual(self.world.options["%5"]["@mesh_stall"], "usage_limit")
        self.assertTrue(self.alerts()[0]["marker"])
        toggles = len([a for a in self.world.argv if a[1:3] == ["attention", "toggle"]])
        self.age(-10)  # the transcript moves: live again
        self.world.screen = fixture("idle-prompt.txt")
        self.once(liveness.iso(NOW_S + 10 * MIN + 60))
        self.assertNotIn("@mesh_stall", self.world.options["%5"])
        self.assertEqual(self.world.options["%5"], {"@projmux_attention_state": "x", "@other": "y"})
        self.assertEqual(len([a for a in self.world.argv if a[1:3] == ["attention", "toggle"]]), toggles)
        cleared = [x for x in self.store.event_lines() if x.get("marker_cleared")]
        self.assertEqual(len(cleared), 1)
        unsets = len([a for a in self.world.argv if "-u" in a])
        self.once(liveness.iso(NOW_S + 12 * MIN + 60))  # already cleared: no second unset
        self.assertEqual(len([a for a in self.world.argv if "-u" in a]), unsets)

    def test_only_empty_is_toggled_and_read_back_and_reply_is_skipped_with_the_marker_set(self):
        # Q12: toggle only from "" (projmux sets "reply"); "reply" is already visible: skipped, @mesh_stall still set
        self.world.flags["%5"] = ""
        self.stall()
        [line] = self.alerts()
        self.assertEqual((line["attention_before"], line["attention_after"]), ("", "reply"))
        self.assertNotIn("attention_failed", line)
        self.assertEqual(len([a for a in self.world.argv if a[1:3] == ["attention", "list"]]), 2)  # read, read back
        self.tearDown()
        self.setUp()
        self.world.flags["%5"] = "reply"
        self.stall()
        [line] = self.alerts()
        self.assertEqual(line["attention_skipped"], "reply")
        self.assertNotIn("attention_before", line)
        self.assertEqual(self.world.flags["%5"], "reply")  # never toggled: projmux would clear it
        self.assertFalse([a for a in self.world.argv if a[1:3] == ["attention", "toggle"]])
        self.assertTrue(line["marker"])
        self.assertEqual(self.world.options["%5"]["@mesh_stall"], "usage_limit")

    def test_a_read_back_that_is_not_flagged_is_attention_failed_and_never_retoggled_in_the_episode(self):
        from test_mesh_state import contract, item_in

        self.world.flags["%5"] = ""
        self.world.toggle_to = None  # the toggle changes nothing
        self.stall()
        [line] = self.alerts()
        self.assertTrue(line["attention_failed"])
        self.assertEqual((line["attention_before"], line["attention_after"]), ("", ""))
        with self.store.locked() as txn:  # a second item of the same lead joins the same episode
            from dataclasses import replace

            items = dict(txn.doc.items)
            items["WO-0002"] = item_in(Phase.RUNNING, "WO-0002", contract=contract(role="backend"))
            txn.commit(replace(txn.doc, items=items))
        self.once(liveness.iso(NOW_S + 120))
        second = self.alerts()[1]
        self.assertEqual(second["item_ids"], ["WO-0002"])
        self.assertEqual(second["attention_skipped"], "failed_earlier")
        self.assertEqual(len([a for a in self.world.argv if a[1:3] == ["attention", "toggle"]]), 1)

    def test_an_operator_flagged_pane_is_untouched(self):
        self.world.flags["%5"] = "operator-state"  # any state but "" / reply (projmux has busy; see the hand-back)
        before = dict(self.world.flags)
        self.stall()
        self.assertEqual(self.world.flags, before)
        self.assertFalse([a for a in self.world.argv if a[1:3] == ["attention", "toggle"]])
        self.assertEqual(self.alerts()[0]["attention_skipped"], "operator-state")
        for argv in self.world.argv:
            if "set-option" in argv:
                self.assertIn("@mesh_stall", argv)
                self.assertFalse([x for x in argv if x.startswith("@projmux")])


if __name__ == "__main__":
    unittest.main()
