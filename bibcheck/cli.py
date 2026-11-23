"""Command line: python3 -m bibcheck FILE.bib [--out DIR] [--offline] [--keys a,b] [--records R.json]."""
from bibcheck.model import Verdict, Finding
import argparse
import dataclasses
import json
import os
import re
import sys

from bibcheck import judge, report
from bibcheck.bibparse import parse
from bibcheck.model import Record

try:  # written by another module owner; may not exist yet
    from bibcheck.sources import lookup
    lookup = getattr(lookup, 'lookup', lookup)  # module sources/lookup.py or a function
except Exception:
    lookup = None


def bib_text_of(path):
    """The .bib text of a file; for a .tex file, the inside of its filecontents environment."""
    text = open(path, encoding='utf-8').read()
    if path.endswith('.tex'):
        m = re.search(r'\\begin\{filecontents\*?\}(?:\[[^\]]*\])?\{[^}]*\}\n?(.*?)\\end\{filecontents\*?\}', text, re.S)
        if not m:
            raise SystemExit('no filecontents environment in ' + path)
        text = m.group(1)
    return text


def load_records(path):
    """{key: [Record]} from a JSON file {key: [record dict]}; unknown fields are ignored."""
    names = {f.name for f in dataclasses.fields(Record)}
    data = json.load(open(path, encoding='utf-8'))
    return {k: [Record(**{n: v for n, v in d.items() if n in names}) for d in recs] for k, recs in data.items()}


def main(argv=None):
    """Run the check, write DIR/report.md and DIR/fixed.bib, print the status counts."""
    ap = argparse.ArgumentParser(prog='bibcheck', description='Check a .bib file against official records.')
    ap.add_argument('file', help='.bib file, or .tex with the bib inside filecontents')
    ap.add_argument('--out', default='bibcheck-out', help='output directory (default: bibcheck-out)')
    ap.add_argument('--offline', action='store_true', help='no network; use --records only')
    ap.add_argument('--keys', default='', help='comma-separated keys to check (default: all)')
    ap.add_argument('--records', help='JSON file {key: [record]} used instead of looking up those keys')
    ap.add_argument('--edu', action='store_true', help='for entries no database settled, ask ChatGPT (Codex CLI) to search; every answer is checked against the page it cites and only shown, never applied')
    ap.add_argument('--as-of', default='', help="date the citing paper was submitted (YYYY or YYYY-MM-DD); a version published in a later year is reported as 'published_later', not as something missed")
    ap.add_argument('--cache', default='.bibcheck-cache', help='cache directory for source responses')
    a = ap.parse_args(argv)
    text = bib_text_of(a.file)
    entries = parse(text)
    keys = {k.strip() for k in a.keys.split(',') if k.strip()}
    if keys:
        entries = [e for e in entries if e['key'] in keys]
    given = load_records(a.records) if a.records else {}
    if not a.offline and lookup is None and any(e['key'] not in given for e in entries):
        print('bibcheck.sources.lookup is not available; use --offline or --records', file=sys.stderr)
        return 2
    found = {}
    if not a.offline:
        from bibcheck.sources import lookup_all
        found = lookup_all([e for e in entries if e['key'] not in given], a.cache,
                           progress=lambda line: print(line, file=sys.stderr, flush=True))
    verdicts = [judge.judge(e, given.get(e['key'], found.get(e['key'], [])), a.as_of or None) for e in entries]
    failed = {} if a.offline else getattr(lookup_all, 'failed', {})
    for i, v in enumerate(verdicts):
        # A source that did not answer is not a source that found nothing: propose nothing for this entry.
        if v.key in failed and v.status != 'skipped':
            verdicts[i] = Verdict(v.key, 'unchecked', findings=[Finding('lookup', '', 'note', reason='no answer from ' + ', '.join(failed[v.key]) + '; run again')], records=v.records)
    if a.edu and not a.offline:
        from concurrent.futures import ThreadPoolExecutor
        from bibcheck import edu
        by_key = {e['key']: e for e in entries}
        # Papers only: a web page or code repository cited as @misc has no published version to look for.
        paper = lambda e: e['type'] in ('article', 'inproceedings', 'conference') or judge.entry_kind(e) == 'preprint'
        todo = [v for v in verdicts if v.status == 'unresolved' and paper(by_key[v.key])]
        print('search step: %d unresolved entries' % len(todo), file=sys.stderr, flush=True)
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda v: edu.search(by_key[v.key], cache_dir=a.cache), todo))
        for v, res in zip(todo, results):
            if not len(res):
                continue
            new = judge.judge(by_key[v.key], list(v.records) + list(res), a.as_of or None)
            for f in new.findings:
                # One search hit is a lead, not agreement between sources: show it, change nothing.
                if f.action in ('fix', 'add') and {s for s, _, _ in f.evidence} <= {'edu'}:
                    f.action, f.reason = 'note', 'found by search, not in the databases; open the link and confirm: ' + f.proposed
            databases = [r for r in new.records if getattr(r, 'source', '') != 'edu']
            only_search = not any(f.action in ('fix', 'add', 'hold') and {s for s, _, _ in f.evidence} - {'edu'} for f in new.findings)
            version = [f for f in new.findings if f.field == 'version']
            if new.status == 'ok':
                new.findings.append(Finding('record', '', 'note', reason='the entry agrees with the page found by search; open the link and confirm',
                                            evidence=[('edu', ' '.join(x for x in (r.venue, r.year) if x), r.url) for r in res]))
            if new.status == 'ok' or (new.status == 'changes' and only_search) or \
                    (new.status == 'published' and all({s for s, _, _ in f.evidence} <= {'edu'} for f in version)):
                # Whatever rests on a search hit alone gets its own label, apart from what the databases settled.
                new.status = 'search'
            verdicts[verdicts.index(v)] = new
    records_out = {v.key: [vars(r) if not isinstance(r, dict) else r for r in v.records] for v in verdicts}
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, 'report.md'), 'w', encoding='utf-8') as f:
        f.write(report.to_markdown(verdicts, judge.venue_report(entries)))
    with open(os.path.join(a.out, 'report.html'), 'w', encoding='utf-8') as f:
        f.write(report.to_html(verdicts))
    with open(os.path.join(a.out, 'fixed.bib'), 'w', encoding='utf-8') as f:
        f.write(report.apply(text, verdicts))
    with open(os.path.join(a.out, 'records.json'), 'w', encoding='utf-8') as f:
        json.dump(records_out, f, ensure_ascii=False, indent=1)
    c = report.counts(verdicts)
    print(' '.join('%s=%d' % kv for kv in c.items()) + ' total=%d' % len(verdicts))
    applied = sum(f.action in report.APPLIED for v in verdicts for f in v.findings)
    left = sum(v.status in ('held', 'published', 'published_later', 'accepted', 'search') for v in verdicts)
    print('fixed.bib: %d field(s) changed where every source agreed; %d entr%s left for you to decide' % (applied, left, 'y' if left == 1 else 'ies'))
    print('wrote', os.path.join(a.out, 'report.html'), '(open in a browser),', os.path.join(a.out, 'report.md'), 'and', os.path.join(a.out, 'fixed.bib'))
    return 0
