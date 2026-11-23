"""DBLP through its public SPARQL service only; no website or search API."""
import json
import re
from urllib.parse import urlencode
from ..bibparse import plain, squash
from ..model import Record, JOURNAL, CONFERENCE, PREPRINT, BOOK, UNKNOWN
from . import json_get

ENDPOINT = 'https://sparql.dblp.org/sparql'


def find_many(entries):
    """Return {entry_key: records} from one batched title and ordered-author query."""
    entries = list(entries)
    output = {e['key']: [] for e in entries}
    titles = {re.sub(r'\s+', ' ', plain(e['fields'].get('title', ''))).lower().strip().rstrip('.') for e in entries}
    titles.discard('')
    if not titles:
        return output
    values = ' '.join(json.dumps(t + suffix) for t in sorted(titles) for suffix in ('', '.'))
    query = '''PREFIX dblp: <https://dblp.org/rdf/schema#>
SELECT ?p ?title ?venue ?year ?pages ?volume ?number ?doi ?type ?n ?name ?ordinal ?document WHERE {
 ?p dblp:title ?title . BIND(LCASE(STR(?title)) AS ?lt) VALUES ?lt { %s }
 OPTIONAL { ?p a ?type }
 OPTIONAL { ?p dblp:publishedIn ?venue }
 OPTIONAL { ?p dblp:yearOfPublication ?year }
 OPTIONAL { ?p dblp:pagination ?pages }
 OPTIONAL { ?p dblp:publishedInJournalVolume ?volume }
 OPTIONAL { ?p dblp:publishedInJournalVolumeIssue ?number }
 OPTIONAL { ?p dblp:doi ?doi }
 OPTIONAL { ?p dblp:primaryDocumentPage ?document }
 OPTIONAL { ?p dblp:numberOfCreators ?n }
 OPTIONAL { ?p dblp:hasSignature ?sig . ?sig a dblp:AuthorSignature ;
            dblp:signatureDblpName ?name ; dblp:signatureOrdinal ?ordinal }
}''' % values
    data = json_get(ENDPOINT, urlencode({'query': query}).encode())
    grouped = {}
    for binding in data.get('results', {}).get('bindings', []):
        row = {k: v['value'] for k, v in binding.items()}
        if not row.get('p') or not row.get('title'):
            continue
        group = grouped.setdefault(row['p'], {'row': row, 'authors': {}, 'types': set()})
        group['types'].add(row.get('type', '').rsplit('#', 1)[-1])
        if row.get('name') and row.get('ordinal'):
            group['authors'][int(row['ordinal'])] = re.sub(r' \d{4}$', '', row['name'])
    for url, group in grouped.items():
        row, types = group['row'], group['types']
        venue = row.get('venue', '')
        if venue == 'CoRR' or 'ePrint' in venue:
            kind = PREPRINT
        elif 'Inproceedings' in types or '/rec/conf/' in url:
            kind = CONFERENCE
        elif 'Article' in types or '/rec/journals/' in url:
            kind = JOURNAL
        elif 'Book' in types:
            kind = BOOK
        else:
            kind = UNKNOWN
        authors = [name for _, name in sorted(group['authors'].items())]
        record = Record('dblp', url, kind, title=row['title'], authors=authors,
                        author_count=int(row.get('n', len(authors))), venue=venue,
                        year=row.get('year', ''), volume=row.get('volume', ''), number=row.get('number', ''),
                        pages=row.get('pages', ''), doi=row.get('doi', '').removeprefix('https://doi.org/'))
        for entry in entries:
            if squash(entry['fields'].get('title', '')) == squash(record.title):
                output[entry['key']].append(record)
    return output


def find(entry):
    """Return all matching DBLP versions, including ordered full author names."""
    return find_many([entry]).get(entry['key'], [])
