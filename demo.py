"""Run two attributed public examples entirely offline."""
import argparse
import csv
import json
import math
import shutil
from pathlib import Path

from src.aging_workbook import DOI, FIELDS, HEADERS, LANDING
from src.export_derived import export
from src.pipeline import ROOT, run


def read_aging_excerpt(path):
    """Transcribe workbook coordinates alongside the numerical values."""
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["source_row", "cell_name", *HEADERS]:
            raise ValueError("Unexpected aging excerpt columns")
        rows = []
        seen = set()
        for source in reader:
            number = int(source["source_row"])
            if number < 5 or number in seen:
                raise ValueError("Invalid or duplicate workbook row")
            seen.add(number)
            values = [float(source[key]) if source[key] else None for key in HEADERS]
            if any(value is not None and not math.isfinite(value) for value in values):
                raise ValueError("Nonfinite workbook measurement")
            rows.append(dict(zip(FIELDS, values), source_url=LANDING, doi=DOI,
                             evidence_location=f"Arkusz1!A{number}:G{number}",
                             cell_name_as_printed=source["cell_name"] or None))
    if not rows:
        raise ValueError("Empty workbook excerpt")
    return rows


def demo(output):
    output = Path(output)
    source = ROOT / "examples"
    raw = output / "data/raw"
    raw.mkdir(parents=True, exist_ok=True)
    target = raw / "overdischarge_excerpt.json"
    shutil.copyfile(source / target.name, target)
    # The character spans refer to the two-sentence excerpt preserved in this file.
    doc = {"document_id": "guo-2016-abstract-excerpt", "title": "Mechanism of the entire overdischarge process and overdischarge-induced internal short circuit in lithium-ion batteries",
           "source_url": "https://doi.org/10.1038/srep30248", "doi": "10.1038/srep30248",
           "source_name": "crossref", "source_type": "research abstract excerpt",
           "organization": "Scientific Reports", "publication_date": "2016-07-22",
           "raw_path": "data/raw/overdischarge_excerpt.json",
           "redistribution_status": "CC BY 4.0; see DATA_NOTICES.md"}
    (raw / "manifest.jsonl").write_text(json.dumps(doc) + "\n", encoding="utf-8")
    metrics = run(output)
    derived = export(output)
    measures = read_aging_excerpt(source / "aging_rows.csv")
    samples = output / "outputs/aging_excerpt.jsonl"
    samples.write_text("".join(json.dumps(row) + "\n" for row in measures), encoding="utf-8")
    summary = {"documents": metrics["documents_parse_success"],
               "text_candidates": metrics["records_after_dedup"],
               "additional_retrieval_passages": metrics["rag_only_candidates"],
               "derived_passages": derived, "trace_rate": metrics["source_node_evidence_trace_rate"],
               "schema_valid_rate": metrics["json_schema_valid_rate"],
               "aging_rows": len(measures),
               "numeric_cells": sum(row[field] is not None for row in measures for field in FIELDS)}
    (output / "outputs/demo_summary.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT/"build/demo",
                        help="Directory for the demo's generated files")
    args = parser.parse_args()
    print(json.dumps(demo(args.out), indent=2))
