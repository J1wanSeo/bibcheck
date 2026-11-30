"""Command line: python3 -m bibcheck FILE.bib [--out DIR] [--offline] [--keys a,b] [--records R.json]."""
from bibcheck.model import Verdict, Finding
import argparse
import dataclasses
import json
import os
import re
import sys

from bibcheck import judge, report
from bibcheck.bibparse import parse, plain as bibparse_plain
from bibcheck.model import Record

try:  # written by another module owner; may not exist yet
    from bibcheck.sources import lookup
    lookup = getattr(lookup, 'lookup', lookup)  # module sources/lookup.py or a function
except Exception:
    lookup = None


def bib_text_of(path):
    """The .bib text of a file; for a .tex file, the inside of its filecontents environment."""
    try:
        text = open(path, encoding='utf-8').read()
    except OSError as error:
        raise SystemExit('cannot read %s: %s' % (path, error.strerror or error))
    if path.endswith('.tex'):
        m = re.search(r'\\begin\{filecontents\*?\}(?:\[[^\]]*\])?\{[^}]*\}\n?(.*?)\\end\{filecontents\*?\}', text, re.S)
        if not m:
            raise SystemExit('no filecontents environment in %s; give the .bib file it names in \\bibliography{...} instead' % path)
        text = m.group(1)
    return text


def load_records(path):
    """{key: [Record]} from a JSON file {key: [record dict]}; unknown fields are ignored."""
    names = {f.name for f in dataclasses.fields(Record)}
    try:
        data = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise SystemExit('cannot read records file %s: %s' % (path, error))
    return {k: [Record(**{n: v for n, v in d.items() if n in names}) for d in recs] for k, recs in data.items()}


def with_search(entry, v, res, as_of):
    """The verdict of an unresolved entry once search hits are added: shown under 'search', never applied to the file."""
    new = judge.judge(entry, list(v.records) + list(res), as_of)
    for f in new.findings:
        # One search hit is a lead, not agreement between sources: show it, change nothing.
        if f.action in ('fix', 'add') and {s for s, _, _ in f.evidence} <= {'edu'}:
            f.action, f.reason = 'note', 'found by search, not in the databases; open the link and confirm: ' + f.proposed
    only_search = not any(f.action in ('fix', 'add', 'hold') and {s for s, _, _ in f.evidence} - {'edu'} for f in new.findings)
    version = [f for f in new.findings if f.field == 'version']
    if new.status == 'ok':
        new.findings.append(Finding('record', '', 'note', reason='the entry agrees with the page found by search; open the link and confirm',
                                    evidence=[('edu', ' '.join(x for x in (r.venue, r.year) if x), r.url) for r in res]))
    if new.status == 'ok' or (new.status == 'changes' and only_search) or \
            (new.status == 'published' and all({s for s, _, _ in f.evidence} <= {'edu'} for f in version)):
        # Whatever rests on a search hit alone gets its own label, apart from what the databases settled.
        new.status = 'search'
    return new


def with_settled(v, res):
    """Add to each held field what the publisher's page (found by search) shows. The field stays held: nothing is applied."""
    for r in res:
        for name, value in (('year', r.year), ('pages', r.pages), ('doi', r.doi), ('author', ' and '.join(r.authors))):
            for f in v.findings:
                if value and f.field == name and f.action == 'hold' and not any(s == 'publisher page (search)' for s, _, _ in f.evidence):
                    f.evidence = list(f.evidence) + [('publisher page (search)', value, r.url)]
                    f.reason += '; the publisher page found by search shows %s; open the link and confirm, nothing was changed' % value
    v.records = list(v.records) + list(res)
    return v


