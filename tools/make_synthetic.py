"""Synthetic lab-report generator v0 (M0-AC5): 3 layouts x 2 patients, text PDFs only.

Every patient, lab and value is fake (seeded Faker + random). Each document gets:
  <id>.pdf         the report (reportlab, invariant mode => byte-identical on re-run)
  <id>.truth.json  expected extraction in the shape of specs/05 schema 1.1 (spans are computed later by the harness)
  <id>.phi.json    every planted identifier, incl. the derived variants printed on the page (canaries)
  <id>.meta.json   layout, variant, seed

Usage: python tools/make_synthetic.py [output_dir]
"""

import json
import random
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from faker import Faker
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.pdfgen.canvas import Canvas

GENERATOR_VERSION = "0.1.0"
BASE_SEED = 20261202
LAYOUTS = ("tabular", "two_column", "ticket")
PATIENTS_PER_LAYOUT = 2
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "backend" / "tests" / "data" / "synthetic"
BANNER = "SYNTHETIC TEST DOCUMENT - NOT A REAL PATIENT"


@dataclass(frozen=True)
class PanelTest:
    """One numeric test: printed name, unit, reference limits and decimals."""

    name: str
    unit: str
    low: float
    high: float
    decimals: int


PANEL = (
    PanelTest("Hemoglobin", "g/dL", 12.0, 15.5, 1),
    PanelTest("WBC Count", "10^3/uL", 4.0, 11.0, 1),
    PanelTest("Platelet Count", "10^3/uL", 150, 400, 0),
    PanelTest("Glucose", "mg/dL", 70, 99, 0),
    PanelTest("Creatinine", "mg/dL", 0.60, 1.20, 2),
    PanelTest("Sodium", "mmol/L", 135, 145, 0),
    PanelTest("Potassium", "mmol/L", 3.5, 5.1, 1),
)
QUALITATIVE = ("Urine Glucose", "Negative", "Negative")  # name, printed value, printed reference

DATE_FORMATS = {"tabular": ("%Y-%m-%d", "iso"), "two_column": ("%d %b %Y", "month_name"),
                "ticket": ("%B %d, %Y", "month_name")}


@dataclass(frozen=True)
class Patient:
    """Planted identifiers for one synthetic patient."""

    first: str
    last: str
    dob: date
    mrn: str
    accession: str
    street: str
    city_line: str
    phone: str


@dataclass(frozen=True)
class ResultRow:
    """One printed result row and its expected extraction."""

    name: str
    raw: str
    numeric: float | None
    unit: str | None
    range_raw: str
    low: float | None
    high: float | None
    flag: str | None


def make_patient(fake: Faker, rng: random.Random) -> Patient:
    """Fake patient with deterministic identifiers."""
    phone = f"({rng.randint(201, 989)}) {rng.randint(201, 989)}-{rng.randint(1000, 9999)}"
    return Patient(
        first=fake.first_name(), last=fake.last_name(),
        dob=fake.date_of_birth(minimum_age=18, maximum_age=90),
        mrn=str(rng.randint(10_000_000, 99_999_999)), accession=f"A{rng.randint(100_000, 999_999)}",
        street=fake.street_address(), city_line=f"{fake.city()}, {fake.state_abbr()} {fake.zipcode()}",
        phone=phone,
    )


def make_numeric_row(test: PanelTest, rng: random.Random) -> ResultRow:
    """Value drawn around the reference range; flag printed only when outside it."""
    value = round(rng.uniform(test.low * 0.8, test.high * 1.2), test.decimals)
    raw = f"{value:.{test.decimals}f}"
    flag = "H" if value > test.high else "L" if value < test.low else None
    range_raw = f"{test.low:.{test.decimals}f} - {test.high:.{test.decimals}f}"
    return ResultRow(test.name, raw, float(raw), test.unit, range_raw, test.low, test.high, flag)


def make_rows(rng: random.Random) -> list[ResultRow]:
    """The full panel plus one qualitative row."""
    rows = [make_numeric_row(test, rng) for test in PANEL]
    name, value, reference = QUALITATIVE
    rows.append(ResultRow(name, value, None, None, reference, None, None, None))
    return rows


def row_snippet(row: ResultRow, layout: str) -> str:
    """The row as it reads on the page, whitespace-normalised (the expected provenance snippet)."""
    unit = row.unit or ""
    flag = row.flag or ""
    if layout == "ticket":
        parts = [row.name, row.raw, unit, f"({row.range_raw})", flag]
    else:
        parts = [row.name, row.raw, unit, row.range_raw, flag]
    return " ".join(part for part in parts if part)


