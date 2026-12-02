"""Collect public bibliographic records; no API key or paid service required.

API response caches and individual source records are immutable: existing files
are reused, enabling repeat runs and recovery. Each manifest entry records
whether redistribution rights have been established for that item.
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / 'data' / 'raw'
TIMEOUT = 35
HEADERS = {'User-Agent': 'BatterySafe-DataPipeline/1.0 (non-commercial research prototype)'}


def fetch(name, url, params=None):
    cache = RAW / 'responses' / (name + '.txt')
    if cache.exists():
        return cache.read_text(encoding='utf-8')
    last = None
    for attempt in range(3):
        try:
            time.sleep(0.4)  # sequential calls remain below NCBI's 3/s ceiling
            response = requests.get(url, params=params, timeout=TIMEOUT, headers=HEADERS)
            response.raise_for_status()
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(response.text, encoding='utf-8')
            return response.text
        except requests.RequestException as exc:
            last = exc
            time.sleep(2 ** attempt)
    raise RuntimeError(f'{name}: {last}')


def clean_markup(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]*>', ' ', s or ''))).strip()


def date_crossref(obj):
    parts = (obj.get('published', {}).get('date-parts') or [[]])[0]
    return '-'.join(str(x).zfill(2 if i else 4) for i, x in enumerate(parts))


def crossref():
    text = fetch('crossref', 'https://api.crossref.org/works', {'query.bibliographic': 'lithium ion battery thermal runaway safety', 'filter': 'has-abstract:true', 'rows': 35})
    for o in json.loads(text)['message']['items']:
        yield dict(id=o.get('DOI',''), title=(o.get('title') or [''])[0], doi=o.get('DOI',''), url=o.get('URL',''), date=date_crossref(o), organization=o.get('publisher',''), text=clean_markup(o.get('abstract','')), original=o, original_location='/abstract', license='unknown; abstract rights not established')


def crossref_topic(topic):
    """Two targeted queries with a reviewed DOI allowlist, excluding off-topic hits."""
    topics={
        'bms': ('lithium ion battery management system safety fault diagnosis', {
            '10.3390/en17071568','10.1115/dscc2010-4085','10.3390/en8076509',
            '10.3390/en10101503','10.3390/batteries9010063','10.3390/en11010125'}),
        'overdischarge': ('lithium ion battery overdischarge safety failure', {
            '10.1115/1.4056271','10.31399/asm.cp.istfa2022p0047',
            '10.1149/06920.0001ecst','10.1038/srep30248',
            '10.1149/ma2026-01138mtgabs','10.2139/ssrn.7291017'})
    }
    query, allowed=topics[topic]
    text=fetch('crossref-'+topic,'https://api.crossref.org/works',{'query.bibliographic':query,'filter':'has-abstract:true','rows':50})
    for o in json.loads(text)['message']['items']:
        if o.get('DOI','').lower() not in allowed: continue
        yield dict(id=o.get('DOI',''),title=(o.get('title') or [''])[0],doi=o.get('DOI',''),url=o.get('URL',''),date=date_crossref(o),organization=o.get('publisher',''),text=clean_markup(o.get('abstract','')),original=o,original_location='/abstract',license='unknown; abstract rights not established')


def europepmc():
    text = fetch('europepmc', 'https://www.ebi.ac.uk/europepmc/webservices/rest/search', {'query':'TITLE_ABS:"lithium ion battery" AND "thermal runaway"', 'format':'json', 'pageSize':35, 'resultType':'core'})
    for o in json.loads(text)['resultList']['result']:
        id_ = o.get('id','')
        yield dict(id=id_, title=o.get('title',''), doi=o.get('doi',''), url='https://europepmc.org/article/'+o.get('source','MED')+'/'+id_, date=o.get('firstPublicationDate',''), organization=o.get('journalInfo',{}).get('journal',{}).get('title',''), text=clean_markup(o.get('abstractText','')), original=o, original_location='/abstractText', license='unknown; API open access flag does not grant abstract redistribution')


def pubmed():
    query = fetch('pubmed-search-v2','https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi', {'db':'pubmed','term':'("lithium ion battery"[Title/Abstract]) AND "thermal runaway"[Title/Abstract]','retmode':'json','retmax':35,'sort':'relevance','tool':'BatterySafeDataPipeline'})
    ids = json.loads(query)['esearchresult']['idlist']
    xml = fetch('pubmed-records-v2','https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi', {'db':'pubmed','id':','.join(ids),'retmode':'xml','tool':'BatterySafeDataPipeline'})
    for article in ET.fromstring(xml).findall('./PubmedArticle'):
        pmid=article.findtext('./MedlineCitation/PMID','')
        doi=next((x.text for x in article.findall('.//ArticleId') if x.get('IdType') == 'doi'), '') or ''
        title=''.join(article.find('.//ArticleTitle').itertext()) if article.find('.//ArticleTitle') is not None else ''
        chunks=[''.join(x.itertext()) for x in article.findall('.//Abstract/AbstractText')]
        date=article.findtext('.//Journal/JournalIssue/PubDate/Year','')
        yield dict(id=pmid,title=title,doi=doi,url='https://pubmed.ncbi.nlm.nih.gov/'+pmid+'/',date=date,organization=article.findtext('.//Journal/Title',''),text=' '.join(chunks),original=ET.tostring(article,encoding='unicode'),original_location='XML .//Abstract/AbstractText (joined)',license='unknown; abstracts may be copyrighted')


def osti():
    xml = fetch('osti','https://www.osti.gov/api/v1/records',{'search':'lithium battery thermal runaway','rows':35})
    for o in ET.fromstring(xml).findall('./record'):
        def x(tag): return (o.findtext(tag) or '').strip()
        id_=x('osti_id')
        yield dict(id=id_,title=x('title'),doi=x('doi'),url='https://www.osti.gov/biblio/'+id_,date=x('publication_date'),organization=x('research_org') or 'U.S. Department of Energy OSTI',text=x('description') or x('abstract'),original=ET.tostring(o,encoding='unicode'),original_location='XML ./description or ./abstract',license='unknown; OSTI record may have third-party rights')


def government_pages(agency):
    sources = {
        'ntsb': [
            ('dca13ia037', 'Boeing 787 battery fire investigation', 'https://www.ntsb.gov/investigations/pages/dca13ia037.aspx'),
            ('dca04mz001', 'Lithium-ion battery fire at Memphis transportation hub', 'https://www.ntsb.gov/investigations/pages/dca04mz001.aspx'),
            ('dca24fm013', 'Genius Star XI lithium-ion battery cargo fire', 'https://www.ntsb.gov/investigations/Pages/DCA24FM013.aspx'),
        ],
        'faa': [('incidents', 'Lithium Battery Incidents', 'https://www.faa.gov/hazmat/resources/lithium_batteries/incidents'),
                ('cargo-hazards', 'Common Cargo Hazards', 'https://www.faa.gov/aircraft/safety/cargosafety/cargo_hazards')],
    }
    for id_,title,url in sources[agency]:
        raw=fetch(agency+'-'+id_,url)
        soup=BeautifulSoup(raw,'html.parser')
        selector = '.ms-rtestate-field' if agency=='ntsb' else 'article'
        nodes=soup.select(selector)
        content=' '.join(n.get_text(' ',strip=True) for n in nodes)
        if not content: continue
        heads=[h.get_text(' ',strip=True) for h in soup.find_all('h1') if h.get_text(' ',strip=True) not in ('', 'Accident Location')]
        title=heads[-1] if heads else title
        yield dict(id=id_,title=title,doi='',url=url,date='',organization='U.S. National Transportation Safety Board' if agency=='ntsb' else 'U.S. Federal Aviation Administration',text=content,original=raw,original_location='HTML '+selector+' text nodes',license='U.S. government page; third-party material may have separate rights; verify before redistribution')


def government_pdf():
    url='https://www.ntsb.gov/safety/safety-studies/Documents/SR2001.pdf'
    path=RAW/'responses'/'ntsb-sr2001.pdf'
    if not path.exists():
        last=None
        for attempt in range(3):
            try:
                r=requests.get(url,timeout=TIMEOUT,headers=HEADERS)
                r.raise_for_status()
                if not r.content.startswith(b'%PDF-'): raise ValueError('Response is not PDF')
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(r.content)
                break
            except (requests.RequestException,ValueError) as e:
                last=e; time.sleep(2**attempt)
        else: raise RuntimeError(f'ntsb PDF: {last}')
    page=9
    reader=PdfReader(str(path))
    page_text=reader.pages[page-1].extract_text()
    yield dict(id='SR2001',title='Safety Risks to Emergency Responders from Lithium-Ion Battery Fires in Electric Vehicles',doi='',url=url,date='2020-11-13',organization='U.S. National Transportation Safety Board',text=page_text,original={'pdf_path':path.relative_to(ROOT).as_posix(),'page':page,'page_text':page_text},original_location='PDF page 9 (one-based), text extracted with pypdf',license='U.S. government report; third-party materials may be separately protected; verify before redistribution')


def run():
    RAW.mkdir(parents=True,exist_ok=True)
    out=[]; seen=set(); errors=[]
    for name, fn in [('crossref',crossref),('europepmc',europepmc),('osti',osti),('pubmed',pubmed),('ntsb',lambda: government_pages('ntsb')),('faa',lambda: government_pages('faa')),('ntsb_pdf',government_pdf),('crossref',lambda: crossref_topic('bms')),('crossref',lambda: crossref_topic('overdischarge'))]:
        count=0
        try:
            for o in fn():
                doi=o['doi'].lower().strip().removeprefix('https://doi.org/')
                key=doi or re.sub(r'\W+', '', o['title'].lower())
                if not key or key in seen or len(o['text'])<100 or not o['url'] or not o['id']:
                    continue
                seen.add(key)
                ident=name+'-'+hashlib.sha256(o['id'].encode()).hexdigest()[:12]
                path=RAW/'records'/(ident+'.json')
                path.parent.mkdir(parents=True,exist_ok=True)
                if not path.exists():
                    record={'source_record':o['original'],'source_text_location':o['original_location'],'extracted_text':o['text'], 'extraction_note':'Markup text nodes extracted and joined; see source_text_location.'}
                    path.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
                stored=json.loads(path.read_text(encoding='utf-8'))
                source_type='government PDF report' if name=='ntsb_pdf' else ('government HTML report' if name in ('ntsb','faa') else 'research publication metadata and abstract')
                out.append({'document_id':ident,'title':o['title'],'source_url':o['url'],'source_name':name,'organization':o['organization'],'publication_date':o['date'],'doi':o['doi'],'source_type':source_type,'raw_path':path.relative_to(ROOT).as_posix(),'license':o['license'],'redistribution_status':'unknown; verify item-level rights before redistributing','retrieved_at':dt.datetime.fromtimestamp(path.stat().st_mtime,dt.timezone.utc).isoformat(),'text':stored['extracted_text'],'text_location':'/extracted_text','original_text_location':stored['source_text_location']})
                count+=1
                if count>=6: break
        except Exception as exc:
            errors.append({'source':name,'error':f'{type(exc).__name__}: {exc}'})
        print(name,count,flush=True)
    path=RAW/'manifest.jsonl'
    (RAW/'collection_errors.json').write_text(json.dumps(errors,ensure_ascii=False,indent=2),encoding='utf-8')
    if errors and path.exists():
        print('Previous manifest preserved after collection errors; inspect collection_errors.json.',flush=True)
        raise SystemExit(1)
    path.write_text(''.join(json.dumps(o,ensure_ascii=False)+'\n' for o in out),encoding='utf-8')
    print('documents',len(out),'errors',len(errors))
    if not out: raise SystemExit(1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT/'build/collection',
                        help='Local destination for raw responses and the document manifest')
    args = parser.parse_args()
    ROOT = args.root.resolve()
    RAW = ROOT/'data/raw'
    run()
