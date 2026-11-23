"""Official CVF paper-page BibTeX for CVPR, ICCV and WACV."""
import re
from html import unescape
from urllib.parse import urljoin
from .. import cache
from ..bibparse import parse, plain, squash
from ..model import Record, CONFERENCE
from . import full_name, text


def _record(html, url, title):
    records = []
    # BibTeX is plain text inside a div; preserve braces for the shared parser.
    for match in re.finditer(r'@(?:InProceedings|article)\s*\{.*?(?=</div>|</pre>|</textarea>)', html, re.I | re.S):
        for entry in parse(unescape(re.sub(r'<[^>]*>', '', match.group()))):
            f = entry['fields']
            if squash(f.get('title', '')) != squash(title):
                continue
            authors = [full_name(plain(a).strip()) for a in re.split(r'\s+and\s+', f.get('author', '')) if a.strip()]
            records.append(Record('cvf', url, CONFERENCE, title=plain(f.get('title', '')), authors=authors,
                           author_count=len(authors), venue=plain(f.get('booktitle', '')), year=f.get('year', ''),
                           pages=f.get('pages', ''), doi=f.get('doi', ''), volume=f.get('volume', ''), number=f.get('number', '')))
    return records


def find(entry):
    """Locate an official CVF paper link in its proceedings index and parse BibTeX."""
    f = entry['fields']; venue = (f.get('booktitle', '') + ' ' + f.get('journal', '')).lower()
    conference = next((short for short, long in [('CVPR', 'computer vision and pattern recognition'), ('ICCV', 'international conference on computer vision'), ('WACV', 'winter conference on applications of computer vision')] if short.lower() in venue or long in venue), '')
    if not conference or not re.fullmatch(r'\d{4}', f.get('year', '')):
        return []
    index = 'https://openaccess.thecvf.com/' + conference + f['year'] + '?day=all'
    html = cache.get(index) or ''
    title = f.get('title', '')
    for href, label in re.findall(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.S | re.I):
        if squash(text(label)) == squash(title):
            url = urljoin(index, unescape(href))
            if url.startswith('https://openaccess.thecvf.com/'):
                return _record(cache.get(url) or '', url, title)
    return []
