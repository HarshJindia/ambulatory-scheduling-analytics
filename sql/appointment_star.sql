CREATE TABLE dim_clinic (
    clinic_key INTEGER PRIMARY KEY,
    clinic_name TEXT NOT NULL UNIQUE
);

CREATE TABLE dim_visit_type (
    visit_type_key INTEGER PRIMARY KEY,
    visit_type TEXT NOT NULL UNIQUE
);

CREATE TABLE dim_date (
    date_key TEXT PRIMARY KEY NOT NULL,
    calendar_month TEXT NOT NULL
);

INSERT INTO dim_clinic (clinic_name)
SELECT DISTINCT clinic FROM raw_appointments ORDER BY clinic;

INSERT INTO dim_visit_type (visit_type)
SELECT DISTINCT visit_type FROM raw_appointments ORDER BY visit_type;

WITH RECURSIVE calendar(day, last_day) AS (
    SELECT MIN(booked_date), MAX(scheduled_date)
    FROM raw_appointments
    HAVING COUNT(*) > 0
    UNION ALL
    SELECT date(day, '+1 day'), last_day
    FROM calendar
    WHERE day < last_day
)
INSERT INTO dim_date (date_key, calendar_month)
SELECT day, substr(day, 1, 7) FROM calendar;

-- Both date keys refer to dim_date. They describe different events on the same row.
CREATE TABLE fact_appointment (
    appointment_id TEXT PRIMARY KEY NOT NULL,
    clinic_key INTEGER NOT NULL REFERENCES dim_clinic (clinic_key),
    visit_type_key INTEGER NOT NULL REFERENCES dim_visit_type (visit_type_key),
    booked_date_key TEXT NOT NULL REFERENCES dim_date (date_key),
    scheduled_date_key TEXT NOT NULL REFERENCES dim_date (date_key),
    status TEXT NOT NULL CHECK (status IN ('fulfilled', 'noshow', 'cancelled')),
    lead_days INTEGER NOT NULL CHECK (lead_days >= 0),
    lead_time_band TEXT NOT NULL,
    lead_time_order INTEGER NOT NULL
);

INSERT INTO fact_appointment (
    appointment_id, clinic_key, visit_type_key, booked_date_key, scheduled_date_key,
    status, lead_days, lead_time_band, lead_time_order
)
SELECT a.appointment_id, c.clinic_key, v.visit_type_key, a.booked_date, a.scheduled_date,
    a.status, a.lead_days, a.lead_time_band, a.lead_time_order
FROM appointment_fact AS a
JOIN dim_clinic AS c ON c.clinic_name = a.clinic
JOIN dim_visit_type AS v ON v.visit_type = a.visit_type;

CREATE VIEW star_scheduling_kpis AS
WITH joined AS (
    SELECT c.clinic_name, v.visit_type, scheduled.calendar_month, f.status,
        f.lead_time_band, f.lead_time_order
    FROM fact_appointment AS f
    JOIN dim_clinic AS c ON c.clinic_key = f.clinic_key
    JOIN dim_visit_type AS v ON v.visit_type_key = f.visit_type_key
    JOIN dim_date AS scheduled ON scheduled.date_key = f.scheduled_date_key
),
slices AS (
    SELECT 'overall' AS slice, 'All appointments' AS group_name, 0 AS sort_order, status FROM joined
    UNION ALL
    SELECT 'clinic', clinic_name, 0, status FROM joined
    UNION ALL
    SELECT 'visit_type', visit_type, 0, status FROM joined
    UNION ALL
    SELECT 'month', calendar_month, 0, status FROM joined
    UNION ALL
    SELECT 'lead_time', lead_time_band, lead_time_order, status FROM joined
),
counts AS (
    SELECT slice, group_name, sort_order, COUNT(*) AS appointments,
        SUM(status = 'fulfilled') AS fulfilled,
        SUM(status = 'noshow') AS no_shows,
        SUM(status = 'cancelled') AS cancellations
    FROM slices
    GROUP BY slice, group_name, sort_order
)
SELECT slice, group_name, sort_order, appointments, fulfilled, no_shows, cancellations,
    fulfilled + no_shows AS no_show_denominator,
    ROUND(100.0 * no_shows / NULLIF(fulfilled + no_shows, 0), 2) AS no_show_pct,
    ROUND(100.0 * cancellations / appointments, 2) AS cancellation_pct
FROM counts;
