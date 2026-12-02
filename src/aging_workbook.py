"""Verify and parse the published v1 NMC cyclic aging workbook (CC BY 4.0)."""
import argparse
import csv
import hashlib
import json
import math
import time
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

import requests
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
DOI = "10.17632/k6v83s2xdm.1"
LANDING = "https://data.mendeley.com/datasets/k6v83s2xdm/1"
FILE = "https://data.mendeley.com/public-files/datasets/k6v83s2xdm/files/3ea7e375-b920-472c-8d0c-5346d063982a/file_downloaded"
# Published by the repository in the file listing for version 1.
SHA = "1a4a3c543c34c78cc1d2592795d423611c05725b27efea0e241ecf95a8cc69d8"
HEADERS = ("Ambient temperature", "Discharging current", "Depth of discharge",
           "Average charging current", "State of Health", "dSOH/dNeq")
FIELDS = ("ambient_temperature", "discharging_current", "depth_of_discharge",
          "average_charging_current", "state_of_health", "dSOH_dNeq")


def acquire(path, offline):
    if not path.exists():
        if offline:
            raise FileNotFoundError("Download the v1 aging workbook first")
        for attempt in range(3):
            try:
                response = requests.get(FILE, timeout=(10, 40))
                response.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 2:
                    raise
                time.sleep(2**attempt)
        if hashlib.sha256(response.content).hexdigest() != SHA:
            raise ValueError("Unexpected workbook checksum; original preserved")
        path.parent.mkdir(parents=True, exist_ok=True)
        # Atomically publish a complete snapshot. Recheck the published bytes below.
        from os import link
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(response.content)
        try:
            try:
                link(temporary, path)
            except FileExistsError:
                pass
        finally:
            temporary.unlink(missing_ok=True)
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != SHA:
        raise ValueError("Workbook has changed; no data exported")
    return content


def parse(content):
    book = load_workbook(BytesIO(content), read_only=True, data_only=True)
    try:
        sheet = book["Arkusz1"]
        if tuple(c.value for c in sheet[3][1:7]) != HEADERS:
            raise ValueError("Workbook schema changed")
        rows, skipped = [], []
        for i, cells in enumerate(sheet.iter_rows(min_row=5, max_col=7, values_only=True), 5):
            values = cells[1:]
            if not any(isinstance(v, (float, int)) for v in values):
                continue
            if not all(v is None or type(v) in (float, int) and math.isfinite(v) for v in values):
                skipped.append(i)
                continue
            row = dict(zip(FIELDS, values))
            row.update(document_id="mendeley-k6v83s2xdm-v1", doi=DOI, source_url=LANDING,
                       evidence_location=f"Arkusz1!A{i}:G{i}", cell_name_as_printed=cells[0])
            rows.append(row)
    finally:
        book.close()
    if not rows:
        raise ValueError("Empty numerical table")
    return rows, skipped


def run(root, offline):
    path = root / "data/raw/mendeley-v1/NMC_cycling_data.xlsx"
    content = acquire(path, offline)
    rows, skipped = parse(content)
    output = root / "data/processed/aging_measurements.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "title": "NMC cell 2600 mAh cyclic aging data", "version": 1,
        "authors": ["Damian Burzyński", "Leszek Kasprzyk"], "publication_date": "2021-01-05",
        "doi": DOI, "source_url": LANDING, "download_url": FILE, "rights": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "changes": "Transcribed numeric rows, renamed columns, added source identifiers and cell addresses.",
        "related_article": "A Novel Method for the Modelling of the State of Health of Lithium-Ion Cells Using Machine Learning for Practical Applications",
        "raw_path": path.relative_to(root).as_posix(), "sha256": SHA,
        "local_snapshot_time_utc": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
        "rows": len(rows), "skipped_mixed_type_rows": skipped,
        "empty_numeric_cells": {k: sum(r[k] is None for r in rows) for k in FIELDS},
        "source_headers": dict(zip(FIELDS, HEADERS)), "source_units": "Units are not printed in the six column headers. Original values and scale preserved.",
        "cell_name": "Column A transcribed literally. Blank and merged cells are not imputed.",
    }
    summary_path = root / "outputs/aging_source.json"
    summary_path.parent.mkdir(exist_ok=True)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    print(json.dumps(run(args.root, args.offline), ensure_ascii=False, indent=2))
