import json
import tempfile
import unittest
from pathlib import Path
from src.annotators.labels import classify
from src.cleaners.clean import clean_text, normalize_doi
from src.extractors.extract import snippets
from src.parsers.parse import parse_file, pointer_get, source_nodes
from src.pipeline import date_normalized, run
from src.export_derived import export
from src.validators.validate import evidence_exists, numeric_valid, valid_url

class PipelineTests(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(clean_text(' A\x00  &amp; <b>B</b> '),'A & B')
        self.assertEqual(normalize_doi('https://doi.org/10.1234/ABC'),'10.1234/abc')
        self.assertIsNone(date_normalized('bad date'))
        self.assertEqual(date_normalized('2020'),'2020')
        self.assertEqual(date_normalized('2020-03'),'2020-03')
        self.assertIsNone(date_normalized('2020-99'))
        self.assertIsNone(date_normalized('March 2020'))
    def test_pointer_and_error(self):
        self.assertEqual(pointer_get({'a/b':['yes']},'/a~1b/0'),'yes')
        with self.assertRaises(ValueError): pointer_get({},'bad')
        with self.assertRaises(FileNotFoundError): parse_file('nonexistent.pdf')
    def test_numeric_and_annotations(self):
        self.assertFalse(numeric_valid('nan')); self.assertFalse(numeric_valid('inf'))
        self.assertFalse(numeric_valid('not a number')); self.assertTrue(numeric_valid(None))
        self.assertFalse(valid_url('garbage'))
        self.assertEqual(classify('Nothing is specified.')['failure_type'],'unknown')
        self.assertEqual(classify('Thermal runaway occurred.')['failure_type'],'thermal_runaway')
        self.assertEqual(classify('Short circuits occurred.')['failure_type'],'short_circuit')
        self.assertEqual(classify('A solid-state circuit breaker.')['battery_type'],'unknown')
        self.assertEqual(classify('A solid-state battery.')['battery_type'],'solid_state')
        self.assertEqual(classify('Multi-cycle laundering for PPE.')['test_method'],'unknown')
        self.assertEqual(classify('Battery cycling is measured.')['test_method'],'cycling')
    def test_html_csv_and_invalid_pdf(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/'a.html').write_text('<p>Battery safety text.</p>',encoding='utf-8')
            self.assertIn('Battery',parse_file(root/'a.html')[0][1])
            (root/'a.csv').write_text('name,description\na,battery safety\n',encoding='utf-8')
            self.assertEqual(parse_file(root/'a.csv')[1],('row 2, column description','battery safety'))
            (root/'bad.pdf').write_bytes(b'not a pdf')
            with self.assertRaises(Exception): parse_file(root/'bad.pdf')
    def test_extract_exact_original(self):
        text='The lithium-ion battery experienced thermal runaway. Other text.'
        original,cleaned=next(snippets(text))
        self.assertIn(original,text); self.assertEqual(original,cleaned)
        text='The lithium-ion battery was charged at 2.0C. The battery was measured in Fig. B for this study.'
        parts=list(snippets(text))
        self.assertEqual(len(parts),2)
        self.assertIn('2.0C',parts[0][0]); self.assertIn('Fig. B',parts[1][0])
        text='The lithium-ion battery was damaged during the incident. \u200bWe determined that the fire was a consequence of short circuits.'
        self.assertEqual(len(list(snippets(text))),2)
        text='The battery experienced thermal runaway, which can lead to hazards\nincluding fire and toxic gas. Another sentence.'
        self.assertIn('hazards\nincluding',next(snippets(text))[0])
        text='The battery fire continued during transport. \n• The thermal runaway caused further hazards. \n1 More information about the battery is available.'
        self.assertEqual(len(list(snippets(text))),3)
    def test_empty_and_dedup(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); raw=root/'data/raw'; raw.mkdir(parents=True)
            (raw/'manifest.jsonl').write_text('',encoding='utf-8')
            with self.assertRaises(ValueError): run(root)
            sentence='The lithium-ion battery experienced thermal runaway.'
            (raw/'a.json').write_text(json.dumps({'source_record':{'abstract':sentence+' '+sentence}}),encoding='utf-8')
            doc={'document_id':'a','title':'A','source_url':'https://example.org/a','raw_path':'data/raw/a.json','source_name':'crossref'}
            (raw/'manifest.jsonl').write_text(json.dumps(doc)+'\n',encoding='utf-8')
            metrics=run(root)
            self.assertEqual(metrics['records_after_dedup'],1)
            self.assertEqual(metrics['exact_duplicates_removed'],1)
            self.assertEqual(metrics['source_node_evidence_trace_rate'],1)
            self.assertEqual(metrics['required_fields_valid_rate'],1)
            self.assertEqual(export(root),1)
            sft=json.loads((root/'outputs/derived/sft_candidates.jsonl').read_text(encoding='utf-8').splitlines()[0])
            self.assertTrue(sft['human_review_required'])
            edges=[json.loads(line) for line in (root/'outputs/derived/kg_relations.jsonl').read_text(encoding='utf-8').splitlines()]
            self.assertTrue(all(e['predicate'] in ('contains_evidence','has_candidate_lexical_label') for e in edges))
    def test_bad_json_pointer_recorded(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); raw=root/'data/raw'; raw.mkdir(parents=True)
            (raw/'a.json').write_text('{}',encoding='utf-8')
            doc={'document_id':'a','raw_path':'data/raw/a.json','source_name':'crossref'}
            (raw/'manifest.jsonl').write_text(json.dumps(doc)+'\n',encoding='utf-8')
            self.assertEqual(run(root)['documents_parse_failed'],1)
    def test_html_nodes_and_source_trace(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); raw=root/'data/raw'; raw.mkdir(parents=True)
            raw_html='<main><p>First battery paragraph.</p><h2>Heading</h2><p>The battery fire started during transportation.</p></main>'
            (raw/'a.json').write_text(json.dumps({'source_record':raw_html,'extracted_text':'fabricated'}),encoding='utf-8')
            doc={'document_id':'a','title':'A','source_url':'https://example.org/a','raw_path':'data/raw/a.json','source_name':'faa'}
            parts=source_nodes(root,doc)
            self.assertEqual(len(parts),2)
            self.assertNotIn('Heading',parts[0][1]+parts[1][1])
            (raw/'manifest.jsonl').write_text(json.dumps(doc)+'\n',encoding='utf-8')
            run(root)
            row=json.loads((root/'outputs/knowledge_dataset.jsonl').read_text(encoding='utf-8').splitlines()[0])
            self.assertTrue(evidence_exists(root,doc,row))
            row['evidence_text']='fabricated'
            self.assertFalse(evidence_exists(root,doc,row))
if __name__=='__main__': unittest.main()
