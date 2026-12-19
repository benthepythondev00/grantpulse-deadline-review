"""Offline checks for the GrantPulse deadline review CLI."""

import csv
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from compare_grantpulse import (  # noqa: E402
    OUTPUT_FIELDS,
    compare,
    read_snapshot,
    run,
    safe_cell,
)

EXAMPLES = HERE / "examples"
BEFORE = EXAMPLES / "grants-before.csv"
AFTER = EXAMPLES / "grants-after.csv"
REVIEW = EXAMPLES / "deadline-review.csv"
STARTER_FILES = (
    ".gitignore",
    "LICENSE",
    "README.md",
    "compare_grantpulse.py",
    "test_compare_grantpulse.py",
    "examples/deadline-review.csv",
    "examples/grants-after.csv",
    "examples/grants-before.csv",
)


def write_csv(path, rows, fields=("opportunity_id", "title", "close_date", "official_url")):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def grant(grant_id, close_date="2027-04-15", title="Sample grant", link=None):
    return {
        "opportunity_id": str(grant_id),
        "title": title,
        "close_date": close_date,
        "official_url": link or f"https://example.org/demo/{grant_id}",
    }


class GrantComparisonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)

    def test_examples_reproduce_exact_checkout_file(self):
        output = self.work / "review.csv"
        rows = run(
            BEFORE,
            AFTER,
            output,
            allow_example_links=True,
        )
        self.assertEqual(len(rows), 8)
        self.assertEqual(output.read_bytes(), REVIEW.read_bytes())
        with output.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            self.assertEqual(tuple(reader.fieldnames or ()), OUTPUT_FIELDS)
            parsed = list(reader)
        self.assertEqual(len(parsed), 8)
        self.assertTrue(all(row["Owner"] == "" for row in parsed))
        self.assertTrue(all(row["Verified on"] == "" for row in parsed))
        self.assertTrue(all(row["Verification note"] == "" for row in parsed))
        self.assertEqual(sum(row["Review"] == "Check" for row in parsed), 6)
        self.assertEqual(sum(row["Review"] == "No change" for row in parsed), 2)

    def test_readme_quick_start_runs_verbatim_in_clean_export(self):
        exported = self.work / "starter"
        exported.mkdir()
        exporter = HERE.parent / "scripts" / "export_grantpulse_starter.py"
        if HERE.name == "grant-comparison" and exporter.is_file():
            result = subprocess.run(
                [sys.executable, str(exporter), str(exported)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            for relative in STARTER_FILES:
                target = exported / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((HERE / relative).read_bytes())
        self.assertEqual(
            tuple(
                sorted(
                    path.relative_to(exported).as_posix()
                    for path in exported.rglob("*")
                    if path.is_file()
                )
            ),
            tuple(sorted(STARTER_FILES)),
        )
        readme = (exported / "README.md").read_text(encoding="utf-8")
        blocks = re.findall(r"```sh\n(.*?)```", readme, flags=re.S)
        quick_start = next(
            block
            for block in blocks
            if "compare_grantpulse.py" in block and "--allow-example-links" in block
        )
        output_match = re.search(r"--output\s+(\S+)", quick_start)
        self.assertIsNotNone(output_match)
        relative_output = output_match.group(1)
        self.assertEqual(relative_output, "examples/deadline-review-quickstart.csv")
        self.assertNotIn(relative_output, STARTER_FILES)
        first = subprocess.run(
            ["sh", "-c", quick_start],
            cwd=exported,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        generated = exported / relative_output
        expected = (exported / "examples" / "deadline-review.csv").read_bytes()
        self.assertEqual(generated.read_bytes(), expected)
        self.assertIn("Wrote 8 review rows", first.stdout)
        self.assertIn("Check: 6, No change: 2", first.stdout)
        second = subprocess.run(
            ["sh", "-c", quick_start],
            cwd=exported,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(second.returncode, 2)
        self.assertIn("File exists", second.stderr)
        self.assertEqual(generated.read_bytes(), expected)

    def test_change_outcomes_and_shared_close_dates_stay_separate(self):
        rows = list(compare(BEFORE, AFTER, allow_example_links=True))
        self.assertEqual(
            [(row["Key"], row["Change"]) for row in rows],
            [
                ("900101", "Earlier date"),
                ("900102", "Later date"),
                ("900103", "Same date"),
                ("900104", "Same date / Title changed"),
                ("900105", "Absent from current export"),
                ("900106", "Date unavailable"),
                ("900107", "Only in current export"),
                ("900108", "Same date"),
            ],
        )
        self.assertEqual(len({row["Key"] for row in rows}), 8)
        self.assertEqual(rows[3]["Review"], "Check")
        self.assertEqual(rows[4]["Previous close date"], "2027-03-18")
        self.assertEqual(rows[4]["Current close date"], "")
        self.assertEqual(rows[6]["Previous close date"], "")
        self.assertEqual(rows[6]["Current close date"], "2027-03-09")
        self.assertIn("not a cancellation", rows[4]["Next step"])

    def test_same_file_has_no_changes(self):
        rows = list(compare(BEFORE, BEFORE, allow_example_links=True))
        self.assertEqual([row["Review"] for row in rows], ["No change"] * 7)

    def test_unknown_dates_on_either_side_need_review(self):
        previous = self.work / "before.csv"
        current = self.work / "after.csv"
        write_csv(previous, [grant(1001, ""), grant(1002, "2027-05-01")])
        write_csv(current, [grant(1001, "2027-05-01"), grant(1002, "")])
        rows = list(
            compare(previous, current, allow_example_links=True)
        )
        self.assertEqual([row["Change"] for row in rows], ["Date unavailable"] * 2)
        self.assertEqual([row["Review"] for row in rows], ["Check"] * 2)
        self.assertEqual(rows[0]["Previous close date"], "")
        self.assertEqual(rows[0]["Current close date"], "2027-05-01")
        self.assertEqual(rows[1]["Previous close date"], "2027-05-01")
        self.assertEqual(rows[1]["Current close date"], "")

    def test_limited_export_note_for_absent_and_new_rows(self):
        rows = list(
            compare(
                BEFORE,
                AFTER,
                allow_example_links=True,
                previous_limited=True,
                current_limited=True,
            )
        )
        absent = next(row for row in rows if row["Key"] == "900105")
        new = next(row for row in rows if row["Key"] == "900107")
        self.assertIn("marked limited", absent["Next step"])
        self.assertIn("marked limited", new["Next step"])
        self.assertNotIn("cancellation", new["Change"].lower())

    def test_25_row_free_cap_is_treated_as_possibly_limited(self):
        previous = self.work / "before.csv"
        current = self.work / "after.csv"
        rows_before = [grant(1000 + n) for n in range(26)]
        write_csv(previous, rows_before)
        write_csv(current, rows_before[1:])
        result = list(compare(previous, current, allow_example_links=True))
        absent = next(row for row in result if row["Key"] == "1000")
        self.assertIn("25 rows (the free sample cap)", absent["Next step"])
        self.assertIn("not a cancellation", absent["Next step"])

    def test_duplicate_ids_and_bad_headers_rejected(self):
        previous = self.work / "before.csv"
        current = self.work / "after.csv"
        write_csv(previous, [grant(1001), grant(1001)])
        write_csv(current, [grant(1001)])
        with self.assertRaisesRegex(ValueError, "duplicate opportunity_id 1001"):
            read_snapshot(previous, allow_example_links=True)
        write_csv(previous, [grant(1001)])
        with self.assertRaisesRegex(ValueError, "missing required column"):
            bad = self.work / "bad.csv"
            bad.write_text("opportunity_id,title,close_date\n1001,Test,2027-01-01\n", encoding="utf-8")
            read_snapshot(bad, allow_example_links=True)
        empty = self.work / "empty.csv"
        write_csv(empty, [])
        with self.assertRaisesRegex(ValueError, "empty snapshot"):
            read_snapshot(empty, allow_example_links=True)
        bad_row = self.work / "bad-row.csv"
        bad_row.write_text(
            "opportunity_id,title,close_date,official_url\n1001,Test,2027-01-01\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "wrong number of columns"):
            read_snapshot(bad_row, allow_example_links=True)

    def test_bad_dates_links_and_ids_rejected(self):
        cases = [
            (grant(1001, "2027-02-31"), "not a real calendar date"),
            (grant(1001, "2027-4-1"), "YYYY-MM-DD"),
            (grant(1001, link="https://www.grants.gov/search-results-detail/9999"), "official_url"),
            (grant(1001, link="http://www.grants.gov/search-results-detail/1001"), "https"),
            (
                grant(1001, link="https://www.grants.gov/search-results-detail/1001?key=private"),
                "query parameters",
            ),
            (
                grant(1001, link="https://user:pass@example.org/demo/1001"),
                "credentials",
            ),
            (
                {"opportunity_id": "abc", "title": "X", "close_date": "", "official_url": "https://example.org/demo/1"},
                "numeric opportunity_id",
            ),
        ]
        for index, (row, message) in enumerate(cases):
            path = self.work / f"bad-{index}.csv"
            write_csv(path, [row])
            with self.subTest(index=index):
                with self.assertRaisesRegex(ValueError, message):
                    read_snapshot(path, allow_example_links=True)
        previous = self.work / "before.csv"
        write_csv(previous, [grant(1001)])
        with self.assertRaisesRegex(ValueError, "official_url"):
            read_snapshot(previous)

    def test_real_grants_links_accepted_without_demo_flag(self):
        previous = self.work / "before.csv"
        current = self.work / "after.csv"
        write_csv(
            previous,
            [grant(1001, "2027-04-15", link="https://www.grants.gov/search-results-detail/1001")],
        )
        write_csv(
            current,
            [grant(1001, "2027-04-10", link="https://www.grants.gov/search-results-detail/1001")],
        )
        rows = list(compare(previous, current))
        self.assertEqual(rows[0]["Change"], "Earlier date")
        self.assertEqual(rows[0]["Source"], "https://www.grants.gov/search-results-detail/1001")

    def test_link_change_is_flagged_without_changing_the_date(self):
        previous = self.work / "before.csv"
        current = self.work / "after.csv"
        write_csv(
            previous,
            [grant(1001, link="https://www.grants.gov/search-results-detail/1001")],
        )
        write_csv(
            current,
            [grant(1001, link="https://grants.gov/search-results-detail/1001")],
        )
        rows = list(compare(previous, current))
        self.assertEqual(rows[0]["Review"], "Check")
        self.assertEqual(rows[0]["Change"], "Same date / Link changed")

    def test_formula_cells_are_escaped_and_whitespace_safe(self):
        self.assertEqual(safe_cell(" =2+2"), "'=2+2")
        self.assertEqual(safe_cell("  @SUM(4)"), "'@SUM(4)")
        self.assertEqual(safe_cell("-1+2"), "'-1+2")
        self.assertEqual(safe_cell("+cmd"), "'+cmd")
        self.assertEqual(safe_cell("abc,  def\nnext"), "abc, def next")
        previous = self.work / "before.csv"
        current = self.work / "after.csv"
        write_csv(previous, [grant(1001, title="=HYPERLINK(\"https://bad\")")])
        write_csv(current, [grant(1001, title="=HYPERLINK(\"https://bad\")")])
        output = self.work / "review.csv"
        run(previous, current, output, allow_example_links=True)
        with output.open(encoding="utf-8-sig", newline="") as handle:
            row = next(csv.DictReader(handle))
        self.assertTrue(row["Title"].startswith("'=HYPERLINK"))
        self.assertEqual(row["Key"], "1001")

    def test_output_is_new_and_inputs_unchanged(self):
        before_bytes = BEFORE.read_bytes()
        after_bytes = AFTER.read_bytes()
        output = self.work / "review.csv"
        run(BEFORE, AFTER, output, allow_example_links=True)
        with self.assertRaises(FileExistsError):
            run(BEFORE, AFTER, output, allow_example_links=True)
        self.assertEqual(BEFORE.read_bytes(), before_bytes)
        self.assertEqual(AFTER.read_bytes(), after_bytes)

    def test_cli_error_exit_code(self):
        result = subprocess.run(
            [
                sys.executable,
                str(HERE / "compare_grantpulse.py"),
                "--previous",
                str(BEFORE),
                "--current",
                str(AFTER),
                "--output",
                str(self.work / "out.csv"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("official_url", result.stderr)
        self.assertFalse((self.work / "out.csv").exists())


if __name__ == "__main__":
    unittest.main()