@dataclass(frozen=True)
class Report:
    """Everything printed on one synthetic report."""

    doc_id: str
    layout: str
    seed: int
    lab_name: str
    specimen: str
    patient: Patient
    collected: date
    reported: date
    rows: list[ResultRow]


def make_report(layout: str, index: int) -> Report:
    """Build one report deterministically from (layout, index)."""
    seed = BASE_SEED + LAYOUTS.index(layout) * 100 + index
    fake = Faker("en_US")
    fake.seed_instance(seed)
    rng = random.Random(seed)
    collected = date(2025, 1, 1) + timedelta(days=rng.randint(0, 330))
    return Report(
        doc_id=f"m0-{layout}-p{index + 1}", layout=layout, seed=seed,
        lab_name=f"{fake.last_name()} Diagnostics (Synthetic)", specimen=rng.choice(["Serum", "Whole Blood"]),
        patient=make_patient(fake, rng), collected=collected, reported=collected + timedelta(days=1),
        rows=make_rows(rng),
    )


def fmt_date(report: Report, value: date) -> str:
    """Print a date in the layout's (always unambiguous) format."""
    return value.strftime(DATE_FORMATS[report.layout][0])


def header_lines(report: Report) -> list[str]:
    """Header and patient block lines; identifiers appear exactly as listed in .phi.json."""
    p = report.patient
    return [
        report.lab_name,
        f"Patient Name: {p.first} {p.last}",
        f"DOB: {fmt_date(report, p.dob)}",
        f"MRN: {p.mrn}",
        f"Accession: {p.accession}",
        f"Address: {p.street}, {p.city_line}",
        f"Phone: {p.phone}",
        f"Specimen: {report.specimen}",
        f"Collected: {fmt_date(report, report.collected)}",
        f"Reported: {fmt_date(report, report.reported)}",
    ]


def footer_line(report: Report) -> str:
    """Running footer with the 'LAST, First' name variant (exercises name propagation in M3)."""
    p = report.patient
    return f"Patient: {p.last.upper()}, {p.first} | MRN {p.mrn} | Page 1 of 1"


def draw_table(canvas: Canvas, report: Report, top: float, columns: tuple[float, ...]) -> None:
    """Result table: one printed line per row, columns at fixed x positions."""
    canvas.setFont("Helvetica-Bold", 9)
    for x, title in zip(columns, ("Test", "Result", "Unit", "Reference Range", "Flag"), strict=True):
        canvas.drawString(x, top, title)
    canvas.setFont("Helvetica", 9)
    for i, row in enumerate(report.rows, start=1):
        cells = (row.name, row.raw, row.unit or "", row.range_raw, row.flag or "")
        for x, cell in zip(columns, cells, strict=True):
            canvas.drawString(x, top - 16 * i, cell)


def draw_tabular(canvas: Canvas, report: Report) -> None:
    """Single column header, then a wide table."""
    for i, line in enumerate(header_lines(report)):
        canvas.drawString(50, 700 - 15 * i, line)
    draw_table(canvas, report, 520, (50, 210, 280, 360, 480))


def draw_two_column(canvas: Canvas, report: Report) -> None:
    """Patient block on the left, report block on the right, then the table."""
    lines = header_lines(report)
    canvas.drawString(50, 710, lines[0])
    for i, line in enumerate(lines[1:7]):
        canvas.drawString(50, 685 - 15 * i, line)
    for i, line in enumerate(lines[7:]):
        canvas.drawString(380, 685 - 15 * i, line)
    draw_table(canvas, report, 560, (50, 210, 280, 360, 480))


def draw_ticket(canvas: Canvas, report: Report) -> None:
    """Narrow receipt-style page: every row is one compact line."""
    canvas.setFont("Helvetica", 7)
    lines = header_lines(report) + [""] + [row_snippet(row, "ticket") for row in report.rows]
    for i, line in enumerate(lines):
        canvas.drawString(12, 770 - 11 * i, line)


def page_size(layout: str) -> tuple[float, float]:
    """Letter, except the narrow ticket."""
    return (3.6 * inch, 11 * inch) if layout == "ticket" else LETTER


