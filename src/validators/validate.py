import math
import re
from src.parsers.parse import source_nodes
def valid_url(value):
    return bool(re.match(r'^https?://[^\s/]+', str(value or '')))
def evidence_exists(root, doc, record):
    try:
        location, span = record['evidence_location'].rsplit('; chars ',1)
        start,end=map(int,span.split(':'))
        return any(loc == location and text[start:end] == record['evidence_text'] for loc,text in source_nodes(root,doc))
    except (OSError, ValueError, KeyError, IndexError, TypeError, RuntimeError):
        return False
def numeric_valid(value):
    if value in ('', None): return True
    try: return math.isfinite(float(value))
    except (ValueError, TypeError): return False
