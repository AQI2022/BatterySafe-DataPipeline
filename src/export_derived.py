"""Export evidence-grounded RAG and QA candidates separately from facts."""
import argparse
import json
from pathlib import Path
from src.pipeline import ROOT

def export(root=ROOT):
    root=Path(root)
    records=[json.loads(line) for line in (root/'outputs/knowledge_dataset.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    structured_ids={row['record_id'] for row in records}
    records += [json.loads(line) for line in (root/'outputs/rag_candidates.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    target=root/'outputs/derived'; target.mkdir(parents=True,exist_ok=True)
    documents={d['document_id']:d for d in (json.loads(line) for line in (root/'data/raw/manifest.jsonl').read_text(encoding='utf-8').splitlines() if line.strip())}
    entities={}; relations=[]
    with (target/'rag.jsonl').open('w',encoding='utf-8') as rag, (target/'qa_candidates.jsonl').open('w',encoding='utf-8') as qa, (target/'sft_candidates.jsonl').open('w',encoding='utf-8') as sft:
        for row in records:
            metadata={k:row[k] for k in ('record_id','document_id','title','source_url','raw_path','evidence_location','review_status')}
            metadata['redistribution_status']=documents[row['document_id']].get('redistribution_status','unknown')
            rag.write(json.dumps({'text':row['content'],'metadata':metadata,'derived':True},ensure_ascii=False)+'\n')
            question=f"What does the cited source state in record {row['record_id']}?"
            qa.write(json.dumps({'question':question,'answer':row['content'],'evidence_text':row['evidence_text'],'metadata':metadata,'derived':True,'human_review_required':True},ensure_ascii=False)+'\n')
            sft.write(json.dumps({'messages':[{'role':'user','content':question},{'role':'assistant','content':row['content']}],'metadata':metadata,'evidence_text':row['evidence_text'],'derived':True,'human_review_required':True},ensure_ascii=False)+'\n')
            document_id='document:'+row['document_id']; evidence_id='evidence:'+row['record_id']
            entities[document_id]={'id':document_id,'type':'document','label':row['title'],'source_url':row['source_url']}
            entities[evidence_id]={'id':evidence_id,'type':'evidence','label':row['content'],'source_url':row['source_url'],'evidence_location':row['evidence_location']}
            relations.append({'subject':document_id,'predicate':'contains_evidence','object':evidence_id,'source_url':row['source_url'],'evidence_location':row['evidence_location'],'derived':True})
            for field in (('battery_type','failure_type','test_method','safety_measure') if row['record_id'] in structured_ids else ()):
                for label in row[field].split(';'):
                    if label == 'unknown': continue
                    label_id=f'candidate_label:{field}:{label}'
                    entities[label_id]={'id':label_id,'type':'candidate_lexical_label','label':label,'field':field}
                    relations.append({'subject':evidence_id,'predicate':'has_candidate_lexical_label','object':label_id,'source_url':row['source_url'],'evidence_location':row['evidence_location'],'derived':True})
    for name, rows in (('kg_entities.jsonl',entities.values()),('kg_relations.jsonl',relations)):
        with (target/name).open('w',encoding='utf-8') as handle:
            for item in rows: handle.write(json.dumps(item,ensure_ascii=False)+'\n')
    return len(records)
if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--root',type=Path,default=ROOT)
    print(f'Exported {export(parser.parse_args().root)} derived candidates per format.')
