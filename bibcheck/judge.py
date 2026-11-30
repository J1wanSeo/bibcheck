"""Compare one .bib entry with source records and decide, field by field, what to change.

Pure: no network, no file access. A field changes only when every same-version
source that speaks about it agrees; otherwise it is held and every value shown.
"""
import difflib
import re
import unicodedata

from bibcheck.bibparse import plain, squash
from bibcheck.model import (BOOK, CONFERENCE, JOURNAL, PREPRINT, UNKNOWN,
                            Finding, Verdict)

STOP = set('proceedings proc of the on in and for annual international conference conf symposium '
           'acm ieee journal transactions trans advances'.split())
NUMBER_WORDS = set('first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth '
                   'thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth '
                   'twenty thirty forty fifty sixty seventy eighty ninety'.split())
FUNCTION_WORDS = set('of the on in and for at to'.split())
PREPRINT_RE = re.compile(r'arxiv|eprint|preprint|\bcorr\b', re.I)
TYPE_OF_KIND = {JOURNAL: 'article', CONFERENCE: 'inproceedings'}
KIND_OF_TYPE = {'article': JOURNAL, 'inproceedings': CONFERENCE, 'conference': CONFERENCE,
                'book': BOOK}


def ascii_fold(s):
    """Text with accents folded to ASCII, after LaTeX markup is removed."""
    # Letters that have no accent to strip: without this 'Arık' and 'Arik', 'Møller' and 'Moller' would differ.
    s = plain(s).translate(str.maketrans({'ı': 'i', 'ȷ': 'j', 'ø': 'o', 'Ø': 'O', 'ł': 'l', 'Ł': 'L', 'ß': 'ss', 'æ': 'ae', 'Æ': 'AE', 'œ': 'oe', 'Œ': 'OE', 'đ': 'd', 'Đ': 'D'}))
    return unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode()


def venue_words(v):
    """Content words of a venue string: lower case, no stop words, years, ordinals or parentheses."""
    v = re.sub(r'\([^)]*\)', ' ', ascii_fold(v).lower())
    return {w for w in re.findall(r'[a-z]{3,}', v) if w not in STOP and w not in NUMBER_WORDS}


def venue_similarity(a, b):
    """0..1 overlap of two venue strings; abbreviations match by prefix, acronyms by initials."""
    wa, wb = venue_words(a), venue_words(b)
    if not wa or not wb:
        return 0.0
    def frac(x, y):
        return sum(any(p.startswith(q) or q.startswith(p) for q in y) for p in x) / len(x)
    best = max(frac(wa, wb), frac(wb, wa))
    for x, y in ((a, b), (b, a)):
        initials = ''.join(w[0] for w in re.findall(r'[a-z]+', ascii_fold(x).lower())
                           if w not in FUNCTION_WORDS and w not in NUMBER_WORDS)
        acronyms = {w.lower() for w in re.findall(r'\b[A-Z]{3,}\b', ascii_fold(y))} - STOP
        if any(acr in initials for acr in acronyms):
            best = 1.0
    return best


