import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app import render
from filings import DATA, build, extract_row
from review import Search, change, connect, facts


class FilingChecks(unittest.TestCase):
    def test_parse_financial_row(self):
        line = "Revenue     24,31    143,210  147,306   (149,216)   9,690"
        self.assertEqual(extract_row(line, "Revenue", 4), (143210, 147306, -149216, 9690))
        with self.assertRaises(ValueError):
            extract_row(line + "\n" + line, "Revenue", 4)

    def test_reject_incompatible_comparison(self):
        with self.assertRaises(ValueError):
            change({"unit": "IDR", "metric": "revenue"}, {"unit": "USD", "metric": "revenue"})

    def test_repeat_and_failed_import(self):
        with tempfile.TemporaryDirectory(dir=DATA) as tmp:
            target = Path(tmp) / "review.sqlite"
            build(DATA / "raw", target)
            first = target.read_bytes()
            build(DATA / "raw", target)
            self.assertEqual(first, target.read_bytes())
            with self.assertRaises(FileNotFoundError):
                build(Path(tmp) / "absent", target)
            self.assertEqual(first, target.read_bytes())
            with closing(sqlite3.connect(target)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM fact").fetchone()[0], 54)

    def test_review_flows(self):
        with closing(connect(DATA / "review.sqlite")) as db:
            index = Search(db)
            self.assertEqual([row["value"] for row in facts(db, "operating_profit", 2024)],
                             [43009, 41471])
            revised = render(db, index, {})
            for expected in ("43,009", "41,471", "-1,538", "#page=218", "#page=241", "#page=112"):
                self.assertIn(expected, revised)
            as_of = render(db, index, {"asof": "2025-12-31"})
            self.assertNotIn("41,471", as_of)
            revenue = render(db, index, {"metric": "revenue", "year": "2025"})
            self.assertIn("146,742", revenue)
            self.assertIn("-3,225", revenue)
            unknown = render(db, index, {"year": "2030", "q": "zzzyzzzz"})
            self.assertIn("No supported figure", unknown)
            self.assertIn("No matching passages", unknown)
