"""Shared data shapes for bibcheck. Every module exchanges these and nothing else.

Pipeline:  .bib text --bibparse.parse--> entries
           entry --sources.lookup--> [Record]        (network, cached)
           entry + [Record] --judge.judge--> Verdict  (pure, no network)
           [Verdict] --report--> markdown diff + patched .bib

Rule that drives everything: a field is changed only when every source that
speaks about it agrees. When sources disagree the entry's value is kept and the
disagreement is shown. The cited version (journal vs conference vs preprint)
is never swapped for another one without saying so.
"""
from dataclasses import dataclass, field

# Kinds of version a record describes.
JOURNAL, CONFERENCE, PREPRINT, BOOK, UNKNOWN = 'journal', 'conference', 'preprint', 'book', 'unknown'


@dataclass
class Record:
    """One source's description of one version of a paper."""
    source: str            # 'crossref' | 'dblp' | 'arxiv' | 'eprint' | 'openalex' | 'cvf' | 'edu'
    url: str               # page or API URL a human can open to check this record
    kind: str              # JOURNAL | CONFERENCE | PREPRINT | BOOK | UNKNOWN
    title: str = ''
    authors: list = field(default_factory=list)   # full names in order, 'Given Family'; [] when the source gives none
    author_count: int = 0  # set even when names are missing (DBLP count query)
    venue: str = ''        # container title as the source writes it
    year: str = ''         # year of the volume/proceedings, not online-first
    volume: str = ''
    number: str = ''
    pages: str = ''        # 'first--last' or article number as the source writes it
    doi: str = ''
    # For preprint records: what the preprint page itself says about publication.
    published_as: str = ''  # e.g. arXiv "Journal reference", ePrint "Publication info"; '' when it says nothing
    quote: str = ''         # exact text from the page backing published_as or an 'edu' record


@dataclass
class Finding:
    """One field of one entry, after comparing sources."""
    field: str             # 'year' | 'author' | 'pages' | 'volume' | 'number' | 'doi' | 'type' | 'venue' | 'version' | 'title'
    current: str           # value in the .bib ('' when absent)
    action: str            # 'fix' | 'add' | 'hold' | 'note'
    proposed: str = ''     # new value for 'fix'/'add'; '' for 'hold'/'note'
    reason: str = ''       # one line a person can read
    evidence: list = field(default_factory=list)  # [(source, value, url)] every source that spoke


@dataclass
class Verdict:
    key: str
    status: str            # 'ok' | 'changes' | 'held' | 'published' | 'unresolved' | 'skipped'
    findings: list = field(default_factory=list)
    records: list = field(default_factory=list)
    # 'published': entry cites a preprint and a published version is confirmed.
    # 'unresolved': no source matched, or a preprint with no publication info; candidates for the Edu search step.
    # 'skipped': @misc/@book/web pages etc. that are out of scope.
