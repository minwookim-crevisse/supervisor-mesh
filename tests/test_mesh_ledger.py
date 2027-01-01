"""WO-0098 F4: the rule ledger of docs/designs/mesh-on-orca.md section 11 as data (`mesh/ledger.py`): a CSV file, one
row per rule; a validator; a converter from a markdown table ledger with a column map. Fixtures are invented here."""

import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _helpers import ROOT

sys.path.insert(0, str(ROOT))
from mesh import ledger  # noqa: E402

CLI = ROOT / "mesh" / "cli.py"

GOOD = {
    "id": "BR-PAY-1",
    "statement": "A refund never exceeds the paid amount.",
    "kind": "constraint",
    "enforced_at": "function;test",
    "on_violation": "refuse",
    "grounded_in": "DEC-0003",
    "case": "refund 5 of 10 passes; refund 11 of 10 is refused",
    "status": "accepted",
    "enforcement_state": "confirmed",
    "class": "A",
    "review_trigger": "a new payment provider",
}


def csv_text(rows, columns=ledger.COLUMNS):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(columns), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def row(**change):
    return {**GOOD, **change}


MD = """# Rules

## Payments
| No | Rule | Kind | Where | On breach | Basis | When |
|---|---|---|---|---|---|---|
| BR-PAY-1 | A refund never exceeds the paid amount. | C | fn, check | stop | DEC-0003 | always |
| BR-PAY-2 | Amounts are shown in whole cents. | D | manual | — | interview 2026-01-02 | always |
| BR-PAY-3 | A price is net of tax \\| gross shown. | D | fn | — |  | always |
| BR-PAY-4 | Totals add up. | X | fn | stop | DEC-0004 | always |
| BR-PAY-5 | too | few | cells |
| BR-PAY-1 | A duplicate id. | C | fn | stop | DEC-0005 | always |
| BR-PAY-6 | Exports use a generator. | C | generator | stop | DEC-0006 | always |

Text between tables.

| No | Rule | Basis |
|---|---|---|
| BR-NET-1 | Backups run nightly. | incident 2026-01-03 |
"""
COLUMNS = {"No": "id", "Rule": "statement", "Kind": "kind", "Where": "enforced_at", "On breach": "on_violation",
           "Basis": "grounded_in"}  # fmt: skip
VALUES = {
    "kind": {"C": "constraint", "D": "definition"},
    "enforced_at": {"fn": "function", "check": "gate", "manual": "procedure"},
    "on_violation": {"stop": "refuse"},
    "enforcement_state": {"always": "confirmed"},
}
DEFAULTS = {"status": "accepted"}
WHEN = {**COLUMNS, "When": "enforcement_state"}


