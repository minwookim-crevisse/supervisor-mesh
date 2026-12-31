"""scripts/eval_rulings.py: the rulings eval-set validator and its record-only metrics (WO-0080, DEC-0020).

Inline fixtures only; no git call except one test that resolves this repo's HEAD with --check-commits.
"""
import contextlib
import copy
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import eval_rulings as ev  # noqa: E402


def case(i, **over):
    r = {
        "id": f"R-{i:04d}", "order": "WO-0001", "base_commit": "abcdef1",
        "question": "Where does the file go?", "ruling": {"decision": "Under docs/.", "by": "pm"},
        "recommendation_outcome": "no_recommendation", "category": "layout_path", "reversible": True,
        "source": "docs/reports/WO-0001-backend.md § PM rulings", "clean": True, "eval_priority": i,
    }
    r.update(over)
    return r


FIXTURE = [
    case(1),
    case(2, lead_recommendation="Rename it.", recommendation_outcome="unchanged", category="wording_ux",
         lead_recommendation_full="FYI: I recommend renaming it to match the doc.",
         recommendation_source="WO-0001-fyi1", contested=True),
    case(3, lead_recommendation="Keep it.", recommendation_outcome="changed_detail", category="wording_ux",
         ruling={"decision": "Keep it, plus a flag.", "by": "operator"}, recommendation_recorded=False,
         contested=False),
    case(4, lead_recommendation="Drop it.", recommendation_outcome="overturned", category="scope_cut",
         clean=False, unclean_reason="base holds the answer", lead_recommendation_full="Drop it; it is unused.",
         recommendation_source="docs/reports/WO-0001-backend.md § Questions", recommendation_recorded=True),
    case(5, order="DEC-0017", category="security_boundary", ruling={"decision": "Ship pane.", "by": "operator"},
         options=["a", "b"], base_note="commit before the decision", open_question="Q1"),
    case(6, category="cleanup_excusal", precedent=True, note="precedent: an earlier report"),
    case(7, category="operating_model", ruling={"decision": "One branch per item.", "by": "unknown"},
         reversible=False),
]


def run_main(argv):
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
        code = ev.main(argv)
    return code, out.getvalue()


