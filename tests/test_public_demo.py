import csv
import json
import tempfile
import unittest
from pathlib import Path

from demo import demo, read_aging_excerpt
from src.aging_workbook import HEADERS, ROOT


class PublicDemoTests(unittest.TestCase):
    def test_offline_demo_reproduces_evidence_offsets(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            summary = demo(out)
            self.assertEqual((summary["aging_rows"], summary["numeric_cells"]), (8, 48))
            self.assertEqual(summary["text_candidates"], 2)
            rows = [json.loads(s) for s in (out/"outputs/knowledge_dataset.jsonl").read_text(encoding="utf-8").splitlines()]
            for row in rows:
                text = json.loads((out/row["raw_path"]).read_text())["source_record"]["abstract"]
                start, end = map(int, row["evidence_location"].rsplit("chars ", 1)[1].split(":"))
                self.assertEqual(text[start:end], row["evidence_text"])

    def test_preserved_aging_source_coordinates(self):
        rows = read_aging_excerpt(ROOT/"examples/aging_rows.csv")
        self.assertEqual(rows[1]["state_of_health"], 0.975)
        self.assertEqual(rows[1]["evidence_location"], "Arkusz1!A6:G6")
        self.assertIsNone(rows[1]["cell_name_as_printed"])

    def test_refuses_nonfinite_or_repeated_aging_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"excerpt.csv"
            for first_value, duplicate in (("NaN", False), ("15", True)):
                with path.open("w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(["source_row", "cell_name", *HEADERS])
                    row = [5, "A", first_value, 1, 1, 1, 1, 1]
                    writer.writerow(row)
                    if duplicate:
                        writer.writerow(row)
                with self.assertRaises(ValueError):
                    read_aging_excerpt(path)