class ValidatorTests(unittest.TestCase):
    def check(self, text, previous=None):
        return ledger.validate_text(text, previous)

    def test_a_good_ledger_passes_and_the_summary_counts_procedure_and_no_case(self):
        text = csv_text(
            [
                GOOD,
                row(id="BR-PAY-2", enforced_at="procedure", case="judgment_only", on_violation=""),
                row(id="BR-PAY-3", case=""),  # a row taken over from an existing ledger: no case, not a failure
            ]
        )
        report = self.check(text)
        self.assertEqual(report.errors, [])
        self.assertEqual((report.rows, report.procedure, report.no_case), (3, 1, 1))
        self.assertEqual(report.summary(), "ledger: 3 rows, 1 procedure, 1 no case, 0 removed, 0 errors")

    def test_status_is_the_decision_and_enforcement_state_is_separate_and_required(self):
        self.assertEqual(ledger.COLUMNS.index("enforcement_state"), ledger.COLUMNS.index("status") + 1)
        self.assertIn("enforcement_state", ledger.REQUIRED)
        for status in ("proposed", "accepted", "removed"):
            self.assertEqual(self.check(csv_text([row(status=status)])).errors, [], status)
        for state in ("planned", "claimed", "confirmed"):
            self.assertEqual(self.check(csv_text([row(enforcement_state=state)])).errors, [], state)
        self.assertTrue(self.check(csv_text([row(status="confirmed")])).errors)  # a state, not a decision
        self.assertTrue(self.check(csv_text([row(enforcement_state="accepted")])).errors)
        errors = self.check(csv_text([row(enforcement_state="")])).errors
        self.assertTrue(any("enforcement_state" in e for e in errors), errors)

    def test_case_may_be_empty_judgment_only_or_free_text(self):
        for case in ("", "judgment_only", "input 1 passes; input 2 is refused"):
            self.assertEqual(self.check(csv_text([row(case=case)])).errors, [], case)

    def test_no_grounded_in_or_no_enforced_at_fails(self):
        for column in ("grounded_in", "enforced_at"):
            with self.subTest(column=column):
                errors = self.check(csv_text([row(**{column: ""})])).errors
                self.assertTrue(any(column in e for e in errors), errors)

    def test_every_required_column_is_required(self):
        for column in ledger.REQUIRED:
            with self.subTest(column=column):
                self.assertTrue(self.check(csv_text([row(**{column: " "})])).errors)

    def test_values_outside_the_allowed_sets_fail(self):
        for change in (
            {"kind": "rule"},
            {"enforced_at": "function;lint"},
            {"enforced_at": "function;function"},
            {"on_violation": "warn"},
            {"status": "done"},
            {"class": "D"},
            {"id": "RULE-1"},
        ):
            with self.subTest(change=change):
                self.assertTrue(self.check(csv_text([row(**change)])).errors)

    def test_optional_columns_may_be_empty(self):
        report = self.check(csv_text([row(on_violation="", case="", **{"class": "", "review_trigger": ""})]))
        self.assertEqual(report.errors, [])

    def test_a_header_without_a_column_or_with_an_unknown_one_fails(self):
        cols = [c for c in ledger.COLUMNS if c != "status"]
        text = csv_text([{k: v for k, v in GOOD.items() if k != "status"}], columns=cols)
        self.assertTrue(any("status" in e for e in self.check(text).errors))
        text = csv_text([{**GOOD, "owner": "x"}], columns=[*ledger.COLUMNS, "owner"])
        self.assertTrue(any("owner" in e for e in self.check(text).errors))

    def test_a_row_with_the_wrong_number_of_cells_fails(self):
        text = csv_text([GOOD]) + "BR-PAY-9,only two\n"
        self.assertTrue(any("cells" in e for e in self.check(text).errors))

    def test_duplicate_ids_fail(self):
        self.assertTrue(any("duplicate" in e for e in self.check(csv_text([GOOD, GOOD])).errors))

    def test_an_id_is_never_reused_against_the_previous_ledger(self):
        previous = csv_text([GOOD, row(id="BR-PAY-2", status="removed")])
        dropped = csv_text([GOOD])  # BR-PAY-2 deleted instead of kept as removed
        self.assertTrue(any("BR-PAY-2" in e for e in self.check(dropped, previous).errors))
        reused = csv_text([GOOD, row(id="BR-PAY-2", status="proposed")])  # a removed id brought back
        self.assertTrue(any("BR-PAY-2" in e for e in self.check(reused, previous).errors))
        kept = csv_text([GOOD, row(id="BR-PAY-2", status="removed"), row(id="BR-PAY-3")])
        self.assertEqual(self.check(kept, previous).errors, [])

    def test_removed_rows_are_counted(self):
        report = self.check(csv_text([GOOD, row(id="BR-PAY-2", status="removed")]))
        self.assertEqual(report.removed, 1)
        self.assertIn("1 removed", report.summary())


