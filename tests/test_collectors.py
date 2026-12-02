"""Network behavior is exercised with controlled fakes, not external calls."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import requests

from src.collectors import collect


def test_fetch_retry_then_cache_survives_offline(tmp_path):
    class Response:
        text = 'recovered response'
        def raise_for_status(self): pass
    with patch.object(collect, 'RAW', tmp_path), patch.object(collect.time, 'sleep'), patch.object(collect.requests, 'get', side_effect=[requests.Timeout(), requests.Timeout(), Response()]) as get:
        assert collect.fetch('sample', 'https://example.invalid') == 'recovered response'
        assert get.call_count == 3
    with patch.object(collect, 'RAW', tmp_path), patch.object(collect.requests, 'get', side_effect=AssertionError('cache should prevent network')):
        assert collect.fetch('sample', 'https://example.invalid') == 'recovered response'
    assert (tmp_path / 'responses' / 'sample.txt').read_text(encoding='utf8') == 'recovered response'


def test_fetch_records_exhausted_retries(tmp_path):
    with patch.object(collect, 'RAW', tmp_path), patch.object(collect.time, 'sleep'), patch.object(collect.requests, 'get', side_effect=requests.Timeout('offline')) as get:
        with unittest.TestCase().assertRaisesRegex(RuntimeError, 'offline'):
            collect.fetch('offline', 'https://example.invalid')
        assert get.call_count == 3
        assert not (tmp_path / 'responses' / 'offline.txt').exists()


def test_failed_source_does_not_discard_other_results(tmp_path):
    def fail(): raise RuntimeError('simulated offline')
    record={'id':'one','title':'Battery safety report','doi':'10.1234/test',
            'url':'https://example.invalid/one','date':'2020', 'organization':'Test',
            'text':'A' * 120,'original':{'abstract':'A' * 120},
            'original_location':'/abstract','license':'unknown'}
    raw=tmp_path/'data'/'raw'
    with patch.object(collect,'ROOT',tmp_path), patch.object(collect,'RAW',raw), \
         patch.object(collect,'crossref',fail), patch.object(collect,'europepmc',lambda: [record]), \
         patch.object(collect,'osti',lambda: []), patch.object(collect,'pubmed',lambda: []), \
         patch.object(collect,'government_pages',lambda agency: []), patch.object(collect,'government_pdf',lambda: []), patch.object(collect,'crossref_topic',lambda topic: []):
        collect.run()
    errors=json.loads((raw/'collection_errors.json').read_text(encoding='utf8'))
    assert len(errors)==1 and errors[0]['source']=='crossref' and 'simulated offline' in errors[0]['error']
    rows=(raw/'manifest.jsonl').read_text(encoding='utf8').splitlines()
    assert len(rows)==1 and json.loads(rows[0])['source_name']=='europepmc'


def test_failure_preserves_existing_manifest(tmp_path):
    raw=tmp_path/'data'/'raw'
    raw.mkdir(parents=True)
    manifest=raw/'manifest.jsonl'
    manifest.write_text('previous manifest\n',encoding='utf8')
    def fail(): raise RuntimeError('offline')
    with patch.object(collect,'ROOT',tmp_path), patch.object(collect,'RAW',raw), \
         patch.object(collect,'crossref',fail), patch.object(collect,'europepmc',lambda: []), \
         patch.object(collect,'osti',lambda: []), patch.object(collect,'pubmed',lambda: []), \
         patch.object(collect,'government_pages',lambda agency: []), patch.object(collect,'government_pdf',lambda: []), patch.object(collect,'crossref_topic',lambda topic: []):
        with unittest.TestCase().assertRaises(SystemExit): collect.run()
    assert manifest.read_text(encoding='utf8')=='previous manifest\n'
    assert json.loads((raw/'collection_errors.json').read_text(encoding='utf8'))[0]['source']=='crossref'


class CollectorTests(unittest.TestCase):
    def test_cache_and_retry(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d: test_fetch_retry_then_cache_survives_offline(Path(d))

    def test_exhausted_retry(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d: test_fetch_records_exhausted_retries(Path(d))

    def test_source_isolation(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d: test_failed_source_does_not_discard_other_results(Path(d))

    def test_previous_manifest_preserved(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d: test_failure_preserves_existing_manifest(Path(d))
