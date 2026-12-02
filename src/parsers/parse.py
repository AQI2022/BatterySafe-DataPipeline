"""Read local source documents without altering their raw contents."""
import csv
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from bs4 import BeautifulSoup

def pointer_get(obj, pointer):
    if pointer == '':
        return obj
    if not pointer.startswith('/'):
        raise ValueError('JSON pointer must start with /')
    for segment in pointer[1:].split('/'):
        segment = segment.replace('~1', '/').replace('~0', '~')
        obj = obj[int(segment)] if isinstance(obj, list) else obj[segment]
    return obj

def parse_file(path, pointer=None):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    suffix = path.suffix.lower()
    if suffix == '.json':
        obj = json.loads(path.read_text(encoding='utf-8-sig'))
        if pointer is None:
            raise ValueError('JSON documents require an evidence pointer')
        value = pointer_get(obj, pointer)
        if not isinstance(value, str):
            raise ValueError('Evidence pointer must select a string')
        return [(pointer, value)]
    if suffix in ('.html', '.htm'):
        return [('file text', path.read_text(encoding='utf-8-sig'))]
    if suffix == '.csv':
        with path.open(encoding='utf-8-sig', newline='') as handle:
            rows = list(csv.DictReader(handle))
        return [(f'row {i + 2}, column {key}', value) for i, row in enumerate(rows)
                for key, value in row.items() if isinstance(value, str) and value]
    if suffix == '.pdf':
        try:
            import fitz
        except ImportError:
            fitz = None
        try:
            if fitz:
                with fitz.open(path) as doc:
                    result = [(f'page {index + 1}, extracted text', page.get_text()) for index, page in enumerate(doc)]
            else:
                try:
                    from pypdf import PdfReader
                except ImportError as exc:
                    raise RuntimeError('PDF parser requires PyMuPDF or pypdf') from exc
                result = [(f'page {index + 1}, extracted text', page.extract_text() or '') for index, page in enumerate(PdfReader(path).pages)]
        except Exception as exc:
            raise ValueError(f'PDF parsing failed: {exc}') from exc
        result = [(loc, text) for loc, text in result if text.strip()]
        if not result:
            raise ValueError('No extractable PDF text; possible scanned PDF requires OCR')
        return result
    raise ValueError(f'Unsupported file format: {suffix}')

def extract_pdf_tables(path):
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError('PDF table extraction requires optional pdfplumber') from exc
    with pdfplumber.open(path) as pdf:
        return [(page_no, table_no, table) for page_no, page in enumerate(pdf.pages, 1)
                for table_no, table in enumerate(page.extract_tables(), 1)]

def source_nodes(root, doc):
    """Independently rebuild individual source fields/nodes from retained API response.

    Character positions apply to the decoded node text, not serialized markup bytes.
    No joining of distinct XML abstract or HTML block elements is allowed.
    """
    path=(Path(root) / doc['raw_path']).resolve()
    if not path.is_relative_to((Path(root) / 'data/raw').resolve()):
        raise ValueError('Raw path must stay in data/raw')
    wrapper=json.loads(path.read_text(encoding='utf-8-sig'))
    source=wrapper['source_record']
    name=doc['source_name'].lower()
    if isinstance(source,dict) and 'pdf_path' in source:
        pdf_path=(Path(root)/source['pdf_path']).resolve()
        if not pdf_path.is_relative_to((Path(root)/'data/raw').resolve()): raise ValueError('PDF path outside raw data')
        try:
            from pypdf import PdfReader
            page=int(source['page'])
            if page < 1: raise ValueError('PDF page numbers start at 1')
            text=PdfReader(pdf_path).pages[page-1].extract_text() or ''
        except Exception as exc:
            raise ValueError(f'Unable to parse selected PDF page: {exc}') from exc
        return [(f"PDF {source['pdf_path']} page {page} extracted text",text)]
    if name in ('crossref','europepmc'):
        key='abstract' if name == 'crossref' else 'abstractText'
        value=source[key]
        soup=BeautifulSoup(value, 'html.parser')
        nodes=soup.find_all(['p'])
        if not nodes: return [(f'/source_record/{key}; decoded field text',soup.get_text())]
        return [(f'/source_record/{key}; p[{i}] decoded text',n.get_text()) for i,n in enumerate(nodes,1)]
    if name in ('osti','pubmed'):
        try:
            xml=ET.fromstring(source)
        except ET.ParseError as exc:
            raise ValueError(f'Invalid source XML: {exc}') from exc
        if name == 'osti':
            nodes=xml.findall('./description') or xml.findall('./abstract')
            selector='./description or ./abstract'
        else:
            nodes=xml.findall('.//Abstract/AbstractText')
            selector='.//Abstract/AbstractText'
        return [(f'/source_record XML {selector}[{i}] decoded text',''.join(n.itertext())) for i,n in enumerate(nodes,1)]
    if name in ('ntsb','faa'):
        soup=BeautifulSoup(source,'html.parser')
        parents=soup.select('.ms-rtestate-field') if name == 'ntsb' else soup.select('main')
        out=[]
        for i,parent in enumerate(parents,1):
            for j,node in enumerate(parent.find_all(['p','li']),1):
                out.append((f'/source_record HTML {".ms-rtestate-field" if name == "ntsb" else "main"}[{i}] p-or-li[{j}] decoded text',node.get_text()))
        return out
    raise ValueError(f'Unsupported source_record format: {name}')