# One venue, several official spellings: databases write the short name, .bib files the long one.
ALIASES = [(name, re.compile(rx, re.I)) for name, rx in (
    ('neurips', r'neural information processing systems|\bneurips\b|\bnips\b'),
    ('icml', r'international conference on machine learning|\bicml\b'),
    ('iclr', r'conference on learning representations|\biclr\b'),
    ('cvpr', r'computer vision and pattern recognition|\bcvpr\b'),
    ('iccv', r'international conference on computer vision|\biccv\b'),
    ('eccv', r'european conference on computer vision|\beccv\b'),
    ('asiacrypt', r'theory and applications? of cryptology and information security|asiacrypt'),
    ('eurocrypt', r'theory and applications? of cryptographic techniques|eurocrypt'),
    ('crypto', r'international cryptology conference|\bcrypto\b'),
    ('ccs', r'computer and communications security|\bccs\b'),
    ('usenixsec', r'usenix security'),
    ('sp', r'symposium on security and privacy'),
    ('ndss', r'network and distributed systems? security|\bndss\b'),
    ('vldb', r'very large data ?bases|\bp?vldb\b'),
    ('sigmod', r'management of data|\bsigmod\b'),
    ('emnlp', r'empirical methods in natural language processing|\bemnlp\b'),
    ('acl', r'annual meeting of the association for computational linguistics|\bacl\b'),
    ('aaai', r'aaai conference on artificial intelligence|\baaai\b'),
    ('kdd', r'knowledge discovery (and|&) data mining|\bkdd\b'),
    ('osdi', r'operating systems design and implementation|\bosdi\b'),
    ('sosp', r'symposium on operating systems principles|\bsosp\b'),
    ('asplos', r'architectural support for programming languages|\basplos\b'),
    ('isca', r'symposium on computer architecture|\bisca\b'),
    ('stoc', r'symposium on theory of computing|\bstoc\b'),
    ('focs', r'foundations of computer science|\bfocs\b'),
    ('soda', r'symposium on discrete algorithms|\bsoda\b'),
    ('pkc', r'public[- ]key cryptography|\bpkc\b'),
    ('tcc', r'theory of cryptography conference|\btcc\b'),
)]
SERIES_RE = re.compile(r'lecture notes in|\blncs\b', re.I)   # a book series, not the name of the conference
PUBLISHED_RE = re.compile(r'proceedings|conference|symposium|workshop|journal|transactions|accepted|to appear|'
                          r'published (in|at|elsewhere)|usenix|\b10\.(?!48550)\d{4,9}/', re.I)
# "Accepted at X" promises a publication; it does not show that one has appeared.
ACCEPTED_ONLY_RE = re.compile(r'accepted|to appear|camera[- ]ready|forthcoming', re.I)
APPEARED_RE = re.compile(r'published (in|at|as)|appeared (in|at)|\b10\.(?!48550)\d{4,9}/|journal reference', re.I)


def only_accepted(lines):
    """True when every line that names a publication only says accepted / to appear."""
    return bool(lines) and all(ACCEPTED_ONLY_RE.search(l) and not APPEARED_RE.search(l) for l in lines)


def alias(venue):
    """Short canonical name of a well-known venue, or ''."""
    v = ascii_fold(venue)
    return next((name for name, rx in ALIASES if rx.search(v)), '')


def publication_lines(text):
    """Lines of a preprint page's note that name a publication. 'Preprint.' and '17 pages' say nothing."""
    return [l.strip() for l in (text or '').splitlines()
            if PUBLISHED_RE.search(l) and not re.match(r'\s*preprint\b', l, re.I)]


def entry_venue(entry):
    """The venue string an entry cites (journal, booktitle or howpublished)."""
    f = entry['fields']
    return f.get('journal') or f.get('booktitle') or f.get('howpublished') or ''


def entry_kind(entry):
    """Kind of version an entry cites: JOURNAL, CONFERENCE, PREPRINT, BOOK or UNKNOWN."""
    f = entry['fields']
    said = ' '.join(f.get(k, '') for k in ('journal', 'booktitle', 'howpublished', 'archiveprefix', 'eprint'))
    if entry['type'] not in ('inproceedings', 'conference', 'book') and PREPRINT_RE.search(said):
        return PREPRINT
    if entry['type'] in ('misc', 'unpublished', 'techreport') and re.search(r'arxiv\.org|eprint\.iacr\.org', f.get('url', '')):
        return PREPRINT
    return KIND_OF_TYPE.get(entry['type'], UNKNOWN)


def year_of(s):
    """First four-digit year in s, or ''."""
    m = re.search(r'(?:1[89]|2\d)\d\d', s or '')
    return m.group(0) if m else ''


def same_title(entry, rec):
    """True unless both titles are known and clearly different."""
    a, b = squash(entry['fields'].get('title', '')), squash(rec.title)
    return not a or not b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.9


