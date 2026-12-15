import csv
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from build_data import RAW_FIELDS, open_database
from build_reporting_model import build_star, reconcile


class ReportingModelTests(unittest.TestCase):
    def test_star_matches_existing_report(self):
        with (ROOT / "data" / "appointments.csv").open(encoding="utf-8", newline="") as handle:
            rows = [tuple(row[field] for field in RAW_FIELDS) for row in csv.DictReader(handle)]

        with closing(open_database(rows)) as db:
            build_star(db)
            self.assertEqual(reconcile(db), 26)
            total = db.execute(
                """SELECT appointments, no_shows, no_show_denominator, no_show_pct
                   FROM star_scheduling_kpis WHERE slice = 'overall'"""
            ).fetchone()
            riverside = db.execute(
                """SELECT appointments, no_show_pct FROM star_scheduling_kpis
                   WHERE slice = 'clinic' AND group_name = 'Riverside'"""
            ).fetchone()
            self.assertEqual(total, (12000, 1232, 10966, 11.23))
            self.assertEqual(riverside, (2106, 13.84))

    def test_date_roles_and_cancelled_only_clinic(self):
        rows = [
            ("a", "Riverside", "New patient", "2024-12-29", "2025-01-03", "noshow"),
            ("b", "Harbor", "Follow-up", "2025-01-02", "2025-02-01", "cancelled"),
        ]
        with closing(open_database(rows)) as db:
            build_star(db)
            self.assertEqual(db.execute(
                """SELECT booked.calendar_month, scheduled.calendar_month
                   FROM fact_appointment AS f
                   JOIN dim_date AS booked ON booked.date_key = f.booked_date_key
                   JOIN dim_date AS scheduled ON scheduled.date_key = f.scheduled_date_key
                   WHERE f.appointment_id = 'a'"""
            ).fetchone(), ("2024-12", "2025-01"))
            self.assertEqual(db.execute(
                """SELECT no_show_denominator, no_show_pct FROM star_scheduling_kpis
                   WHERE slice = 'clinic' AND group_name = 'Harbor'"""
            ).fetchone(), (0, None))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE fact_appointment SET clinic_key = -1 WHERE appointment_id = 'a'")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO fact_appointment SELECT * FROM fact_appointment LIMIT 1")


if __name__ == "__main__":
    unittest.main()
