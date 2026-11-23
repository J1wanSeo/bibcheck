"""IACR ePrint abstracts and explicit Publication info."""
import re
from urllib.parse import urlencode
from .. import cache
from ..bibparse import plain, squash
from ..model import Record, PREPRINT
from . import Metadata, full_name, text


def _record(html, url):
    meta = Metadata(html)
    title = meta.first('citation_title')
    if not title:
        return []
    note = ''
    match = re.search(r'<(?:dt|h[1-6])\b[^>]*>\s*Publication info\s*:?.*?</(?:dt|h[1-6])>\s*<(?:dd|p)\b[^>]*>(.*?)</(?:dd|p)>', html, re.I | re.S)
    if match:
        note = text(match.group(1))
    authors = [full_name(a) for a in meta.meta.get('citation_author', [])]
    return [Record('eprint', url, PREPRINT, title=title, authors=authors, author_count=len(authors),
                   venue='Cryptology ePrint Archive', year=meta.first('citation_publication_date')[:4] or meta.first('citation_date')[:4],
                   doi=meta.first('citation_doi'), published_as=note, quote=note)]


def find(entry):
    """Read ePrint by id, or search its official title index when id is absent."""
    f = entry['fields']; hint = ' '.join(v for k, v in f.items() if k != 'author')
    if not re.search(r'eprint|iacr', hint, re.I):
        return []
    match = re.search(r'(?:eprint.iacr.org/|\b)(\d{4}/\d{1,6})\b', hint)
    if match:
        urls = ['https://eprint.iacr.org/' + match.group(1)]
    else:
        search = cache.get('https://eprint.iacr.org/search?' + urlencode({'q': plain(f.get('title', ''))})) or ''
        urls = list(dict.fromkeys('https://eprint.iacr.org/' + m for m in re.findall(r'href=["\'](?:https://eprint.iacr.org)?/(\d{4}/\d+)["\']', search)))[:5]
    records = []
    for url in urls:
        records.extend(r for r in _record(cache.get(url) or '', url) if squash(r.title) == squash(f.get('title', '')))
    return records
