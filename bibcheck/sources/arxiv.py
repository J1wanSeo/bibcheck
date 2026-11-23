"""arXiv abstract HTML, including verbatim publication notes."""
import re
from urllib.parse import urlencode
from .. import cache
from ..bibparse import plain, squash
from ..model import Record, PREPRINT
from . import Metadata, full_name, text

ID = r'(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?'


def _record(html, url):
    meta = Metadata(html)
    title = meta.first('citation_title')
    if not title:
        return []
    notes = []
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>', html, re.S | re.I):
        cells = re.findall(r'<td\b[^>]*>(.*?)</td>', row, re.S | re.I)
        if len(cells) >= 2 and text(cells[0]).rstrip(':').strip().lower() in ('journal reference', 'doi', 'related doi', 'comments'):
            value = text(re.split(r'<div\b', cells[1], maxsplit=1)[0])
            if value:
                notes.append(value)
    authors = [full_name(a) for a in meta.meta.get('citation_author', [])]
    return [Record('arxiv', url, PREPRINT, title=title, authors=authors, author_count=len(authors),
                   venue='arXiv', year=meta.first('citation_date')[:4], doi=meta.first('citation_doi'),
                   published_as='\n'.join(notes), quote='\n'.join(notes))]


def find(entry):
    """Read an arXiv abs page, discovering its id by title when only venue is given."""
    fields = entry['fields']; hint = ' '.join(str(v) for k, v in fields.items() if k != 'author')
    match = re.search(r'(?:arxiv(?:\s*:\s*|\.org/(?:abs|pdf)/))(' + ID + ')', hint, re.I)
    if not match and fields.get('eprint') and re.search('arxiv', hint, re.I):
        match = re.search('(' + ID + ')', fields['eprint'], re.I)
    explicit_id = bool(match)
    if not match:
        if not re.search('arxiv', hint, re.I):
            return []
        search = cache.get('https://arxiv.org/search/?' + urlencode({'query': plain(fields.get('title', '')), 'searchtype': 'title', 'abstracts': 'show', 'order': '-announced_date_first', 'size': 50})) or ''
        match = re.search(r'arxiv.org/abs/(' + ID + ')', search, re.I)
    if not match:
        return []
    url = 'https://arxiv.org/abs/' + match.group(1)
    records = _record(cache.get(url) or '', url)
    return records if explicit_id else [r for r in records if squash(r.title) == squash(fields.get('title', ''))]
