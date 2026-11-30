"""Crossref DOI and title lookups, preserving all matching versions."""
import re
from urllib.parse import quote, urlencode
from ..bibparse import plain, squash
from ..model import Record, JOURNAL, CONFERENCE, PREPRINT, BOOK, UNKNOWN
from . import json_get


def _record(item):
    issue = item.get('journal-issue') or {}
    date = issue.get('published-print') or item.get('published-print') or issue.get('issued') or item.get('issued') or {}
    year = date.get('date-parts', [[]])[0]
    kind = {'journal-article': JOURNAL, 'proceedings-article': CONFERENCE,
            'posted-content': PREPRINT, 'book': BOOK, 'book-chapter': BOOK}.get(item.get('type'), UNKNOWN)
    authors = [' '.join(filter(None, [a.get('given'), a.get('family')])) or a.get('name', '') for a in item.get('author', [])]
    return Record('crossref', item.get('URL') or ('https://doi.org/' + item.get('DOI', '')), kind,
                  title=(item.get('title') or [''])[0], authors=authors, author_count=len(authors),
                  venue=(item.get('container-title') or [''])[0], year=str(year[0]) if year and year[0] is not None else '',
                  volume=item.get('volume', ''), number=item.get('issue', ''), pages=item.get('page', ''), doi=item.get('DOI', ''))


def find(entry):
    """Return every exact normalized title match, querying DOI and title separately."""
    f = entry['fields']; title = squash(f.get('title', ''))
    if not title:
        return []
    items = []
    if f.get('doi'):
        doi = re.sub(r'(?i)^\s*(https?://(dx\.)?doi\.org/|doi:\s*)', '', f['doi']).strip().replace('\\_', '_')
        item = json_get('https://api.crossref.org/works/' + quote(doi, safe='')).get('message')
        if isinstance(item, dict):
            items.append(item)
    url = 'https://api.crossref.org/works?' + urlencode({'query.title': plain(f['title']), 'rows': 100})
    message = json_get(url).get('message')
    if isinstance(message, dict):
        items.extend(message.get('items') or [])
    records, seen = [], set()
    for item in items:
        if squash((item.get('title') or [''])[0]) != title:
            continue
        record = _record(item)
        identity = record.doi or (record.title, record.kind, record.venue, record.year)
        if identity not in seen:
            records.append(record); seen.add(identity)
    return records
