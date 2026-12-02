import html
import re
import unicodedata

def clean_steps(value):
    value = unicodedata.normalize('NFKC', value)
    yield 'unicode_nfkc', value
    value = html.unescape(value)
    yield 'html_entity', value
    value = re.sub(r'<[^>]*>', ' ', value)
    yield 'markup', value
    value = ''.join(c for c in value if c in '\n\t' or unicodedata.category(c)[0] != 'C')
    yield 'control_and_format_characters', value
    yield 'whitespace', re.sub(r'\s+', ' ', value).strip()

def clean_text(value):
    for _, value in clean_steps(value):
        pass
    return value

def normalize_doi(value):
    if not value:
        return None
    value = re.sub(r'^\s*(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', str(value), flags=re.I).strip()
    return value.lower() or None
