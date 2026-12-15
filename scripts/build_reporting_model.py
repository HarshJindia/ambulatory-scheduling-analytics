"""Build the synthetic appointment star schema and reconcile its SQL report."""

import csv
import sqlite3
from contextlib import closing

from build_data import RAW_FIELDS, ROOT, open_database, write_query

STAR_SQL = ROOT / "sql" / "appointment_star.sql"
ORDER = "ORDER BY slice, sort_order, group_name"


def build_star(db):
    db.commit()
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(STAR_SQL.read_text(encoding="utf-8"))


def reconcile(db):
    source_ids = "SELECT appointment_id FROM raw_appointments"
    warehouse_ids = "SELECT appointment_id FROM fact_appointment"
    if db.execute(f"{source_ids} EXCEPT {warehouse_ids}").fetchone() or db.execute(
        f"{warehouse_ids} EXCEPT {source_ids}"
    ).fetchone():
        raise ValueError("Appointment IDs differ between the source and the star schema.")
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("The star schema contains an invalid dimension key.")

    source_query = f"SELECT * FROM scheduling_kpis {ORDER}"
    star_query = f"SELECT * FROM star_scheduling_kpis {ORDER}"
    source = db.execute(source_query).fetchall()
    star = db.execute(star_query).fetchall()
    if star != source:
        keys = slice(0, 3)
        expected = {row[keys]: row[3:] for row in source}
        actual = {row[keys]: row[3:] for row in star}
        different = sorted(key for key in expected.keys() | actual.keys()
                           if expected.get(key) != actual.get(key))
        raise ValueError(f"KPI results differ for: {different}")
    return len(star)


def main():
    source = ROOT / "data" / "appointments.csv"
    with source.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = [tuple(row[field] for field in RAW_FIELDS) for row in reader]

    with closing(open_database(rows)) as db:
        build_star(db)
        matched = reconcile(db)

        output = ROOT / "local" / "scheduling_star.sqlite"
        output.parent.mkdir(exist_ok=True)
        with closing(sqlite3.connect(output)) as destination:
            db.backup(destination)
        write_query(db, f"SELECT * FROM star_scheduling_kpis {ORDER}",
                    ROOT / "results" / "star_schema_kpis.csv")

        total, no_shows, denominator, rate = db.execute(
            """SELECT appointments, no_shows, no_show_denominator, no_show_pct
               FROM star_scheduling_kpis WHERE slice = 'overall'"""
        ).fetchone()
        print(f"All {matched} KPI rows match the existing SQL report.")
        print(f"{total:,} appointments | {no_shows:,}/{denominator:,} no-shows ({rate:.2f}%)")
        print(f"SQLite database: {output}")


if __name__ == "__main__":
    main()
