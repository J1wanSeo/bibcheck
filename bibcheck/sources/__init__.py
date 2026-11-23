"""Official source adapters and small shared parsing helpers."""
import json
import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlsplit
from .. import cache
from ..bibparse import plain, squash


def json_get(url, data=None):
    """Read JSON, treating unavailable or malformed responses as empty objects."""
    try:
        value = json.loads(cache.get(url, data=data) or '{}')
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}


def text(html):
    """Extract visible HTML text with normalized layout whitespace."""
    return re.sub(r'\s+', ' ', unescape(re.sub('<[^>]+>', ' ', html))).strip()


class Metadata(HTMLParser):
    """Collect repeated citation metadata and hyperlinks from HTML."""
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.meta, self.links = {}, []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        """Collect meta values and link targets."""
        attrs = dict(attrs)
        if tag == 'meta':
            self.meta.setdefault(attrs.get('name', '').lower(), []).append(attrs.get('content', ''))
        if tag == 'a' and attrs.get('href'):
            self.links.append(attrs['href'])

    def first(self, name):
        """Return the first value of one metadata name, or empty text."""
        return (self.meta.get(name) or [''])[0]


def full_name(name):
    """Convert citation metadata's Family, Given into Given Family."""
    bits = name.split(',', 1)
    return (bits[1].strip() + ' ' + bits[0].strip()) if len(bits) == 2 else name


def lookup(entry, cache_dir=None):
    """Gather applicable sources, retaining independent versions and evidence."""
    from . import crossref, dblp, arxiv, eprint, openalex, cvf
    token = cache.DIRECTORY.set(cache_dir or cache.DIRECTORY.get())
    records = []
    try:
        for source in (crossref, dblp, arxiv, eprint, openalex, cvf):
            try:
                records.extend(source.find(entry))
            except (ValueError, TypeError, KeyError, AttributeError, OSError):
                continue
        return records
    finally:
        cache.DIRECTORY.reset(token)


def in_scope(entry):
    """False for books and for @misc web pages (software, blog posts): no official record to compare."""
    fields = entry['fields']
    if entry['type'] == 'book':
        return False
    return entry['type'] != 'misc' or bool(re.search(r'arxiv|eprint', ' '.join(fields.values()), re.I))


def lookup_all(entries, cache_dir=None, progress=None):
    """Records for many entries: {key: [Record]}. DBLP is asked once per 40 titles, not once per entry.

    lookup_all.failed is then {key: [hosts that did not answer]}; such entries are not judged."""
    from . import crossref, dblp, arxiv, eprint, openalex, cvf
    token = cache.DIRECTORY.set(cache_dir or cache.DIRECTORY.get())
    todo = [e for e in entries if in_scope(e)]
    out = {e['key']: [] for e in entries}
    failed = {}   # key -> hosts that did not answer
    def note(keys, before):
        hosts = sorted({urlsplit(u).hostname or u for u in cache.FAILED[before:]})
        for key in keys if hosts else ():
            failed.setdefault(key, []).extend(h for h in hosts if h not in failed.get(key, []))
    try:
        for i in range(0, len(todo), 40):
            chunk = todo[i:i + 40]; before = len(cache.FAILED)
            if progress:
                progress('dblp %d-%d of %d' % (i + 1, i + len(chunk), len(todo)))
            for key, records in dblp.find_many(chunk).items():
                out[key].extend(records)
            note([e['key'] for e in chunk], before)
        for n, entry in enumerate(todo, 1):
            if progress:
                progress('%d/%d %s' % (n, len(todo), entry['key']))
            before = len(cache.FAILED)
            for source in (crossref, arxiv, eprint, openalex, cvf):
                try:
                    out[entry['key']].extend(source.find(entry))
                except (ValueError, TypeError, KeyError, AttributeError, OSError):
                    continue
            note([entry['key']], before)
        lookup_all.failed = failed
        return out
    finally:
        cache.DIRECTORY.reset(token)
