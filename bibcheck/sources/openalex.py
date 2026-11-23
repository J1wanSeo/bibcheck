"""OpenAlex title search for published versions of preprints."""
import re
from urllib.parse import urlencode
from ..bibparse import plain, squash
from ..model import Record, JOURNAL, CONFERENCE, PREPRINT, BOOK, UNKNOWN
from . import json_get


def find(entry):
    """Return matching works with their independently reported publication venue."""
    fields = entry['fields']
    if not re.search(r'arxiv|eprint|preprint', ' '.join(fields.values()), re.I):
        return []
    title = fields.get('title', '')
    if not squash(title):
        return []
    url = 'https://api.openalex.org/works?' + urlencode({'search': plain(title), 'per-page': 50})
    records = []
    for work in json_get(url).get('results', []):
        if squash(work.get('title', '')) != squash(title):
            continue
        authors = [a.get('author', {}).get('display_name', '') for a in work.get('authorships', [])]
        # Repository locations of a journal work are not distinct published versions.
        primary = work.get('primary_location') or {}
        locations = [loc for loc in work.get('locations', []) if (loc.get('source') or {}).get('type') in ('journal', 'conference')]
        if not locations:
            locations = [primary]
        seen = set()
        for loc in locations:
            source = loc.get('source') or {}; venue = source.get('display_name', '')
            if venue in seen:
                continue
            seen.add(venue)
            typ = source.get('type')
            kind = {'journal': JOURNAL, 'conference': CONFERENCE, 'repository': PREPRINT}.get(typ,
                    {'article': JOURNAL, 'preprint': PREPRINT, 'book': BOOK}.get(work.get('type'), UNKNOWN))
            bib = work.get('biblio') or {}
            pages = bib.get('first_page') or ''
            if bib.get('last_page') and bib['last_page'] != pages:
                pages += '--' + bib['last_page']
            records.append(Record('openalex', work.get('id') or url, kind, title=work.get('title', ''),
                           authors=authors, author_count=len(authors), venue=venue,
                           year=str(work.get('publication_year') or ''), volume=bib.get('volume') or '',
                           number=bib.get('issue') or '', pages=pages, doi=(work.get('doi') or '').removeprefix('https://doi.org/')))
    return records
