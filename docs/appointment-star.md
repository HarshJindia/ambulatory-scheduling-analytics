# Appointment star schema

I started with the same synthetic data used in the Power BI project. The exercise was to change the way the data is stored and check that the report still gave the same answers.

| Table | What one row represents |
| --- | --- |
| `fact_appointment` | One appointment, keyed by its appointment ID |
| `dim_clinic` | One clinic |
| `dim_visit_type` | One visit type |
| `dim_date` | One calendar day |

The same date dimension plays two roles. Use `scheduled_date_key` to group visits by the month they were scheduled for. Use `booked_date_key` to answer when appointments were booked. For example, an appointment booked on December 29 and scheduled for January 3 appears in January in the monthly outcomes report.

## Rebuild and check the result

Run `python scripts/build_reporting_model.py` from the repo root. The [schema and rollup SQL](../sql/appointment_star.sql) load the dimensions, join them to appointments, and calculate the KPIs. The script rebuilds the local SQLite database and compares the output with the existing SQL report. It checks that every source appointment has exactly one matching fact row and that all foreign keys resolve.

The [output](../results/star_schema_kpis.csv) matches all 26 rows of the [original report](../results/scheduling_kpis.csv). Overall there were 12,000 appointments, including 1,232 no-shows out of 10,966 eligible appointments (11.23%). Riverside matched at 2,106 appointments and 13.84% no-shows.

## Example query

This query counts no-shows by clinic and scheduled month. The denominator includes fulfilled appointments and no-shows. A group with only cancellations returns a blank rate.

```sql
SELECT
    c.clinic_name,
    scheduled.calendar_month,
    COUNT(*) AS appointments,
    SUM(f.status = 'noshow') AS no_shows,
    SUM(f.status IN ('fulfilled', 'noshow')) AS eligible_appointments,
    ROUND(
        100.0 * SUM(f.status = 'noshow') /
        NULLIF(SUM(f.status IN ('fulfilled', 'noshow')), 0),
        2
    ) AS no_show_pct
FROM fact_appointment AS f
JOIN dim_clinic AS c ON c.clinic_key = f.clinic_key
JOIN dim_date AS scheduled ON scheduled.date_key = f.scheduled_date_key
GROUP BY c.clinic_name, scheduled.calendar_month
ORDER BY c.clinic_name, scheduled.calendar_month;
```

If someone asks for one rate across several clinics, add up the no-shows and eligible appointments first, then divide. Averaging the clinic percentages gives a small clinic the same weight as a large one.