def same_version(entry, rec):
    """True when rec describes the version the entry cites (judged by kind, venue words and year)."""
    ek = entry_kind(entry)
    if (ek == PREPRINT) != (rec.kind == PREPRINT):
        return False
    if ek == PREPRINT:
        return True
    ey, ry = year_of(entry['fields'].get('year')), year_of(rec.year)
    if ey and ry and abs(int(ey) - int(ry)) > 2:
        return False
    kinds_ok = ek == rec.kind or UNKNOWN in (ek, rec.kind)
    ev = entry_venue(entry)
    if ev and alias(ev) and alias(ev) == alias(rec.venue):
        return True
    if SERIES_RE.search(rec.venue or ''):
        # Proceedings printed in a book series: the record names the series, so the venue cannot be compared.
        return ek == CONFERENCE or bool(SERIES_RE.search(ev))
    if ev and rec.venue:
        sim = venue_similarity(ev, rec.venue)
        return sim >= 0.8 or (sim >= 0.5 and kinds_ok)
    return kinds_ok


def family_names(authors):
    """Squashed family names of a BibTeX 'and' list or a 'Given Family' list, without 'others'."""
    names = authors if isinstance(authors, list) else re.split(r'\s+and\s+', authors or '')
    out = []
    for n in names:
        n = ascii_fold(n).strip()
        if not n or n.lower() == 'others':
            continue
        fam = n.split(',')[0] if ',' in n else n
        words = [w for w in fam.split() if squash(w) not in ('jr', 'sr', 'ii', 'iii')] or fam.split()
        out.append(squash(words[-1]) if words else '')
    return tuple(out)


def ends_with_others(authors):
    """True when a BibTeX author list ends in 'and others'."""
    return bool(re.search(r'\band\s+others\s*$', authors or '', re.I))


def page_key(s):
    """Pages compared by digits only: '1728--1738' and '1728-1738' match."""
    return '-'.join(re.findall(r'\d+', s or ''))


def bib_pages(s):
    """Source page range written the BibTeX way ('a--b')."""
    return re.sub(r'(\d)\s*[-–—]+\s*(\w)', r'\1--\2', s.strip())


def bare_doi(s):
    """DOI without resolver prefix, case kept."""
    # A LaTeX-escaped underscore (\_) in a .bib is the same DOI: compare and look it up without the backslash.
    return re.sub(r'^(https?://(dx\.)?doi\.org/|doi:\s*)', '', (s or '').strip(), flags=re.I).replace('\\_', '_')


def doi_key(s):
    """Lower-case DOI without resolver prefix."""
    return bare_doi(s).lower()


def _compare(name, current, said, key, to_bib=lambda v: v):
    """Finding for one field from [(source, value, url)], or None when nothing to say."""
    said = [x for x in said if key(x[1])]
    if not said:
        return None
    if len({key(v) for _, v, _ in said}) > 1:
        return Finding(name, current, 'hold', reason='sources disagree; entry kept', evidence=said)
    if not key(current):
        return Finding(name, current, 'add', to_bib(said[0][1]), 'missing; all sources agree', said)
    if key(current) != key(said[0][1]):
        return Finding(name, current, 'fix', to_bib(said[0][1]), 'differs; all sources agree', said)
    return None


