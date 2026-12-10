"""Assemble the editable Power BI project from the SQL export."""

import base64
import gzip
import hashlib
import json
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "AmbulatoryScheduling"
TABLE = "Appointments"
POWERBI = ROOT / "powerbi"
SCHEMAS = "https://developer.microsoft.com/json-schemas/fabric/"
REPORT_SCHEMA = SCHEMAS + "item/report/"
DEFINITION_SCHEMA = REPORT_SCHEMA + "definition/"

COLUMNS = [
    ("Appointment ID", "appointment_id", "string"),
    ("Clinic", "clinic", "string"),
    ("Visit type", "visit_type", "string"),
    ("Booked date", "booked_date", "dateTime"),
    ("Scheduled date", "scheduled_date", "dateTime"),
    ("Status", "status", "string"),
    ("Scheduled month", "scheduled_month", "string"),
    ("Lead days", "lead_days", "int64"),
    ("Lead time", "lead_time_band", "string"),
    ("Lead time order", "lead_time_order", "int64"),
    ("No show flag", "no_show", "int64"),
    ("Cancelled flag", "cancelled", "int64"),
    ("Kept or missed flag", "kept_or_missed", "int64"),
]

MEASURES = [
    ("Appointments", "COUNTROWS('Appointments')", "#,0"),
    ("No-shows", "SUM('Appointments'[No show flag])", "#,0"),
    ("Cancellations", "SUM('Appointments'[Cancelled flag])", "#,0"),
    ("Kept or missed", "SUM('Appointments'[Kept or missed flag])", "#,0"),
    ("No-show rate", "DIVIDE([No-shows], [Kept or missed])", "0.0%"),
    ("Cancellation rate", "DIVIDE([Cancellations], [Appointments])", "0.0%"),
    ("Median booking lead (days)", "MEDIAN('Appointments'[Lead days])", "0"),
]


