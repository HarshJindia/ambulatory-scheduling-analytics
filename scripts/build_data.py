"""Build the synthetic input and SQL reporting outputs with Python's standard library."""

import csv
import json
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_FIELDS = (
    "appointment_id", "clinic", "visit_type", "booked_date", "scheduled_date", "status",
)
CLINICS = ("Harbor", "Lakeside", "Northside", "Riverside", "Westview")
VISIT_TYPES = ("Follow-up", "New patient", "Preventive")
START = date(2025, 1, 1)
END = date(2025, 12, 31)


def generate_appointments(count=12_000, seed=42):
    rng = random.Random(seed)
    weekdays = [
        START + timedelta(days=offset)
        for offset in range((END - START).days + 1)
        if (START + timedelta(days=offset)).weekday() < 5
    ]
    for number in range(1, count + 1):
        clinic = rng.choices(CLINICS, weights=(23, 16, 22, 17, 22))[0]
        visit = rng.choices(VISIT_TYPES, weights=(54, 28, 18))[0]
        scheduled = rng.choice(weekdays)
        lead = rng.randint(0, 7) if rng.random() < 0.38 else rng.randint(8, 55)
        booked = scheduled - timedelta(days=lead)

        # These probabilities define a simulation, so the report can illustrate an audit.
        cancel_probability = 0.055 + 0.0012 * lead + 0.015 * (visit == "New patient")
        miss_probability = (
            0.045 + 0.0022 * lead + 0.035 * (visit == "New patient")
            + 0.035 * (clinic == "Riverside") + 0.018 * (scheduled.weekday() == 0)
        )
        if rng.random() < cancel_probability:
            status = "cancelled"
        elif rng.random() < miss_probability:
            status = "noshow"
        else:
            status = "fulfilled"
        yield (f"APPT-{number:06d}", clinic, visit, booked.isoformat(), scheduled.isoformat(), status)


def open_database(rows):
    db = sqlite3.connect(":memory:")
    db.executescript((ROOT / "sql" / "scheduling.sql").read_text(encoding="utf-8"))
    db.executemany("INSERT INTO raw_appointments VALUES (?, ?, ?, ?, ?, ?)", rows)
    return db


def write_query(db, query, path):
    result = db.execute(query)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([field[0] for field in result.description])
        writer.writerows(result)


def fhir_example(rows):
    """A small mapping example, with illustrative times and synthetic location IDs."""
    resources = {}
    for appointment_id, clinic, visit, booked, scheduled, status in rows:
        if status in resources:
            continue
        resources[status] = {
            "resourceType": "Appointment",
            "id": appointment_id,
            "status": status,
            "appointmentType": {"text": visit},
            "created": booked,
            "start": f"{scheduled}T14:00:00Z",
            "end": f"{scheduled}T14:30:00Z",
            "participant": [
                {"actor": {"reference": f"Location/{clinic.lower()}", "display": clinic},
                 "status": "accepted"}
            ],
        }
        if len(resources) == 3:
            break
    return {
        "resourceType": "Bundle", "type": "collection",
        "entry": [{"resource": resource} for resource in resources.values()],
    }


def main():
    data = ROOT / "data"
    results = ROOT / "results"
    data.mkdir(exist_ok=True)
    results.mkdir(exist_ok=True)
    rows = list(generate_appointments())
    with (data / "appointments.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(RAW_FIELDS)
        writer.writerows(rows)
    (data / "appointment_fhir_example.json").write_text(
        json.dumps(fhir_example(rows), indent=2) + "\n", encoding="utf-8"
    )
    db = open_database(rows)
    try:
        write_query(db, "SELECT * FROM appointment_fact ORDER BY appointment_id",
                    results / "appointment_fact.csv")
        write_query(db, "SELECT * FROM scheduling_kpis ORDER BY slice, sort_order, group_name",
                    results / "scheduling_kpis.csv")
    finally:
        db.close()
    print(f"Built {len(rows):,} appointments and SQL reporting outputs.")


if __name__ == "__main__":
    main()