def _authors(current, recs):
    """Author finding: names compared by count and family names in order."""
    named = [(r.source, ' and '.join(r.authors), r.url) for r in recs if r.authors]
    counts = [(r.source, '%d authors' % r.author_count, r.url) for r in recs if not r.authors and r.author_count]
    keys = {family_names(v) for _, v, _ in named}
    nums = {int(v.split()[0]) for _, v, _ in counts} | {len(k) for k in keys}
    if len(keys) > 1 or len(nums) > 1:
        return Finding('author', current, 'hold', reason='sources disagree on authors; entry kept',
                       evidence=named + counts)
    if not named:
        n = nums.pop() if nums else 0
        if n and current and not ends_with_others(current) and n != len(family_names(current)):
            return Finding('author', current, 'note', reason='entry has %d authors, sources count %d; no names to propose'
                           % (len(family_names(current)), n), evidence=counts)
        return None
    full = keys.pop()
    cur = family_names(current)
    if not current:
        return Finding('author', current, 'add', named[0][1], 'missing; all sources agree', named + counts)
    if ends_with_others(current) and full[:len(cur)] == cur and len(full) > len(cur):
        return Finding('author', current, 'fix', named[0][1], "'and others' expanded; all sources give the full list",
                       named + counts)
    if cur != full or ends_with_others(current):
        return Finding('author', current, 'fix', named[0][1], 'author list differs; all sources agree', named + counts)
    return None


def _fields(entry, recs, preprint):
    """Per-field findings of an entry against same-version records."""
    f = entry['fields']
    def said(attr):
        return [(r.source, getattr(r, attr), r.url) for r in recs if getattr(r, attr)]
    out = [_compare('year', f.get('year', ''), said('year'), year_of, year_of),
           _authors(f.get('author', ''), recs),
           _compare('doi', f.get('doi', ''), said('doi'), doi_key, bare_doi)]
    if not preprint:
        pages = said('pages')
        # A source that stores only the first page does not contradict a range that starts on that page.
        first = lambda v: (re.findall(r'\d+', v) or [''])[0]
        ranges = [v for _, v, _ in pages if len(re.findall(r'\d+', v)) > 1] + ([f['pages']] if len(re.findall(r'\d+', f.get('pages', ''))) > 1 else [])
        pages = [p for p in pages if len(re.findall(r'\d+', p[1])) > 1 or first(p[1]) not in {first(r) for r in ranges}]
        out += [_compare('pages', f.get('pages', ''), pages, page_key, bib_pages),
                _compare('volume', f.get('volume', ''), said('volume'), squash),
                _compare('number', f.get('number', ''), said('number'), squash)]
        if entry['type'] in ('article', 'inproceedings', 'conference'):
            kinds = [(r.source, TYPE_OF_KIND[r.kind], r.url) for r in recs if r.kind in TYPE_OF_KIND]
            norm = lambda t: 'inproceedings' if t == 'conference' else t
            out.append(_compare('type', entry['type'], kinds, norm))
        if not entry_venue(entry):
            out.append(_compare('venue', '', said('venue'), lambda v: ' '.join(sorted(venue_words(v)))))
    return [x for x in out if x]


def _status(findings):
    acts = {x.action for x in findings}
    return 'changes' if acts & {'fix', 'add'} else 'held' if 'hold' in acts else 'ok'


