"""Offline, evidence-first processing of the collected manifest."""
import argparse
import csv
import hashlib
import json
import re
from datetime import date
from collections import Counter
from pathlib import Path
import numpy as np
import pandas as pd
from src.parsers.parse import source_nodes
from src.cleaners.clean import clean_text, normalize_doi
from src.extractors.extract import snippets
from src.annotators.labels import classify
from src.validators.validate import evidence_exists, valid_url, numeric_valid

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ['record_id','document_id','title','source_type','publication_date','organization','source_name','source_url','doi','raw_path','content','battery_type','failure_type','failure_cause','trigger_condition','observed_phenomenon','test_method','measured_value','unit','normalized_value','normalized_unit','safety_measure','risk_level','evidence_text','evidence_location','extraction_method','review_status']

def date_normalized(value):
    if not value: return None
    value = str(value).strip()
    if re.fullmatch(r'\d{4}', value): return value
    if re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', value): return value
    try:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)?',value): return None
        return date.fromisoformat(value[:10]).isoformat()
    except (TypeError, ValueError, OverflowError): return None

def run(root=ROOT):
    root = Path(root)
    manifest = root / 'data/raw/manifest.jsonl'
    if not manifest.exists(): raise FileNotFoundError(f'Missing manifest: {manifest}; run collector first')
    docs = [json.loads(line) for line in manifest.read_text(encoding='utf-8').splitlines() if line.strip()]
    if not docs: raise ValueError('Manifest is empty')
    ids = [doc['document_id'] for doc in docs]
    if len(ids) != len(set(ids)): raise ValueError('Duplicate document_id in manifest')
    (root / 'outputs').mkdir(parents=True, exist_ok=True)
    (root / 'data/interim').mkdir(parents=True, exist_ok=True)
    (root / 'reports').mkdir(parents=True, exist_ok=True)
    doc_index = {d['document_id']: d for d in docs}
    records, rag_candidates, comparisons, failures = [], [], [], []
    seen = set()
    candidate_count = 0
    duplicates = 0
    parsed = 0
    for doc in docs:
        try:
            parts = source_nodes(root, doc)
            if not any(text.strip() for _, text in parts): raise ValueError('Empty extracted source text')
            parsed += 1
        except (OSError, ValueError, KeyError, IndexError, TypeError, RuntimeError) as exc:
            failures.append({'document_id':doc.get('document_id'), 'error':str(exc)})
            continue
        for location, text in parts:
            offset = 0
            for raw, cleaned in snippets(text):
                candidate_count += 1
                key = clean_text(cleaned).casefold()
                if key in seen:
                    duplicates += 1
                    continue
                seen.add(key)
                start = text.find(raw,offset)
                if start < 0: raise ValueError('Snippet was not found in its source node')
                offset=start+len(raw)
                exact_location=f'{location}; chars {start}:{offset}'
                record = {field: None for field in FIELDS}
                record.update({
                    'record_id': hashlib.sha256((doc['document_id'] + '\n' + exact_location + '\n' + raw).encode('utf-8')).hexdigest()[:20],
                    'document_id': doc['document_id'], 'title': clean_text(doc.get('title') or ''),
                    'source_type': doc.get('source_type'), 'publication_date': date_normalized(doc.get('publication_date')),
                    'organization': doc.get('organization'), 'source_name': doc.get('source_name'),
                    'source_url': doc.get('source_url'), 'doi': normalize_doi(doc.get('doi')),
                    'raw_path': doc.get('raw_path'), 'content': cleaned,
                    'evidence_text': raw, 'evidence_location': exact_location,
                    'extraction_method': 'rule_sentence_keyword', 'review_status':'unreviewed',
                })
                record.update(classify(cleaned))
                if doc['source_name'].lower() == 'ntsb' and re.search(r'\bfire\s+(?:destroyed|started|flared|erupted|occurred|spread)\b',cleaned,re.I):
                    record['observed_phenomenon'] = raw
                page_description = bool(re.search(r'\bwebsite\b.{0,35}\b(?:highlights|provides|describes|offers)\b',cleaned,re.I))
                # General FAA cargo page covers many hazards, not just batteries.
                # Require explicit battery context for this specific multi-hazard page.
                generic_faa = (doc['source_name'].lower() == 'faa' and 'cargo_hazards' in doc['source_url'] and not re.search(r'\b(?:batter(?:y|ies)|lithium|cells?)\b',cleaned,re.I))
                if page_description or generic_faa or all(record[field] == 'unknown' for field in ('failure_type','test_method','safety_measure')):
                    rag_candidates.append(record)
                    continue
                records.append(record)
                comparisons.append({'record_id':record['record_id'], 'before':raw,'after':cleaned,'changed':raw != cleaned})
    with (root / 'outputs/knowledge_dataset.jsonl').open('w',encoding='utf-8',newline='\n') as handle:
        for row in records: handle.write(json.dumps(row,ensure_ascii=False)+'\n')
    pd.DataFrame(records,columns=FIELDS).to_csv(root / 'outputs/knowledge_dataset.csv',index=False,encoding='utf-8-sig')
    with (root / 'outputs/rag_candidates.jsonl').open('w',encoding='utf-8',newline='\n') as handle:
        for row in rag_candidates: handle.write(json.dumps(row,ensure_ascii=False)+'\n')
    normalized_docs=[]
    for doc in docs:
        normalized=dict(doc)
        for field in ('title','organization','source_type'):
            if normalized.get(field): normalized[field]=clean_text(str(normalized[field]))
        normalized['doi']=normalize_doi(doc.get('doi'))
        normalized['publication_date']=date_normalized(doc.get('publication_date'))
        normalized.pop('text',None)
        normalized_docs.append(normalized)
    pd.DataFrame(normalized_docs).to_csv(root / 'outputs/documents.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(comparisons,columns=['record_id','before','after','changed']).to_csv(root / 'data/interim/cleaning_comparison.csv',index=False,encoding='utf-8-sig')
    (root / 'data/interim/parse_failures.json').write_text(json.dumps(failures,ensure_ascii=False,indent=2),encoding='utf-8')
    required = ['record_id','document_id','title','source_url','raw_path','content','evidence_text','evidence_location','extraction_method','review_status']
    valid = [all(row.get(k) not in (None,'') for k in required) and valid_url(row['source_url']) and all(numeric_valid(row[k]) for k in ('measured_value','normalized_value')) for row in records]
    trace = [evidence_exists(root,doc_index[row['document_id']],row) and valid_url(row['source_url']) for row in records]
    rag_trace = [evidence_exists(root,doc_index[row['document_id']],row) and valid_url(row['source_url']) for row in rag_candidates]
    unique = len({r['content'].casefold() for r in records})
    from jsonschema import Draft202012Validator
    schema = json.loads((root / 'schemas/knowledge_record.schema.json').read_text(encoding='utf-8')) if (root / 'schemas/knowledge_record.schema.json').exists() else json.loads((ROOT / 'schemas/knowledge_record.schema.json').read_text(encoding='utf-8'))
    validator = Draft202012Validator(schema)
    schema_valid = [validator.is_valid(row) for row in records]
    metrics = {
       'documents_manifest':len(docs), 'documents_parse_success':parsed, 'documents_parse_failed':len(failures),
       'parse_success_rate':parsed/len(docs), 'candidate_snippets_before_dedup':candidate_count,
       'exact_duplicates_removed':duplicates, 'records_after_dedup':len(records), 'rag_only_candidates':len(rag_candidates),
       'documents_with_structured_candidates':len({r['document_id'] for r in records}),
       'exact_duplicate_rate_after_dedup':(len(records)-unique)/len(records) if records else None,
       'required_fields_valid_rate':sum(valid)/len(valid) if valid else None,
       'json_schema_valid_rate':sum(schema_valid)/len(schema_valid) if schema_valid else None,
       'source_node_evidence_trace_rate':sum(trace)/len(trace) if trace else None,
       'rag_source_node_evidence_trace_rate':sum(rag_trace)/len(rag_trace) if rag_trace else None,
       'trace_scope':'Valid URL plus exact substring and character offsets in decoded original source_record node or extracted PDF page; text extraction and source semantics require separate review.',
       'content_changed_by_cleaning':sum(x['changed'] for x in comparisons),
       'doi_normalized_documents':sum(normalize_doi(d.get('doi')) != d.get('doi') for d in docs),
       'publication_dates_changed_or_invalid':sum(date_normalized(d.get('publication_date')) != d.get('publication_date') for d in docs),
       'completeness_by_field':{key:sum(r.get(key) not in (None,'','unknown') for r in records)/len(records) if records else None for key in FIELDS},
       'numeric_unit_consistency':{'records_with_numeric_value':sum(r['measured_value'] is not None for r in records), 'consistent':None,'note':'No numeric inference performed; not applicable when no values.'},
       'extraction_accuracy':None, 'annotation_accuracy':None, 'human_reviewed_records':0,
       'labels_note':'Candidate keyword labels, not confirmed causal assertions.',
       'cleaning_rules':['Unicode NFKC','HTML entity decoding','HTML tag removal','control character removal','whitespace normalization','DOI prefix removal and lowercase','publication date normalization','exact normalized snippet deduplication'],
    }
    (root / 'outputs/quality_metrics.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2),encoding='utf-8')
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig,ax=plt.subplots(figsize=(6,4))
        ax.bar(['Before dedup','After dedup','Structured','RAG only'],[candidate_count,len(records)+len(rag_candidates),len(records),len(rag_candidates)],color=['#9aa7b8','#5f8892','#1c7185','#849c8c'])
        ax.set_ylabel('Evidence snippets'); ax.set_title('Measured cleaning and routing')
        fig.tight_layout(); fig.savefig(root / 'reports/cleaning_comparison.png',dpi=150); plt.close(fig)
    except ImportError: pass
    return metrics

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    args=parser.parse_args()
    print(json.dumps(run(args.root),ensure_ascii=False,indent=2))
if __name__ == '__main__': main()
