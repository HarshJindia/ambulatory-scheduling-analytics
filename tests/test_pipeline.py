import base64
import csv
import gzip
import json
import re
import sqlite3
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from build_data import open_database


class SchedulingTests(unittest.TestCase):
    def test_counts_reconcile_to_source(self):
        with (ROOT / "data" / "appointments.csv").open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        counts = Counter(row["status"] for row in rows)
        with (ROOT / "results" / "scheduling_kpis.csv").open(encoding="utf-8", newline="") as handle:
            kpis = list(csv.DictReader(handle))
        overall = next(row for row in kpis if row["slice"] == "overall")
        self.assertEqual(len({row["appointment_id"] for row in rows}), len(rows))
        self.assertEqual(int(overall["appointments"]), len(rows))
        self.assertEqual(int(overall["no_shows"]), counts["noshow"])
        self.assertEqual(int(overall["cancellations"]), counts["cancelled"])
        self.assertEqual(int(overall["fulfilled"]), counts["fulfilled"])
        denominator = counts["fulfilled"] + counts["noshow"]
        self.assertEqual(int(overall["no_show_denominator"]), denominator)
        self.assertAlmostEqual(float(overall["no_show_pct"]), 100 * counts["noshow"] / denominator, places=2)
        for group in ("clinic", "visit_type", "month", "lead_time"):
            self.assertEqual(sum(int(row["appointments"]) for row in kpis if row["slice"] == group),
                             len(rows))

    def test_cancellations_and_boundary_days(self):
        rows = [
            ("a", "A", "Follow-up", "2025-01-01", "2025-01-04", "noshow"),
            ("b", "A", "Follow-up", "2025-01-01", "2025-01-05", "fulfilled"),
            ("c", "B", "Follow-up", "2025-01-01", "2025-01-30", "cancelled"),
        ]
        db = open_database(rows)
        self.addCleanup(db.close)
        result = db.execute(
            "SELECT lead_days, lead_time_order, kept_or_missed FROM appointment_fact "
            "ORDER BY appointment_id"
        ).fetchall()
        self.assertEqual(result, [(3, 1, 1), (4, 2, 1), (29, 5, 0)])
        self.assertEqual(db.execute(
            "SELECT no_show_pct FROM scheduling_kpis WHERE slice='overall'"
        ).fetchone(), (50.0,))
        self.assertEqual(db.execute(
            "SELECT no_show_pct FROM scheduling_kpis WHERE slice='clinic' AND group_name='B'"
        ).fetchone(), (None,))
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO raw_appointments VALUES (?, ?, ?, ?, ?, ?)", rows[0])

    def test_power_bi_model_embeds_the_verified_fact_table(self):
        powerbi = ROOT / "powerbi"
        project = json.loads((powerbi / "AmbulatoryScheduling.pbip").read_text())
        report = powerbi / project["artifacts"][0]["report"]["path"]
        binding = json.loads((report / "definition.pbir").read_text())
        model = report / binding["datasetReference"]["byPath"]["path"]
        bim = json.loads((model / "model.bim").read_text(encoding="utf-8"))
        table = bim["model"]["tables"][0]
        m_query = "\n".join(table["partitions"][0]["source"]["expression"])
        payload = "".join(re.findall(r'^\s+"([a-zA-Z0-9+/=]+)",?$', m_query, re.M))
        decoded = gzip.decompress(base64.b64decode(payload))
        self.assertEqual(decoded, (ROOT / "results" / "appointment_fact.csv").read_bytes())

        fields = {item["name"] for item in table["columns"] + table["measures"]}
        visuals = list(report.rglob("visual.json"))
        self.assertEqual(len(visuals), 11)
        for path in visuals:
            visual = json.loads(path.read_text(encoding="utf-8"))["visual"]
            for role in visual.get("query", {}).get("queryState", {}).values():
                for projection in role["projections"]:
                    field = next(iter(projection["field"].values()))
                    self.assertEqual(field["Expression"]["SourceRef"]["Entity"], table["name"])
                    self.assertIn(field["Property"], fields)


if __name__ == "__main__":
    unittest.main()