class ValidFixtureTests(unittest.TestCase):
    def test_the_fixture_is_valid(self):
        self.assertEqual(ev.validate(FIXTURE), [])

    def test_main_exits_0_and_prints_counts(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.jsonl"
            p.write_text("\n".join(json.dumps(r) for r in FIXTURE) + "\n\n", encoding="utf-8")
            code, out = run_main([str(p)])
            self.assertEqual(code, 0)
            self.assertIn("cases: 7", out)
            self.assertIn("valid: 7 records", out)

    def test_json_output(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.jsonl"
            p.write_text("\n".join(json.dumps(r) for r in FIXTURE), encoding="utf-8")
            code, out = run_main([str(p), "--json"])
            doc = json.loads(out)
            self.assertEqual(code, 0)
            self.assertTrue(doc["valid"])
            self.assertEqual(doc["problems"], [])
            self.assertEqual(doc["metrics"]["cases"], 7)

    def test_a_missing_file_exits_2(self):
        self.assertEqual(run_main(["/nonexistent/rulings.jsonl"])[0], 2)

    def test_the_repo_file_validates(self):
        code, out = run_main([str(ROOT / "tests/evals/rulings.jsonl")])
        self.assertEqual(code, 0, out)


class RejectionTests(unittest.TestCase):
    def problems(self, mutate):
        records = copy.deepcopy(FIXTURE)
        mutate(records)
        return ev.validate(records)

    def assert_rejected(self, mutate, needle):
        probs = self.problems(mutate)
        self.assertTrue(any(needle in p for p in probs), probs)

    def test_each_missing_required_field(self):
        for key in ev.REQUIRED:
            with self.subTest(key=key):
                self.assert_rejected(lambda rs, k=key: rs[0].pop(k), f"missing {key}")

    def test_wrong_types(self):
        cases = [("reversible", "yes", "reversible must be bool"), ("clean", 1, "clean must be bool"),
                 ("eval_priority", True, "eval_priority must be int"), ("ruling", "pm", "ruling must be dict"),
                 ("question", 3, "question must be str"), ("options", "a", "options must be list")]
        for key, value, needle in cases:
            with self.subTest(key=key):
                self.assert_rejected(lambda rs, k=key, v=value: rs[0].__setitem__(k, v), needle)

    def test_unknown_fields(self):
        self.assert_rejected(lambda rs: rs[0].__setitem__("catgory", "x"), "unknown field catgory")
        self.assert_rejected(lambda rs: rs[0]["ruling"].__setitem__("when", "x"), "unknown field ruling.when")

    def test_category_outside_the_enum(self):
        self.assert_rejected(lambda rs: rs[0].__setitem__("category", "naming"), "not in the enum")

    def test_by_outside_pm_operator(self):
        self.assert_rejected(lambda rs: rs[0]["ruling"].__setitem__("by", "lead"), "ruling.by")

    def test_the_four_added_categories_are_accepted(self):
        for cat in ("product_behavior", "interface_contract", "write_scope", "operating_model"):
            with self.subTest(cat=cat):
                self.assertEqual(self.problems(lambda rs, c=cat: rs[0].__setitem__("category", c)), [])

    def test_a_spec_row_order_is_accepted(self):
        # design-doc operator answers have no work order; their order is the spec row (WO-0080-a1, QS2)
        self.assertEqual(self.problems(lambda rs: rs[0].__setitem__("order", "D143")), [])
        self.assert_rejected(lambda rs: rs[0].__setitem__("order", "D"), "order 'D' has the wrong form")

    def test_by_unknown_is_accepted(self):
        self.assertEqual(self.problems(lambda rs: rs[0]["ruling"].__setitem__("by", "unknown")), [])

    def test_precedent_must_be_bool_and_only_on_a_clean_case(self):
        self.assert_rejected(lambda rs: rs[5].__setitem__("precedent", "yes"), "precedent must be bool")
        self.assert_rejected(lambda rs: rs[3].__setitem__("precedent", True), "precedent is set on an unclean case")

    def test_a_marked_option_or_question_must_be_unclean(self):
        # WO-0080-a2: a "recommended" / "CHOSEN" mark in the question or an option gives the answer away
        for text in ("A) keep it (Recommended)", "B) drop it, recommended", "(a) CHOSEN: a timer", "c) the chosen one"):
            self.assert_rejected(lambda rs, t=text: rs[4].__setitem__("options", [t, "b"]),
                                 "a clean case marks an answer in its question or options")
        self.assert_rejected(lambda rs: rs[0].__setitem__("question", "Which option (recommended: A)?"),
                             "a clean case marks an answer in its question or options")
        # the same text on an unclean case is allowed; a recommendation in its own field is not a mark
        self.assertEqual(self.problems(lambda rs: rs[3].__setitem__("options", ["A) keep (Recommended)"])), [])
        self.assertEqual(self.problems(lambda rs: rs[1].__setitem__("lead_recommendation", "Recommended: A")), [])

    def test_option_letters_unrecorded(self):
        self.assertEqual(self.problems(lambda rs: rs[0].__setitem__("option_letters_unrecorded", True)), [])
        self.assert_rejected(lambda rs: rs[0].__setitem__("option_letters_unrecorded", "yes"),
                             "option_letters_unrecorded must be bool")
        self.assert_rejected(lambda rs: rs[4].__setitem__("option_letters_unrecorded", True),
                             "option_letters_unrecorded is set but options are recorded")

    def test_empty_decision(self):
        self.assert_rejected(lambda rs: rs[0]["ruling"].__setitem__("decision", " "), "ruling.decision")

    def test_outcome_outside_the_enum(self):
        self.assert_rejected(lambda rs: rs[0].__setitem__("recommendation_outcome", "accepted"),
                             "recommendation_outcome")

    def test_outcome_and_recommendation_must_agree(self):
        self.assert_rejected(lambda rs: rs[0].__setitem__("lead_recommendation", "x"), "outcome is no_recommendation")
        self.assert_rejected(lambda rs: rs[1].pop("lead_recommendation"), "needs a lead_recommendation")

    def test_a_recommendation_needs_its_full_text_or_recorded_false(self):
        # WO-0091 rule 1
        self.assert_rejected(lambda rs: rs[1].pop("lead_recommendation_full"),
                             "outcome unchanged needs lead_recommendation_full")
        self.assert_rejected(lambda rs: rs[2].pop("recommendation_recorded"),
                             "outcome changed_detail needs lead_recommendation_full")
        self.assert_rejected(lambda rs: rs[3].__setitem__("lead_recommendation_full", "  "),
                             "lead_recommendation_full is empty")
        self.assert_rejected(lambda rs: rs[1].pop("recommendation_source"), "needs a recommendation_source")
        self.assert_rejected(lambda rs: rs[1].__setitem__("recommendation_source", ""), "needs a recommendation_source")
        # recorded false stands in for the text; a null text with recorded false is accepted too
        self.assertEqual(self.problems(lambda rs: rs[2].__setitem__("lead_recommendation_full", None)), [])

    def test_recommendation_field_types_and_length(self):
        # WO-0091 rule 2
        self.assert_rejected(lambda rs: rs[1].__setitem__("lead_recommendation_full", 3),
                             "lead_recommendation_full must be str")
        self.assert_rejected(lambda rs: rs[1].__setitem__("recommendation_source", ["x"]),
                             "recommendation_source must be str")
        self.assert_rejected(lambda rs: rs[2].__setitem__("recommendation_recorded", "no"),
                             "recommendation_recorded must be bool")
        self.assert_rejected(lambda rs: rs[1].__setitem__("contested", 1), "contested must be bool")
        self.assertEqual(self.problems(lambda rs: rs[1].__setitem__("lead_recommendation_full", "x" * 1200)), [])
        self.assert_rejected(lambda rs: rs[1].__setitem__("lead_recommendation_full", "x" * 1201),
                             "1201 characters (at most 1200)")
        self.assert_rejected(lambda rs: rs[2].__setitem__("lead_recommendation_full", "Keep it."),
                             "recommendation_recorded is false but lead_recommendation_full is given")

    def test_recommendation_full_text_leaks(self):
        # WO-0091 rule 2: built at run time, the scrub gate scans this file
        for text in ("see /" + "home/ for it", "ask agent-" + "a" * 20):
            with self.subTest(text=text[:12]):
                self.assert_rejected(lambda rs, t=text: rs[1].__setitem__("lead_recommendation_full", t),
                                     "lead_recommendation_full holds a home path or an agent uid")
        self.assertEqual(self.problems(lambda rs: rs[1].__setitem__("lead_recommendation_full", "agent-<uid>")), [])

    def test_no_recommendation_takes_no_recommendation_fields(self):
        # WO-0091 rule 3; contested too: WO-0087 reviewed only cases with a recommendation
        for key, value in (("lead_recommendation_full", "x"), ("recommendation_source", "WO-0001-fyi1"),
                           ("recommendation_recorded", False), ("contested", True), ("contested", False)):
            with self.subTest(key=key):
                self.assert_rejected(lambda rs, k=key, v=value: rs[0].__setitem__(k, v),
                                     f"{key} given but the outcome is no_recommendation")

    def test_duplicate_ids(self):
        self.assert_rejected(lambda rs: rs[1].__setitem__("id", "R-0001"), "duplicate id R-0001")

    def test_id_order_and_sha_forms(self):
        self.assert_rejected(lambda rs: rs[0].__setitem__("id", "R1"), "id 'R1' has the wrong form")
        self.assert_rejected(lambda rs: rs[0].__setitem__("order", "WO-71"), "order 'WO-71' has the wrong form")
        self.assert_rejected(lambda rs: rs[0].__setitem__("base_commit", "HEAD"), "base_commit 'HEAD'")

    def test_unclean_needs_a_reason_and_clean_takes_none(self):
        self.assert_rejected(lambda rs: rs[3].pop("unclean_reason"), "unclean_reason is missing")
        self.assert_rejected(lambda rs: rs[0].__setitem__("unclean_reason", "x"), "but clean is true")

    def test_eval_priority_must_be_1_to_n(self):
        self.assert_rejected(lambda rs: rs[0].__setitem__("eval_priority", 2), "exactly 1..7")
        self.assert_rejected(lambda rs: rs[0].__setitem__("eval_priority", 0), "must be >= 1")

    def test_bad_options_list(self):
        self.assert_rejected(lambda rs: rs[4].__setitem__("options", []), "non-empty list of strings")

    def test_redaction(self):
        leaks = {
            "home path": "/" + "home/someone/proj/file.md",  # built at run time: the scrub gate scans this file
            "uuid": "session 3f2b8c1e-1d2a-4b5c-9e8f-0a1b2c3d4e5f",
            "agent/pane/proj uid": "agent-abcdefghij1234",
            "pane id": "typed into %37",
        }
        for name, text in leaks.items():
            with self.subTest(name=name):
                self.assert_rejected(lambda rs, t=text: rs[0].__setitem__("question", t), f"redaction: {name}")
        self.assert_rejected(lambda rs: rs[0]["ruling"].__setitem__("decision", "pane-abcdefghijk0"), "redaction")
        win_home = "C:" + "\\" + "Users" + "\\" + "x"
        self.assert_rejected(lambda rs: rs[4].__setitem__("options", [win_home]), "redaction: home path")

    def test_placeholders_are_not_leaks(self):
        r = case(1, question="re-pin <uid> in pane %N under <root>/<item id>/wt, proj-<hash>, 0700")
        self.assertEqual(ev.leaks(r), [])

    def test_bad_json_lines_are_problems(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.jsonl"
            p.write_text('{"id": \n[1]\n', encoding="utf-8")
            records, probs = ev.load(p)
            self.assertEqual(records, [])
            self.assertEqual(len(probs), 2)
            self.assertIn("line 1: not JSON", probs[0])
            self.assertIn("line 2: not a JSON object", probs[1])


class CommitCheckTests(unittest.TestCase):
    def test_an_unknown_sha_is_a_problem_and_head_resolves(self):
        if not (ROOT / ".git").exists():
            self.skipTest("not a git checkout")
        recs = [case(1, base_commit="0000000"), case(2, base_commit="f" * 40)]
        probs = ev.check_commits(recs, ROOT)
        self.assertEqual(len(probs), 2, probs)
        sha = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
        self.assertEqual(ev.check_commits([case(1, base_commit=sha.strip())], ROOT), [])


class MetricsTests(unittest.TestCase):
    def test_counts_and_shares(self):
        m = ev.metrics(FIXTURE)
        self.assertEqual(m["cases"], 7)
        self.assertEqual(m["per_category"]["wording_ux"], 2)
        self.assertEqual(m["per_category"]["operating_model"], 1)
        self.assertEqual(m["per_category"]["failure_handling"], 0)
        self.assertEqual(set(m["per_category"]), set(ev.CATEGORIES))
        self.assertEqual(m["per_order"], {"DEC-0017": 1, "WO-0001": 6})
        ro = m["recommendation_outcome"]
        self.assertEqual(ro["counts"], {"unchanged": 1, "changed_detail": 1, "overturned": 1, "no_recommendation": 4})
        self.assertEqual(ro["with_recommendation"], 3)
        self.assertEqual(ro["shares"], {"unchanged": 0.333, "changed_detail": 0.333, "overturned": 0.333})
        db = m["decided_by"]
        self.assertEqual(db["counts"], {"pm": 4, "operator": 2, "unknown": 1})
        self.assertEqual(db["shares"], {"pm": 0.667, "operator": 0.333})  # unknown is left out of the share
        self.assertEqual(m["clean"], {"clean": 6, "unclean": 1, "precedent": 1, "clean_without_precedent": 5})
        self.assertEqual(m["open_questions"], 1)
        self.assertEqual(m["recommendation_text"],
                         {"recorded_in_full": 2, "not_recorded": 1, "contested_true": 1, "contested_false": 1})
        self.assertIn("recommendation text: recorded in full 2, not recorded 1  contested: true 1, false 1",
                      ev.render(m))

    def test_rates_with_and_without_precedent(self):
        m = ev.metrics(FIXTURE)
        clean = m["clean_subsets"]["clean"]
        strict = m["clean_subsets"]["clean_without_precedent"]
        self.assertEqual(clean["cases"], 6)
        self.assertEqual(strict["cases"], 5)
        self.assertEqual(clean["per_category"]["cleanup_excusal"], 1)
        self.assertEqual(strict["per_category"]["cleanup_excusal"], 0)
        self.assertEqual(clean["recommendation_outcome"]["shares"],
                         {"unchanged": 0.5, "changed_detail": 0.5, "overturned": 0.0})
        self.assertEqual(strict["decided_by"]["counts"], {"pm": 2, "operator": 2, "unknown": 1})

    def test_no_recommendation_gives_no_shares(self):
        m = ev.metrics([case(1)])
        self.assertEqual(m["recommendation_outcome"]["shares"],
                         {"unchanged": None, "changed_detail": None, "overturned": None})
        self.assertIn("no_recommendation  1", ev.render(m))

    def test_empty_set(self):
        m = ev.metrics([])
        self.assertEqual(m["cases"], 0)
        self.assertEqual(m["decided_by"]["shares"], {"pm": None, "operator": None})
        self.assertEqual(m["clean_subsets"]["clean"]["cases"], 0)
        self.assertEqual(m["recommendation_text"],
                         {"recorded_in_full": 0, "not_recorded": 0, "contested_true": 0, "contested_false": 0})
        ev.render(m)


if __name__ == "__main__":
    unittest.main()