def judge(entry, records, as_of=None):
    """Verdict for one parsed entry given the records the sources returned for it.

    as_of: 'YYYY' or 'YYYY-MM-DD', the day the citing paper was submitted. A published version that
    appeared in a later year was not there to cite, so it is reported as 'published_later'."""
    key, typ, f = entry['key'], entry['type'], entry['fields']
    kind = entry_kind(entry)
    if typ == 'book' or (typ == 'misc' and f.get('url') and kind != PREPRINT):
        return Verdict(key, 'skipped', records=list(records))
    # A preprint page reached by its own id is the same paper even when the authors renamed it later.
    by_id = lambda r: kind == PREPRINT and r.source in ('arxiv', 'eprint')
    recs = [r for r in records if same_title(entry, r) or by_id(r)]
    if not recs:
        return Verdict(key, 'unresolved', records=list(records))
    same = [r for r in recs if same_version(entry, r)]
    if kind == PREPRINT:
        findings = _fields(entry, same, True)
        for r in recs:
            if by_id(r) and not same_title(entry, r):
                findings.append(Finding('title', f.get('title', ''), 'note', reason='the preprint page now carries another title: ' + r.title,
                                        evidence=[(r.source, r.title, r.url)]))
        said = {id(r): ' / '.join(publication_lines(r.published_as)) for r in recs if r.kind == PREPRINT}
        pub = [r for r in recs if said.get(id(r))] + [r for r in recs if r.kind in (JOURNAL, CONFERENCE)]
        if not pub:
            return Verdict(key, 'unresolved', findings, list(records))
        ev = [(r.source, said.get(id(r)) or ' '.join(x for x in (r.venue, r.year) if x), r.url) for r in pub]
        quotes = ['%s: "%s"' % (r.source, said[id(r)]) for r in pub if said.get(id(r))]
        where = next((r.venue for r in pub if r.venue and r.kind != PREPRINT), '') or said[id(pub[0])]
        reason = 'published as %s; consider citing that version' % where
        if quotes:
            reason += ' (' + '; '.join(quotes) + ')'
        status = 'published'
        appeared = [r for r in pub if r.kind in (JOURNAL, CONFERENCE)]
        if not appeared and only_accepted([l for r in pub for l in publication_lines(r.published_as)]):
            status = 'accepted'
            reason = 'the preprint page says accepted (%s); no record of a published version yet' % where
        elif as_of and appeared:
            years = sorted({year_of(r.year) for r in appeared if year_of(r.year)})
            if years and min(years) > as_of[:4]:
                status = 'published_later'
                reason += '; it appeared in %s, after the submission date %s, so citing the preprint was right then' % (min(years), as_of)
            elif years and min(years) == as_of[:4]:
                reason += '; it appeared in the submission year %s, check the month against %s' % (min(years), as_of)
        findings.insert(0, Finding('version', entry_venue(entry), 'note', reason=reason, evidence=ev))
        return Verdict(key, status, findings, list(records))
    if not same:
        others = [(r.source, ' '.join(x for x in (r.kind, r.venue, r.year) if x), r.url) for r in recs]
        note = Finding('version', entry_venue(entry), 'note',
                       reason='only other versions found; none used to change fields', evidence=others)
        return Verdict(key, 'unresolved', [note], list(records))
    findings = _fields(entry, same, False)
    return Verdict(key, _status(findings), findings, list(records))


def venue_report(entries):
    """{'venues': [{spelling: [keys]}] for venues written several ways, 'duplicates': [[keys]] for one paper under two keys}."""
    groups = []  # [(representative, {spelling: [keys]})]
    for e in entries:
        v = re.sub(r'\s+', ' ', entry_venue(e)).strip()
        if not v or not venue_words(v) or entry_kind(e) == PREPRINT:
            continue
        for rep, sp in groups:
            if v in sp or _same_venue(v, rep):
                sp.setdefault(v, []).append(e['key'])
                break
        else:
            groups.append((v, {v: [e['key']]}))
    venues = [sp for _, sp in groups if len({_spelling(v) for v in sp}) > 1]
    by_title = {}
    for e in entries:
        t = squash(e['fields'].get('title', ''))
        if t:
            by_title.setdefault(t, [])
            if e['key'] not in by_title[t]:
                by_title[t].append(e['key'])
    return {'venues': venues, 'duplicates': [k for k in by_title.values() if len(k) > 1]}


def _spelling(v):
    """A venue string without years, edition numbers and spacing, case kept."""
    v = re.sub(r'\b\d+(st|nd|rd|th)?\b', ' ', ascii_fold(v))
    v = ' '.join(w for w in re.findall(r'[A-Za-z]+', v) if w.lower() not in NUMBER_WORDS)
    return v


def _same_venue(a, b):
    """Two spellings of one venue: every content word of each matches a word of the other."""
    wa, wb = venue_words(a), venue_words(b)
    def cover(x, y):
        return all(any(p.startswith(q) or q.startswith(p) for q in y) for p in x)
    journal = re.compile(r'journal|transactions|\btrans\b', re.I)
    return (bool(wa and wb) and cover(wa, wb) and cover(wb, wa)
            and bool(journal.search(a)) == bool(journal.search(b)))
