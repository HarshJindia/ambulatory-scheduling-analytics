# Ambulatory Scheduling Analytics

Which clinics and appointment types have the most missed visits? Does the no-show rate change when patients book further ahead?

I built a scheduling report around 12,000 synthetic appointments across five clinics. SQL prepares the data and calculates the reporting metrics. The Power BI report lets a clinic manager filter by clinic and visit type, then look at monthly trends and booking lead time.

![Static preview of appointments, no-show rate, cancellation rate and scheduling trends](docs/dashboard-preview.png)

*Static preview generated from the SQL results. Open the Power BI project to use the filters.*

## What the run shows

Across the simulated clinics, 1,232 of 10,966 fulfilled or missed appointments were no-shows (11.23%). The no-show rate was 6.58% for appointments booked 0–3 days ahead and 16.06% for appointments booked 29 or more days ahead. New patient visits also had a higher no-show rate than follow-ups (14.12% vs. 9.92%). The simulation makes missed visits more likely as lead time increases, so these differences illustrate how the dashboard surfaces a pattern. In a clinic, I would first check whether the same pattern holds within each clinic and visit type before changing the scheduling or reminder process.

## How I counted

| Metric | Definition |
| --- | --- |
| Appointments | One record per appointment ID, grouped by its scheduled date. The synthetic dataset contains final outcomes for 2025. |
| No-show rate | No-shows divided by fulfilled appointments plus no-shows. This excludes cancellations. A group with no eligible appointments has a blank rate. |
| Cancellation rate | Cancellations divided by all appointment records. |
| Booking lead time | Calendar days between the booked date and scheduled date. The KPI shows the median across all appointments in the current filter. |

The data is generated in Python. The three example JSON records show how a subset of scheduling fields maps to the FHIR R4 Appointment resource. Clinic names, counts, outcomes, and location IDs are fictional. The Power BI model uses the SQL export, with the CSV embedded in its Power Query source for portability.

## Open in Power BI

1. Extract the entire project folder and open `powerbi/AmbulatoryScheduling.pbip` in a current version of Power BI Desktop for Windows. If your version exposes the Power BI Project and enhanced report format settings under **File → Options and settings → Options → Preview features**, enable them if needed and restart Desktop.
2. Select **Home → Refresh** to load the embedded data into the model.
3. The unfiltered page should show 12,000 appointments, an 11.2% no-show rate, an 8.6% cancellation rate, and 16 days of median booking lead. Use the **Clinic** and **Visit type** dropdowns to filter the page.

The project files were checked against Microsoft’s published report schemas and the model’s embedded CSV was compared with the SQL export. Opening the report, refreshing it and checking filter behavior in Power BI Desktop are the remaining Windows checks.

## Rebuild the data

The core workflow uses Python 3 and its built-in SQLite module. From this folder, run:

```bash
python scripts/build_data.py
python scripts/build_powerbi.py
python -m unittest discover -s tests -v
```

To regenerate the static preview, install Matplotlib and run `python scripts/build_preview.py`. The main files are:

- [SQL definitions](sql/scheduling.sql) for the appointment fact view and KPI rollups
- [Synthetic appointments](data/appointments.csv) and [FHIR mapping example](data/appointment_fhir_example.json)
- [SQL KPI results](results/scheduling_kpis.csv) and [appointment fact CSV](results/appointment_fact.csv)
- [Power BI project](powerbi/AmbulatoryScheduling.pbip), with the report and semantic model in sibling folders

## References

- [Epic on FHIR Appointment Search (R4)](https://fhir.epic.com/Specifications?api=10469)
- [HL7 FHIR R4 Appointment](https://hl7.org/fhir/R4/appointment.html)
- [Microsoft Power BI Desktop projects](https://learn.microsoft.com/power-bi/developer/projects/projects-overview)
