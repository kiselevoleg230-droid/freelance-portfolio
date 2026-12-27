import csv
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
import json
from datetime import date
from report import Order, read_orders, summarize, svg_chart

HEADER = ["order_id","order_date","category","status","amount_rub"]
ROOT = Path(__file__).resolve().parents[1]

class ReportTests(unittest.TestCase):
    def write(self, directory, rows):
        path = Path(directory) / "orders.csv"
        with path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(HEADER)
            writer.writerows(rows)
        return path

    def test_metrics(self):
        rows = [Order("1",date(2026,1,1),"A","paid",100),
                Order("2",date(2026,1,2),"B","cancelled",500),
                Order("3",date(2026,2,4),"A","paid",200),
                Order("4",date(2026,2,4),"B","refunded",300)]
        m = summarize(rows)
        self.assertEqual(m["orders"],4)
        self.assertEqual(m["paid_orders"],2)
        self.assertEqual(m["revenue_rub"],300)
        self.assertEqual(m["average_order_rub"],150)
        self.assertEqual(m["monthly_revenue_rub"], {"2026-01":100,"2026-02":200})
        self.assertEqual(m["category_revenue_rub"], {"A":300, "B":0})

    def test_no_paid(self):
        m = summarize([Order("1",date(2026,1,1),"A","cancelled",100)])
        self.assertEqual(m["average_order_rub"],0)
        self.assertEqual(m["revenue_rub"],0)

    def test_invalid_rows(self):
        valid = ["1","2026-01-01","A","paid","200"]
        invalid = [
            [valid, valid],
            [["1","2026-02-31","A","paid","200"]],
            [["1","2026-01-01","A","mystery","200"]],
            [["1","2026-01-01","A","paid","0"]],
            [["1","2026-01-01","A","paid",""]],
            [["1","2026-01-01","A","paid","100.5"]],
        ]
        for rows in invalid:
            with self.subTest(rows=rows), tempfile.TemporaryDirectory() as d:
                with self.assertRaisesRegex(ValueError, "Строка"):
                    read_orders(self.write(d,rows))

    def test_svg_escape(self):
        self.assertIn("A&lt;B", svg_chart({"A<B":42},"Test"))
        self.assertIn('role="img"',svg_chart({"A":42},"Test"))

    def test_cli_writes_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.write(d, [["1","2026-01-01","A","paid","100"],
                                  ["2","2026-02-01","B","paid","200"]])
            out = Path(d)/"result"
            r = subprocess.run([sys.executable,str(ROOT/"report.py"), "--input",str(path),"--out",str(out)], capture_output=True)
            self.assertEqual(r.returncode,0,r.stderr)
            for name in ("summary.json","report.html","monthly.svg","categories.svg"):
                self.assertTrue((out/name).is_file())
            self.assertEqual(json.loads((out/"summary.json").read_text())["revenue_rub"],300)
            self.assertIn("Синтетические данные",(out/"report.html").read_text())

    def test_cli_fails_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            path=self.write(d, [["1","2026-01-01","A","paid","-100"]])
            out=Path(d)/"result"
            r=subprocess.run([sys.executable,str(ROOT/"report.py"),"--input",str(path),"--out",str(out)],capture_output=True)
            self.assertEqual(r.returncode,2)
            self.assertFalse(out.exists())

if __name__ == "__main__":
    unittest.main()