def main(argv=None):
    """Run the check, write DIR/report.md and DIR/fixed.bib, print the status counts."""
    ap = argparse.ArgumentParser(prog='bibcheck', description='Check a .bib file against official records.')
    ap.add_argument('file', help='.bib file, or .tex with the bib inside filecontents')
    ap.add_argument('--out', default='bibcheck-out', help='output directory (default: bibcheck-out)')
    ap.add_argument('--offline', action='store_true', help='no network; use --records only')
    ap.add_argument('--keys', default='', help='comma-separated keys to check (default: all)')
    ap.add_argument('--records', help='JSON file {key: [record]} used instead of looking up those keys')
    ap.add_argument('--edu', action='store_true', help='for entries no database settled, ask ChatGPT (Codex CLI) to search, and for fields where the databases disagree, to read the publisher page; every answer is checked against the page it cites and only shown, never applied')
    ap.add_argument('--as-of', default='', help="date the citing paper was submitted (YYYY or YYYY-MM-DD); a version published in a later year is reported as 'published_later', not as something missed")
    ap.add_argument('--cache', default='.bibcheck-cache', help='cache directory for source responses')
    a = ap.parse_args(argv)
    if a.as_of and not re.fullmatch(r'\d{4}(-\d{2}(-\d{2})?)?', a.as_of):
        ap.error('--as-of takes YYYY or YYYY-MM-DD, got %r' % a.as_of)
    if a.offline and not a.records:
        ap.error('--offline needs --records FILE (the records.json of an earlier run)')
    text = bib_text_of(a.file)
    entries = parse(text)
    keys = {k.strip() for k in a.keys.split(',') if k.strip()}
    if keys:
        missing = sorted(keys - {e['key'] for e in entries})
        if missing:
            print('not in the file: ' + ', '.join(missing), file=sys.stderr)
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
    is_search = lambda r: getattr(r, 'source', '') == 'edu'
    is_settle = lambda r: getattr(r, 'source', '') == 'settle'
    recs = {e['key']: given.get(e['key'], found.get(e['key'], [])) for e in entries}
    # Search hits never count as a database: judge without them first, as the live run does.
    verdicts = [judge.judge(e, [r for r in recs[e['key']] if not is_search(r) and not is_settle(r)], a.as_of or None) for e in entries]
    failed = {} if a.offline else getattr(lookup_all, 'failed', {})
    for i, v in enumerate(verdicts):
        # A source that did not answer is not a source that found nothing: propose nothing for this entry.
        if v.key in failed and v.status != 'skipped':
            verdicts[i] = Verdict(v.key, 'unchecked', findings=[Finding('lookup', '', 'note', reason='no answer from ' + ', '.join(failed[v.key]) + '; run again')], records=v.records)
    by_key = {e['key']: e for e in entries}
    hits = {i: [r for r in recs[e['key']] if is_search(r)] for i, e in enumerate(entries)}   # saved hits, on a replay
    settled = {i: [r for r in recs[e['key']] if is_settle(r)] for i, e in enumerate(entries)}
    if a.edu and not a.offline:
        from concurrent.futures import ThreadPoolExecutor
        from bibcheck import edu
        # Papers only: a web page or code repository cited as @misc has no published version to look for.
        paper = lambda e: e['type'] in ('article', 'inproceedings', 'conference') or judge.entry_kind(e) == 'preprint'
        todo = [i for i, v in enumerate(verdicts) if v.status == 'unresolved' and paper(entries[i]) and not hits[i]]
        print('search step: %d unresolved entries' % len(todo), file=sys.stderr, flush=True)
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda i: edu.search(entries[i], cache_dir=a.cache), todo))
        hits.update(zip(todo, results))
        # Fields the databases disagree on, in entries they did find: ask which value the publisher's page shows.
        todo = [i for i, v in enumerate(verdicts) if v.status in ('held', 'changes') and edu.conflicts(v.findings) and not settled[i]]
        print('conflict step: %d entries with a field the databases disagree on' % len(todo), file=sys.stderr, flush=True)
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda i: edu.settle(entries[i], verdicts[i].findings, cache_dir=a.cache), todo))
        settled.update(zip(todo, results))
        a.settle_log = {entries[i]['key']: {'asked': edu.conflicts(verdicts[i].findings), 'error': r.error,
                                            'rejected': [(c, why) for c, why in r.rejected]} for i, r in zip(todo, results)}
    for i, res in hits.items():
        v = verdicts[i]
        if not len(res):
            continue
        if v.status != 'unresolved':
            v.records = list(v.records) + list(res)   # kept for the record; the databases already settled this entry
            continue
        verdicts[i] = with_search(entries[i], v, res, a.as_of or None)
    for i, res in settled.items():
        if len(res) and verdicts[i].status in ('held', 'changes'):
            with_settled(verdicts[i], res)
    records_out = {v.key: [vars(r) if not isinstance(r, dict) else r for r in v.records] for v in verdicts}
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, 'report.md'), 'w', encoding='utf-8') as f:
        f.write(report.to_markdown(verdicts, judge.venue_report(entries)))
    with open(os.path.join(a.out, 'report.html'), 'w', encoding='utf-8') as f:
        f.write(report.to_html(verdicts, {e['key']: bibparse_plain(e['fields'].get('title', '')) for e in entries}, judge.venue_report(entries)))
    with open(os.path.join(a.out, 'fixed.bib'), 'w', encoding='utf-8') as f:
        f.write(report.apply(text, verdicts))
    with open(os.path.join(a.out, 'records.json'), 'w', encoding='utf-8') as f:
        json.dump(records_out, f, ensure_ascii=False, indent=1)
    if getattr(a, 'settle_log', None):
        with open(os.path.join(a.out, 'conflicts.json'), 'w', encoding='utf-8') as f:
            json.dump(a.settle_log, f, ensure_ascii=False, indent=1)
    c = report.counts(verdicts)
    print(' '.join('%s=%d' % kv for kv in c.items()) + ' total=%d' % len(verdicts))
    applied = sum(f.action in report.APPLIED for v in verdicts for f in v.findings)
    left = sum(v.status in ('held', 'published', 'published_later', 'accepted', 'search') for v in verdicts)
    print('fixed.bib: %d field(s) changed where no source disagreed; %d entr%s left for you to decide' % (applied, left, 'y' if left == 1 else 'ies'))
    if c.get('unresolved') or c.get('unchecked'):
        print('%d not found in any source; %d not checked because a source did not answer (run again)' % (c.get('unresolved', 0), c.get('unchecked', 0)))
    print('wrote', ', '.join(os.path.join(a.out, n) for n in ('report.html (open in a browser)', 'report.md', 'fixed.bib', 'records.json')))
    return 0
