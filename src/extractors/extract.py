import re
from src.cleaners.clean import clean_text
TOPIC = re.compile(r'\b(?:batter(?:y|ies)|lithium[- ]ion|li[- ]ion|thermal runaway|short[- ]circuit|overcharg\w*|over[- ]?discharg\w*|fire|failure|degradation|electrolyte|electrode|cells?)\b', re.I)
def snippets(text):
    start = 0
    # PDF extractors insert newlines at layout wraps; only punctuation followed
    # by a new sentence is a boundary, not a bare newline.
    boundaries = list(re.finditer(r'(?<=[.!?])\s+(?=[\u200b\ufeff]*[A-Z(\u2022]|[0-9]+\s)', text))
    boundaries.append(None)
    for boundary in boundaries:
        end = boundary.start() if boundary else len(text)
        prefix = text[start:end]
        # Avoid splitting figure references, scientific abbreviations and initials.
        if boundary and re.search(r'(?:\b(?:Fig|Figs|Dr|Mr|Ms|vs|e\.g|i\.e|et al)|\b[A-Z])\.$', prefix):
            continue
        original = prefix.strip()
        start = boundary.end() if boundary else len(text)
        cleaned = clean_text(original)
        if 35 <= len(cleaned) <= 1500 and TOPIC.search(cleaned):
            yield original, cleaned