def write_json(path, data, schema=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if schema:
        data = {"$schema": schema, **data}
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def import_expression():
    # Embed the exact SQL export so the project can refresh without a machine-specific path.
    csv_bytes = (ROOT / "results" / "appointment_fact.csv").read_bytes()
    encoded = base64.b64encode(gzip.compress(csv_bytes, mtime=0)).decode("ascii")
    chunks = textwrap.wrap(encoded, 768)
    types = {"string": "type text", "dateTime": "type date", "int64": "Int64.Type"}
    conversions = [
        f'{{"{source}", {types[dtype]}}}' for _, source, dtype in COLUMNS
    ]
    return [
        "let",
        "    Encoded = Text.Combine({",
        *[f'        "{chunk}"' + ("," if index < len(chunks) - 1 else "")
          for index, chunk in enumerate(chunks)],
        "    }),",
        "    Data = Binary.Decompress(Binary.FromText(Encoded, BinaryEncoding.Base64), Compression.GZip),",
        f"    CSV = Csv.Document(Data, [Delimiter=\",\", Columns={len(COLUMNS)}, Encoding=65001, QuoteStyle=QuoteStyle.Csv]),",
        "    Headers = Table.PromoteHeaders(CSV, [PromoteAllScalars=true]),",
        '    Typed = Table.TransformColumnTypes(Headers, {' + ", ".join(conversions) + '}, "en-US")',
        "in",
        "    Typed",
    ]


def build_model(model):
    columns = [
        {"name": label, "dataType": dtype, "sourceColumn": source, "summarizeBy": "none"}
        for label, source, dtype in COLUMNS
    ]
    for column in columns:
        if column["name"] == "Lead time":
            column["sortByColumn"] = "Lead time order"
        if column["dataType"] == "dateTime":
            column["formatString"] = "yyyy-mm-dd"
        if column["sourceColumn"] in {"lead_time_order", "no_show", "cancelled", "kept_or_missed"}:
            column["isHidden"] = True
    table = {
        "name": TABLE,
        "columns": columns,
        "measures": [
            {"name": name, "expression": expression, "formatString": fmt}
            for name, expression, fmt in MEASURES
        ],
        "partitions": [{
            "name": TABLE, "mode": "import",
            "source": {"type": "m", "expression": import_expression()},
        }],
    }
    write_json(model / "definition.pbism", {"version": "1.0", "settings": {}},
               SCHEMAS + "item/semanticModel/definitionProperties/1.0.0/schema.json")
    write_json(model / "model.bim", {
        "name": NAME, "compatibilityLevel": 1600,
        "model": {
            "culture": "en-US", "defaultPowerBIDataSourceVersion": "powerBI_V3",
            "sourceQueryCulture": "en-US", "tables": [table],
            "annotations": [{"name": "PBI_QueryOrder", "value": '["Appointments"]'}],
        },
    })


def item_id(key):
    return hashlib.sha256(key.encode()).hexdigest()[:20]


def literal(value):
    return {"expr": {"Literal": {"Value": value}}}


def projection(name, kind="Column"):
    field = {kind: {"Expression": {"SourceRef": {"Entity": TABLE}}, "Property": name}}
    binding = {"field": field, "queryRef": f"{TABLE}.{name}", "nativeQueryRef": name}
    if kind == "Column":
        binding["active"] = True
    return binding


def write_visual(page, key, position, order, visual):
    x, y, width, height = position
    name = item_id(key)
    write_json(page / "visuals" / name / "visual.json", {
        "name": name,
        "position": {"x": x, "y": y, "width": width, "height": height,
                     "z": order * 1000, "tabOrder": order * 1000},
        "visual": visual,
    }, DEFINITION_SCHEMA + "visualContainer/2.7.0/schema.json")


def query_visual(kind, roles, title=None, sort=None, objects=None):
    query = {"queryState": {
        role: {"projections": bindings} for role, bindings in roles.items()
    }}
    if sort:
        binding, direction = sort
        query["sortDefinition"] = {
            "sort": [{"field": binding["field"], "direction": direction}],
            "isDefaultSort": False,
        }
    visual = {"visualType": kind, "query": query, "drillFilterOtherVisuals": True}
    if title:
        visual["visualContainerObjects"] = {"title": [{"properties": {
            "show": literal("true"), "text": literal(f"'{title}'"),
        }}]}
    if objects:
        visual["objects"] = objects
    return visual


def header():
    return {
        "visualType": "textbox",
        "objects": {"general": [{"properties": {"paragraphs": [
            {"textRuns": [{"value": "Ambulatory scheduling",
                           "textStyle": {"fontSize": "27pt", "fontWeight": "bold",
                                         "color": "#17354D"}}]},
            {"textRuns": [{"value": "2025 clinic operations  |  Synthetic appointment data",
                           "textStyle": {"fontSize": "12pt", "color": "#43596B"}}]},
        ]}}]},
        "drillFilterOtherVisuals": True,
    }


def build_report(report):
    definition = report / "definition"
    key = item_id("scheduling-overview")
    page = definition / "pages" / key
    write_json(definition / "version.json", {"version": "2.0.0"},
               DEFINITION_SCHEMA + "versionMetadata/1.0.0/schema.json")
    write_json(definition / "report.json", {
        "themeCollection": {"baseTheme": {
            "name": "CY24SU10",
            "reportVersionAtImport": {"visual": "1.8.95", "report": "2.0.95", "page": "1.3.95"},
            "type": "SharedResources",
        }},
        "resourcePackages": [{
            "name": "SharedResources", "type": "SharedResources",
            "items": [{"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}],
        }],
    }, DEFINITION_SCHEMA + "report/3.0.0/schema.json")
    write_json(definition / "pages" / "pages.json", {"pageOrder": [key], "activePageName": key},
               DEFINITION_SCHEMA + "pagesMetadata/1.0.0/schema.json")
    write_json(page / "page.json", {
        "name": key, "displayName": "Scheduling overview",
        "displayOption": "FitToPage", "width": 1280, "height": 720,
    }, DEFINITION_SCHEMA + "page/2.0.0/schema.json")

    write_visual(page, "header", (20, 12, 712, 96), 0, header())
    for index, (name, x) in enumerate([("Clinic", 744), ("Visit type", 1002)], start=1):
        visual = query_visual("slicer", {"Values": [projection(name)]}, objects={
            "data": [{"properties": {"mode": literal("'Dropdown'")}}],
        })
        write_visual(page, name + " slicer", (x, 20, 246, 80), index, visual)

    for index, name in enumerate(
        ["Appointments", "No-show rate", "Cancellation rate", "Median booking lead (days)"]
    ):
        visual = query_visual("card", {"Values": [projection(name, "Measure")]})
        write_visual(page, name + " card", (20 + index * 312, 112, 300, 110), index + 3, visual)

    missed = projection("No-show rate", "Measure")
    cancelled = projection("Cancellation rate", "Measure")
    month = projection("Scheduled month")
    trend = query_visual(
        "lineChart", {"Category": [month], "Y": [missed, cancelled]},
        "Monthly appointment outcomes", (month, "Ascending"),
    )
    write_visual(page, "monthly trend", (20, 236, 744, 244), 7, trend)
    by_clinic = query_visual("clusteredBarChart", {"Category": [projection("Clinic")], "Y": [missed]},
                             "No-show rate by clinic", (missed, "Descending"))
    write_visual(page, "by clinic", (778, 236, 482, 244), 8, by_clinic)
    lead = projection("Lead time")
    by_lead = query_visual("clusteredColumnChart", {"Category": [lead], "Y": [missed]},
                            "No-show rate by booking lead time", (lead, "Ascending"))
    write_visual(page, "by lead", (20, 494, 744, 206), 9, by_lead)
    by_visit = query_visual("clusteredBarChart",
                            {"Category": [projection("Visit type")], "Y": [missed]},
                            "No-show rate by visit type", (missed, "Descending"))
    write_visual(page, "by visit", (778, 494, 482, 206), 10, by_visit)


def main():
    report = POWERBI / (NAME + ".Report")
    model = POWERBI / (NAME + ".SemanticModel")
    build_model(model)
    build_report(report)
    write_json(report / "definition.pbir", {
        "version": "4.0", "datasetReference": {"byPath": {"path": f"../{model.name}"}},
    }, REPORT_SCHEMA + "definitionProperties/2.0.0/schema.json")
    write_json(POWERBI / (NAME + ".pbip"), {
        "version": "1.0", "artifacts": [{"report": {"path": report.name}}],
        "settings": {"enableAutoRecovery": True},
    }, SCHEMAS + "pbip/pbipProperties/1.0.0/schema.json")
    print(f"Built powerbi/{NAME}.pbip.")


if __name__ == "__main__":
    main()
