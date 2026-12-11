"""Load FHIR R4 Appointment data into SQLite from a file or Epic's test sandbox."""

import argparse
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "data" / "appointment_fhir_example.json"
SCHEMA = ROOT / "sql" / "fhir_appointments.sql"
APPOINTMENT_URL = "https://fhir.epic.com/interconnect-fhir-oauth/api/FHIR/R4/Appointment"
MAX_PAGES = 5


def concept_label(concept):
    if not concept:
        return None
    if concept.get("text"):
        return concept["text"]
    return next(
        (coding.get("display") or coding["code"] for coding in concept.get("coding", [])
         if coding.get("display") or coding.get("code")),
        None,
    )


def location_reference(resource):
    locations = set()
    for participant in resource.get("participant", []):
        reference = participant.get("actor", {}).get("reference", "")
        parts = urlsplit(reference).path.strip("/").split("/")
        if len(parts) >= 2 and parts[-2] == "Location" and parts[-1]:
            locations.add("/".join(parts[-2:]))
    return next(iter(locations)) if len(locations) == 1 else None


def appointment_rows(document):
    if not isinstance(document, dict):
        raise ValueError("Expected a FHIR JSON object.")
    kind = document.get("resourceType")
    if kind == "OperationOutcome":
        raise ValueError("FHIR returned an OperationOutcome instead of appointment data.")
    if kind == "Bundle" and document.get("type") in {"searchset", "collection"}:
        entries = document.get("entry", [])
        resources = [entry.get("resource", {}) for entry in entries]
    elif kind == "Appointment":
        resources = [document]
    else:
        raise ValueError("Expected an Appointment or a searchset/collection Bundle.")

    for record in resources:
        kind = record.get("resourceType")
        if kind == "OperationOutcome" and any(
            issue.get("severity") in {"fatal", "error"} for issue in record.get("issue", [])
        ):
            raise ValueError("The FHIR Bundle contains an error outcome.")
        if kind != "Appointment":
            continue
        appointment_id, status = record.get("id"), record.get("status")
        if not all(isinstance(value, str) and value.strip() for value in (appointment_id, status)):
            raise ValueError("An Appointment is missing its id or status.")
        yield (
            appointment_id,
            status,
            record.get("created"),
            record.get("start"),
            record.get("end"),
            concept_label(record.get("appointmentType")),
            location_reference(record),
        )


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download_page(url, token):
    request = Request(url, headers={
        "Accept": "application/fhir+json",
        "Authorization": f"Bearer {token}",
    })
    try:
        with build_opener(NoRedirects()).open(request, timeout=20) as response:
            return json.load(response)
    except HTTPError as err:
        if err.code in {401, 403}:
            raise ValueError(
                f"Epic sandbox returned HTTP {err.code}. Check the token and Appointment read access."
            ) from None
        raise ValueError(f"Epic sandbox returned HTTP {err.code}.") from None
    except (URLError, TimeoutError):
        raise ValueError("Could not reach the Epic sandbox.") from None


def sandbox_rows(patient_id, token, get_page=download_page):
    query = urlencode({"patient": patient_id, "service-category": "appointment"})
    url = f"{APPOINTMENT_URL}?{query}"
    endpoint = urlsplit(APPOINTMENT_URL)
    visited = set()

    for _ in range(MAX_PAGES):
        target = urlsplit(url)
        if (
            target.scheme != "https"
            or target.netloc.lower() != endpoint.netloc
            or target.path.lower() != endpoint.path.lower()
            or target.fragment
        ):
            raise ValueError("FHIR pagination pointed outside the Epic sandbox appointment endpoint.")
        if url in visited:
            raise ValueError("FHIR pagination returned the same page twice.")
        visited.add(url)

        page = get_page(url, token)
        yield from appointment_rows(page)
        next_url = next(
            (link["url"] for link in page.get("link", []) if link.get("relation") == "next"),
            None,
        )
        if next_url is None:
            return
        url = urljoin(url, next_url)
    raise ValueError(f"Epic sandbox search exceeded the {MAX_PAGES}-page limit.")


def store_appointments(db, source, rows):
    db.executescript(SCHEMA.read_text(encoding="utf-8"))
    with db:
        db.executemany(
            """
            INSERT INTO fhir_appointments VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source, appointment_id) DO UPDATE SET
                status = excluded.status,
                created_at = excluded.created_at,
                scheduled_start = excluded.scheduled_start,
                scheduled_end = excluded.scheduled_end,
                visit_type = excluded.visit_type,
                location_reference = excluded.location_reference
            """,
            ((source, *row) for row in rows),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--input", type=Path, help="FHIR JSON file. Defaults to the synthetic fixture.")
    inputs.add_argument("--sandbox-patient", help="FHIR ID of an Epic sandbox test patient.")
    parser.add_argument("--output", type=Path, default=ROOT / "local" / "fhir_appointments.sqlite")
    args = parser.parse_args()

    try:
        if args.sandbox_patient is not None:
            token = os.environ.get("EPIC_SANDBOX_TOKEN", "").strip()
            if not re.fullmatch(r"[A-Za-z0-9._~+/\-]+=*", token):
                raise ValueError("Set EPIC_SANDBOX_TOKEN to an active Epic sandbox OAuth access token.")
            if not args.sandbox_patient.strip():
                raise ValueError("Provide the FHIR ID of a sandbox test patient.")
            rows = list(sandbox_rows(args.sandbox_patient, token))
            source = "epic_sandbox"
        else:
            input_path = args.input or EXAMPLE
            document = json.loads(input_path.read_text(encoding="utf-8-sig"))
            rows = list(appointment_rows(document))
            source = "synthetic_fixture" if input_path.resolve() == EXAMPLE else "local_json"
        if not rows:
            print(f"{source}: zero Appointment records returned. Database unchanged.")
            return
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(args.output)) as db:
            store_appointments(db, source, rows)
            summary = db.execute(
                """SELECT status, appointments FROM fhir_appointment_status_counts
                   WHERE source = ? ORDER BY status""",
                (source,),
            ).fetchall()
    except (ValueError, TypeError, AttributeError, KeyError, OSError, sqlite3.Error) as err:
        parser.exit(1, f"Import failed: {err}\n")

    print(f"{source}: imported {len({row[0] for row in rows})} unique appointments.")
    for status, count in summary:
        print(f"  {status}: {count} stored")
    print(f"SQLite: {args.output}")


if __name__ == "__main__":
    main()
