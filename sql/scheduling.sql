CREATE TABLE raw_appointments (
    appointment_id TEXT PRIMARY KEY NOT NULL,
    clinic TEXT NOT NULL,
    visit_type TEXT NOT NULL,
    booked_date TEXT NOT NULL,
    scheduled_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('fulfilled', 'noshow', 'cancelled')),
    CHECK (
        julianday(booked_date) IS NOT NULL
        AND julianday(scheduled_date) IS NOT NULL
        AND booked_date <= scheduled_date
    )
);

CREATE VIEW appointment_fact AS
WITH booking_intervals AS (
    SELECT *,
        substr(scheduled_date, 1, 7) AS scheduled_month,
        CAST(julianday(scheduled_date) - julianday(booked_date) AS INTEGER) AS lead_days
    FROM raw_appointments
)
SELECT appointment_id, clinic, visit_type, booked_date, scheduled_date,
    status, scheduled_month, lead_days,
    CASE
        WHEN lead_days <= 3 THEN '0–3 days'
        WHEN lead_days <= 7 THEN '4–7 days'
        WHEN lead_days <= 14 THEN '8–14 days'
        WHEN lead_days <= 28 THEN '15–28 days'
        ELSE '29+ days'
    END AS lead_time_band,
    CASE
        WHEN lead_days <= 3 THEN 1
        WHEN lead_days <= 7 THEN 2
        WHEN lead_days <= 14 THEN 3
        WHEN lead_days <= 28 THEN 4
        ELSE 5
    END AS lead_time_order,
    CAST(status = 'noshow' AS INTEGER) AS no_show,
    CAST(status = 'cancelled' AS INTEGER) AS cancelled,
    CAST(status IN ('fulfilled', 'noshow') AS INTEGER) AS kept_or_missed
FROM booking_intervals;

CREATE VIEW scheduling_kpis AS
WITH slices AS (
    SELECT 'overall' AS slice, 'All appointments' AS group_name, 0 AS sort_order,
        no_show, cancelled, kept_or_missed
    FROM appointment_fact
    UNION ALL
    SELECT 'clinic', clinic, 0, no_show, cancelled, kept_or_missed FROM appointment_fact
    UNION ALL
    SELECT 'visit_type', visit_type, 0, no_show, cancelled, kept_or_missed FROM appointment_fact
    UNION ALL
    SELECT 'month', scheduled_month, 0, no_show, cancelled, kept_or_missed FROM appointment_fact
    UNION ALL
    SELECT 'lead_time', lead_time_band, lead_time_order, no_show, cancelled, kept_or_missed
    FROM appointment_fact
)
SELECT slice, group_name, sort_order,
    COUNT(*) AS appointments,
    SUM(kept_or_missed) - SUM(no_show) AS fulfilled,
    SUM(no_show) AS no_shows,
    SUM(cancelled) AS cancellations,
    SUM(kept_or_missed) AS no_show_denominator,
    ROUND(100.0 * SUM(no_show) / NULLIF(SUM(kept_or_missed), 0), 2) AS no_show_pct,
    ROUND(100.0 * SUM(cancelled) / COUNT(*), 2) AS cancellation_pct
FROM slices
GROUP BY slice, group_name, sort_order;
