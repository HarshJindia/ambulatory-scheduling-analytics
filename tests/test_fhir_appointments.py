import json
import sqlite3
import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from import_fhir_appointments import EXAMPLE, appointment_rows, sandbox_rows, store_appointments


class FhirAppointmentTests(unittest.TestCase):
    def test_synthetic_fixture_import_can_be_repeated(self):
        source = "synthetic_fixture"
        rows = list(appointment_rows(json.loads(EXAMPLE.read_text(encoding="utf-8"))))
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        store_appointments(db, source, rows)
        store_appointments(db, source, rows)
        summary = db.execute(
            "SELECT status, appointments FROM fhir_appointment_status_counts ORDER BY status"
        ).fetchall()
        self.assertEqual(summary, [("cancelled", 1), ("fulfilled", 1), ("noshow", 1)])
        record = db.execute(
            """SELECT visit_type, location_reference, created_at, scheduled_start
               FROM fhir_appointments WHERE appointment_id = 'APPT-000001'"""
        ).fetchone()
        self.assertEqual(record, ("Follow-up", "Location/riverside", "2025-07-14", "2025-07-16T14:00:00Z"))

    def test_search_results_use_coding_and_skip_non_appointments(self):
        appointment = {
            "resourceType": "Appointment",
            "id": "test-appt",
            "status": "booked",
            "appointmentType": {"coding": [{"code": "AMB", "display": "Ambulatory"}]},
            "participant": [
                {"actor": {"reference": "Patient/test-patient", "display": "Test Patient"}},
                {"actor": {"reference": "Location/test-clinic"}},
            ],
        }
        document = {"resourceType": "Bundle", "type": "searchset", "entry": [
            {"resource": {"resourceType": "Patient", "id": "test-patient"}},
            {"resource": appointment},
        ]}
        self.assertEqual(list(appointment_rows(document)), [
            ("test-appt", "booked", None, None, None, "Ambulatory", "Location/test-clinic")
        ])

    def test_fhir_errors_are_not_reported_as_empty_searches(self):
        with self.assertRaisesRegex(ValueError, "OperationOutcome"):
            list(appointment_rows({"resourceType": "OperationOutcome"}))
        self.assertEqual(list(appointment_rows({"resourceType": "Bundle", "type": "searchset"})), [])

    def test_sandbox_search_preserves_scope_and_follows_safe_pagination(self):
        calls = []

        def get_page(url, token):
            calls.append((url, token))
            page = {"resourceType": "Bundle", "type": "searchset", "entry": [
                {"resource": {"resourceType": "Appointment", "id": str(len(calls)), "status": "booked"}}
            ]}
            if len(calls) == 1:
                page["link"] = [{"relation": "next", "url": "?page=2"}]
            return page

        rows = list(sandbox_rows("test.patient", "test-token", get_page))
        self.assertEqual([row[0] for row in rows], ["1", "2"])
        self.assertEqual(parse_qs(urlsplit(calls[0][0]).query), {
            "patient": ["test.patient"], "service-category": ["appointment"]
        })
        self.assertEqual([token for _, token in calls], ["test-token", "test-token"])
        self.assertEqual(urlsplit(calls[1][0]).hostname, "fhir.epic.com")

    def test_sandbox_search_never_sends_token_to_external_pagination_url(self):
        calls = []

        def get_page(url, token):
            calls.append(url)
            return {"resourceType": "Bundle", "type": "searchset", "link": [
                {"relation": "next", "url": "https://example.org/Appointment"}
            ]}

        with self.assertRaisesRegex(ValueError, "outside the Epic sandbox"):
            list(sandbox_rows("test.patient", "test-token", get_page))
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