def write_pdf(report: Report, path: Path) -> None:
    """Draw the report; `invariant=1` removes timestamps/IDs so output is byte-identical per seed."""
    canvas = Canvas(str(path), pagesize=page_size(report.layout), invariant=1)
    canvas.setTitle("Synthetic lab report")
    canvas.setFont("Helvetica", 9)
    {"tabular": draw_tabular, "two_column": draw_two_column, "ticket": draw_ticket}[report.layout](canvas, report)
    canvas.setFont("Helvetica", 7)
    canvas.drawString(12, 30, footer_line(report))
    canvas.drawString(12, 18, BANNER)
    canvas.save()


def provenance(snippet: str, origin: str = "llm_quoted") -> dict[str, object]:
    """Expected provenance: page + redacted snippet (spans are computed by the harness, not stored here)."""
    return {"page": 1, "snippet": snippet, "origin": origin}


def date_truth(report: Report, value: date, label: str) -> dict[str, object]:
    """Header-date truth: value + printed text + evidence line as it reads after redaction."""
    return {
        "status": "present", "value": value.isoformat(), "raw": fmt_date(report, value),
        "format_basis": DATE_FORMATS[report.layout][1], "ambiguity_reason": None,
        "provenance": provenance(f"{label}: [DATE]", "deterministic_header"),
    }


def row_truth(row_id: int, row: ResultRow, layout: str) -> dict[str, object]:
    """One expected result row in schema 1.1 shape."""
    kind = "numeric" if row.numeric is not None else "qualitative"
    return {
        "row_id": row_id, "test_name": row.name,
        "value": {"status": "present", "raw": row.raw, "kind": kind, "comparator": None, "numeric": row.numeric},
        "unit": {"status": "present" if row.unit else "missing", "value": row.unit},
        "reference_range": {"status": "present", "raw": row.range_raw, "low": row.low, "high": row.high},
        "flag": row.flag, "provenance": provenance(row_snippet(row, layout)),
    }


def truth_document(report: Report) -> dict[str, object]:
    """Expected extraction for the whole report."""
    lab = {"status": "present", "value": report.lab_name, "provenance": provenance(report.lab_name)}
    specimen = {"status": "present", "value": report.specimen, "provenance": provenance(f"Specimen: {report.specimen}")}
    return {
        "schema_version": "1.1",
        "report": {"lab_name": lab, "collection_date": date_truth(report, report.collected, "Collected"),
                   "report_date": date_truth(report, report.reported, "Reported"), "specimen_type": specimen},
        "results": [row_truth(i, row, report.layout) for i, row in enumerate(report.rows, start=1)],
        "extraction_notes": [],
    }


def phi_canaries(report: Report) -> list[dict[str, str]]:
    """Every identifier printed on the page, including derived variants, for leak tests."""
    p = report.patient
    pairs = [
        ("PERSON", f"{p.first} {p.last}"), ("PERSON", f"{p.last.upper()}, {p.first}"), ("PERSON", p.last),
        ("DATE_OF_BIRTH", fmt_date(report, p.dob)), ("MRN", p.mrn), ("ACCESSION", p.accession),
        ("ADDRESS", p.street), ("ADDRESS", p.city_line), ("PHONE", p.phone),
        ("DATE", fmt_date(report, report.collected)), ("DATE", fmt_date(report, report.reported)),
    ]
    return [{"category": category, "value": value} for category, value in pairs]


def meta_document(report: Report) -> dict[str, object]:
    """Generation facts for the dataset index."""
    return {"id": report.doc_id, "layout": report.layout, "variant": "clean_text_pdf", "pages": 1,
            "seed": report.seed, "generator_version": GENERATOR_VERSION, "synthetic": True}


def write_json(path: Path, payload: object) -> None:
    """Stable, diff-friendly JSON."""
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def generate(output_dir: Path) -> list[str]:
    """Write all documents; return their ids."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ids = []
    for layout in LAYOUTS:
        for index in range(PATIENTS_PER_LAYOUT):
            report = make_report(layout, index)
            write_pdf(report, output_dir / f"{report.doc_id}.pdf")
            write_json(output_dir / f"{report.doc_id}.truth.json", truth_document(report))
            write_json(output_dir / f"{report.doc_id}.phi.json", phi_canaries(report))
            write_json(output_dir / f"{report.doc_id}.meta.json", meta_document(report))
            ids.append(report.doc_id)
    return ids


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    print(f"generated {len(generate(target))} documents in {target}")