class ConverterTests(unittest.TestCase):
    def convert(self, columns=COLUMNS, values=VALUES):
        return ledger.convert(MD, columns, values)

    def test_fitting_rows_convert_and_the_rest_are_listed_with_their_defect(self):
        result = self.convert()
        self.assertEqual(result.rows, [])  # nothing gives status or enforcement_state: every row lacks them
        self.assertEqual(result.total, 8)  # every table row is accounted for
        self.assertEqual(len(result.rows) + len(result.rejected), result.total)

    def test_defects_by_kind(self):
        result = ledger.convert(MD, WHEN, VALUES, DEFAULTS)
        self.assertEqual([r["id"] for r in result.rows], ["BR-PAY-1", "BR-PAY-2"])
        self.assertEqual([r["status"] for r in result.rows], ["accepted", "accepted"])  # the caller's constant
        self.assertEqual([r["enforcement_state"] for r in result.rows], ["confirmed", "confirmed"])
        self.assertEqual(result.rows[0]["enforced_at"], "function;gate")
        self.assertEqual(result.rows[1]["on_violation"], "")  # a dash is an empty cell
        self.assertEqual(result.rows[1]["enforced_at"], "procedure")
        by_line = {r["line"]: r["defects"] for r in result.rejected}
        self.assertEqual(by_line[8], ["missing:grounded_in"])  # never guessed
        self.assertEqual(by_line[9], ["not_allowed:kind"])
        self.assertEqual(by_line[10], ["cell_count"])
        self.assertEqual(by_line[11], ["duplicate_id"])
        self.assertEqual(by_line[12], ["not_allowed:enforced_at"])
        self.assertEqual(by_line[18], ["missing:enforced_at", "missing:enforcement_state", "missing:kind"])
        self.assertEqual(
            result.defect_counts(),
            {"cell_count": 1, "duplicate_id": 1, "missing:enforced_at": 1, "missing:enforcement_state": 1,
             "missing:grounded_in": 1, "missing:kind": 1, "not_allowed:enforced_at": 1, "not_allowed:kind": 1},
        )  # fmt: skip

    def test_a_default_fills_only_an_empty_cell_and_a_mapped_value_wins(self):
        md = (
            "| No | Rule | Kind | Where | Basis | State | Note |\n|---|---|---|---|---|---|---|\n"
            "| BR-NET-1 | One. | C | fn | DEC-0001 | always | |\n"
            "| BR-NET-2 | Two. | C | fn | DEC-0002 | always | gone |\n"
        )
        columns = {"No": "id", "Rule": "statement", "Kind": "kind", "Where": "enforced_at", "Basis": "grounded_in",
                   "State": "enforcement_state", "Note": "status"}  # fmt: skip
        values = {**VALUES, "status": {"gone": "removed"}}
        result = ledger.convert(md, columns, values, DEFAULTS)
        self.assertEqual([r["status"] for r in result.rows], ["accepted", "removed"])
        self.assertEqual(result.rejected, [])

    def test_every_list_member_is_mapped(self):
        md = (
            "| No | Rule | Kind | Where | Basis | State |\n|---|---|---|---|---|---|\n"
            "| BR-NET-1 | One. | C | fn, manual, check | DEC-0001 | always |\n"
            "| BR-NET-2 | Two. | C | fn, gen | DEC-0002 | always |\n"
            "| BR-NET-3 | Three. | C | fn, lint | DEC-0003 | always |\n"
        )
        columns = {"No": "id", "Rule": "statement", "Kind": "kind", "Where": "enforced_at", "Basis": "grounded_in",
                   "State": "enforcement_state"}  # fmt: skip
        values = {**VALUES, "enforced_at": {**VALUES["enforced_at"], "gen": "function"}}
        result = ledger.convert(md, columns, values, DEFAULTS)
        self.assertEqual([r["enforced_at"] for r in result.rows], ["function;procedure;gate", "function"])
        self.assertEqual(result.rejected, [{"line": 5, "defects": ["not_allowed:enforced_at"]}])  # lint: no guess

    def test_a_bad_defaults_map_is_a_usage_error(self):
        for defaults in ({"owner": "x"}, {"status": 1}, {"id": "BR-NET-1"}, ["status"]):
            with self.subTest(defaults=defaults), self.assertRaises(ValueError):
                ledger.convert(MD, WHEN, VALUES, defaults)

    def test_unmapped_source_columns_are_reported(self):
        result = self.convert()
        self.assertEqual(result.unmapped, ["When"])

    def test_an_escaped_pipe_stays_in_the_cell(self):
        rejected = {r["line"]: r for r in ledger.convert(MD, WHEN, VALUES, DEFAULTS).rejected}
        self.assertNotIn("cell_count", rejected[8]["defects"])

    def test_without_a_value_map_values_are_taken_verbatim(self):
        result = ledger.convert(MD, COLUMNS, None)
        self.assertEqual(result.rows, [])
        self.assertTrue(all("not_allowed:kind" in r["defects"] or "cell_count" in r["defects"]
                            or "missing:kind" in r["defects"] for r in result.rejected))  # fmt: skip

    def test_a_bad_column_map_is_a_usage_error(self):
        for columns in ({"No": "identifier"}, {"No": "id", "Rule": "id"}, {}):
            with self.subTest(columns=columns), self.assertRaises(ValueError):
                ledger.convert(MD, columns, None)

    def test_the_output_validates(self):
        text = ledger.to_csv(ledger.convert(MD, WHEN, VALUES, DEFAULTS).rows)
        self.assertEqual(ledger.validate_text(text).errors, [])
        self.assertEqual(text.splitlines()[0], ",".join(ledger.COLUMNS))


class CliTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def cli(self, *argv):
        cmd = [sys.executable, str(CLI), *argv]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30, cwd=self.tmp)

    def test_validate(self):
        good = self.tmp / "rules.csv"
        good.write_text(csv_text([GOOD]), encoding="utf-8")
        done = self.cli("ledger", "validate", str(good))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("1 rows", done.stdout)
        good.write_text(csv_text([row(grounded_in="")]), encoding="utf-8")
        self.assertEqual(self.cli("ledger", "validate", str(good)).returncode, 1)

    def test_convert(self):
        src = self.tmp / "rules.md"
        src.write_text(MD, encoding="utf-8")
        out = self.tmp / "rules.csv"
        cols, vals, defs = json.dumps(WHEN), json.dumps(VALUES), json.dumps(DEFAULTS)
        args = ["--from", str(src), "--to", str(out), "--columns", cols, "--values", vals, "--defaults", defs]
        done = self.cli("ledger", "convert", *args)
        self.assertEqual(done.returncode, 1, done.stderr)  # some rows do not fit
        report = json.loads(done.stdout)
        self.assertEqual((report["converted"], report["rejected"]), (2, 6))
        self.assertEqual(report["defects"]["duplicate_id"], 1)
        self.assertEqual(self.cli("ledger", "validate", str(out)).returncode, 0)
        again = self.cli("ledger", "convert", "--from", str(src), "--to", str(out), "--columns", cols)
        self.assertEqual(again.returncode, 2)  # an existing ledger is never overwritten
        bad = self.cli("ledger", "convert", "--from", str(src), "--to", str(self.tmp / "x.csv"), "--columns", "[1]")
        self.assertEqual(bad.returncode, 2)

    def test_convert_takes_the_maps_from_files(self):
        """WO-0101 Must 5: a map argument is JSON text when it starts with `{` (after blanks), otherwise a file path."""
        src = self.tmp / "rules.md"
        src.write_text(MD, encoding="utf-8")
        maps = {"columns": WHEN, "values": VALUES, "defaults": DEFAULTS}
        for name, value in maps.items():
            (self.tmp / f"{name}.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
        as_text = ["--columns", json.dumps(WHEN), "--values", json.dumps(VALUES), "--defaults", json.dumps(DEFAULTS)]
        as_files = [arg for name in maps for arg in (f"--{name}", str(self.tmp / f"{name}.json"))]
        relative = [arg for name in maps for arg in (f"--{name}", f"{name}.json")]  # cwd is self.tmp
        padded = ["--columns", "  " + json.dumps(WHEN), "--values", "\n" + json.dumps(VALUES), "--defaults",
                  "\t" + json.dumps(DEFAULTS)]
        runs = {}
        for label, args in (("text", as_text), ("files", as_files), ("relative", relative), ("padded", padded)):
            out = self.tmp / f"{label}.csv"
            done = self.cli("ledger", "convert", "--from", str(src), "--to", str(out), *args)
            self.assertEqual(done.returncode, 1, label + done.stderr)  # some rows do not fit, as in test_convert
            runs[label] = (json.loads(done.stdout), out.read_text(encoding="utf-8"))
        self.assertEqual(runs["files"], runs["text"])
        self.assertEqual(runs["relative"], runs["text"])
        self.assertEqual(runs["padded"], runs["text"])

    def test_a_map_path_that_cannot_be_read_is_a_usage_error(self):
        src = self.tmp / "rules.md"
        src.write_text(MD, encoding="utf-8")
        (self.tmp / "broken.json").write_text("not json", encoding="utf-8")
        (self.tmp / "list.json").write_text("[1]", encoding="utf-8")
        for value in (str(self.tmp / "missing.json"), str(self.tmp / "broken.json"), str(self.tmp), "[1]"):
            out = self.tmp / "never.csv"
            done = self.cli("ledger", "convert", "--from", str(src), "--to", str(out), "--columns", value)
            self.assertEqual(done.returncode, 2, value)
            self.assertFalse(out.exists(), value)
        listed = self.cli("ledger", "convert", "--from", str(src), "--to", str(self.tmp / "l.csv"),
                          "--columns", str(self.tmp / "list.json"))
        self.assertEqual(listed.returncode, 2)  # a file holding JSON that is not an object: the converter refuses it
        self.assertFalse((self.tmp / "l.csv").exists())


if __name__ == "__main__":
    unittest.main()
