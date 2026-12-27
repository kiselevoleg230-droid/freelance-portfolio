import csv
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from openpyxl import Workbook, load_workbook

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "cleanup.py"

class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.output = self.base / "report.xlsx"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, source, *extra):
        return subprocess.run([sys.executable, str(SCRIPT), str(source),
                               str(self.output), *extra], text=True,
                              capture_output=True, check=False)

    def test_synthetic_example(self):
        result = self.run_cli(ROOT / "examples/input.csv")
        self.assertEqual(result.returncode, 0, result.stderr)
        with self.output.open("rb") as f:
            w = load_workbook(f)
            self.assertEqual(w.sheetnames, ["cleaned", "summary", "rejected", "audit"])
            self.assertEqual(sum(r[5] for r in list(w["cleaned"].values)[1:]), 7291.5)
            self.assertEqual(w["cleaned"].max_row, 6)
            self.assertEqual(w["rejected"].max_row, 6)
            self.assertEqual(dict(list(w["audit"].values)[1:])["rows_read"], 10)
            w.close()

    def test_xlsx_sheet_and_formula_safety(self):
        source = self.base / "source.xlsx"
        w = Workbook()
        w.active.title = "Wrong"
        s = w.create_sheet("Sales")
        s.append(["order_id", "date", "category", "quantity", "unit_price"])
        s.append(["OK", "2026-01-02", "Books", 1, 150.25])
        s.append(["BAD", "2026-01-02", "Books", "=1+2", 150])
        w.save(source)
        result = self.run_cli(source, "--sheet", "Sales")
        self.assertEqual(result.returncode, 0, result.stderr)
        with self.output.open("rb") as f:
            w = load_workbook(f)
            self.assertEqual(w["rejected"]["B2"].value, "formula_or_error")
            self.assertEqual(w["rejected"]["F2"].value, "=1+2")
            self.assertEqual(w["rejected"]["F2"].data_type, "s")
            w.close()

    def test_csv_formula_is_not_executed(self):
        source = self.base / "source.csv"
        with source.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["order_id", "date", "category", "quantity", "unit_price"])
            writer.writerow(["A", "2026-01-01", "=1+2", 1, 1])
        result = self.run_cli(source)
        self.assertEqual(result.returncode, 0, result.stderr)
        with self.output.open("rb") as f:
            w = load_workbook(f)
            self.assertEqual(w["rejected"]["E2"].data_type, "s")
            self.assertEqual(w["rejected"]["E2"].value, "=1+2")
            w.close()

    def test_no_overwrite_without_flag(self):
        source = ROOT / "examples/input.csv"
        self.output.write_bytes(b"keep me")
        result = self.run_cli(source)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.output.read_bytes(), b"keep me")
        result = self.run_cli(source, "--overwrite")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_header_fails(self):
        source = self.base / "source.csv"
        source.write_text("order_id,date\n1,2026-01-01\n")
        result = self.run_cli(source)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Missing columns", result.stderr)
        self.assertFalse(self.output.exists())

    def test_bad_sheet_fails(self):
        source = self.base / "source.xlsx"
        Workbook().save(source)
        result = self.run_cli(source, "--sheet", "Missing")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Worksheet not found", result.stderr)

if __name__ == "__main__":
    unittest.main()
