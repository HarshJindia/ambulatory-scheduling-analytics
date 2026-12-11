CREATE TABLE IF NOT EXISTS fhir_appointments (
    source TEXT NOT NULL,
    appointment_id TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT,
    scheduled_start TEXT,
    scheduled_end TEXT,
    visit_type TEXT,
    location_reference TEXT,
    PRIMARY KEY (source, appointment_id)
);

CREATE VIEW IF NOT EXISTS fhir_appointment_status_counts AS
SELECT source, status, COUNT(*) AS appointments
FROM fhir_appointments
GROUP BY source, status;
