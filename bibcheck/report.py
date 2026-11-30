"""Render verdicts as markdown and patch a .bib text with the agreed fixes only."""
import collections
import re

from bibcheck.bibparse import mask_comments

STATUSES = ('changes', 'held', 'published', 'unresolved', 'ok', 'skipped', 'unchecked', 'search', 'accepted', 'published_later')
APPLIED = ('fix', 'add')


def _cell(s):
    """Text safe inside one markdown table cell."""
    return re.sub(r'\s+', ' ', str(s or '')).replace('|', '\\|') or '—'


def _sources(evidence):
    """'source: value (link)' for every source that spoke."""
    return '<br>'.join('%s: %s%s' % (src, _cell(val), ' ([link](%s))' % url if url else '')
                       for src, val, url in evidence)


def counts(verdicts):
    """{status: number of entries}, in a fixed order."""
    c = collections.Counter(v.status for v in verdicts)
    return {s: c[s] for s in STATUSES if c[s]}


def to_markdown(verdicts, venue_groups=None):
    """Markdown report: a status count table, venue spellings and duplicates, then one block per entry."""
    out = ['# bibcheck report', '', '| status | entries |', '|---|---|']
    out += ['| %s | %d |' % kv for kv in counts(verdicts).items()]
    out += ['| total | %d |' % len(verdicts), '']
    venue_groups = venue_groups or {}
    if venue_groups.get('venues'):
        out += ['## One venue, several spellings', '']
        for g in venue_groups['venues']:
            out += ['- ' + '; '.join('"%s" (%s)' % (sp, ', '.join(keys)) for sp, keys in g.items())]
        out.append('')
    if venue_groups.get('duplicates'):
        out += ['## One paper under several keys', '']
        out += ['- ' + ', '.join(keys) for keys in venue_groups['duplicates']]
        out.append('')
    out += ['## Entries', '']
    for v in verdicts:
        out.append('### %s — %s' % (v.key, v.status))
        out.append('')
        if v.findings:
            out += ['| field | current | proposed | action | sources |', '|---|---|---|---|---|']
            for f in v.findings:
                out.append('| %s | %s | %s | %s | %s |' % (f.field, _cell(f.current), _cell(f.proposed),
                                                          f.action, _sources(f.evidence) or '—'))
            notes = ['- %s: %s' % (f.field, f.reason) for f in v.findings if f.reason]
            out += [''] + notes
        elif v.status == 'ok':
            out.append('No change: every source that spoke agrees with the entry.')
        elif v.status == 'skipped':
            out.append('Skipped: out of scope (web page, book or similar).')
        else:
            out.append('No source matched this entry.')
        links = sorted({r.url for r in v.records if r.url})
        if links:
            out += ['', 'Records: ' + ', '.join('[%s](%s)' % (i + 1, u) for i, u in enumerate(links))]
        out.append('')
    return '\n'.join(out)


def _entries(text):
    """Spans of entries: [(type_start, type_end, key, body_start, close_index)]; close_index is the final '}'."""
    out, i, n = [], 0, len(text)
    pat = re.compile(r'@([A-Za-z]+)\s*\{')
    while True:
        m = pat.search(text, i)
        if not m:
            return out
        j = k = m.end()
        depth = 1
        while k < n and depth:
            depth += (text[k] == '{') - (text[k] == '}')
            k += 1
        i = k
        if m.group(1).lower() in ('comment', 'string', 'preamble'):
            continue
        comma = text.find(',', j, k - 1)
        if comma < 0:
            continue
        out.append((m.start(1), m.end(1), text[j:comma].strip(), comma + 1, k - 1))


def _fields(text, start, end):
    """Field spans inside an entry body: {name: (name_start, value_start, value_end, delim)}; delim is '{', '"' or ''."""
    out, p = {}, start
    fpat = re.compile(r'\s*([A-Za-z][\w-]*)\s*=\s*')
    while True:
        fm = fpat.match(text, p, end)
        if not fm:
            return out
        q = fm.end()
        if q < end and text[q] in '{"':
            delim, e, d = text[q], q + 1, 1 if text[q] == '{' else 0
            if delim == '{':
                while e < end and d:
                    d += (text[e] == '{') - (text[e] == '}')
                    e += 1
                vs, ve = q + 1, e - 1
            else:
                while e < end and (text[e] != '"' or d):
                    d += (text[e] == '{') - (text[e] == '}')
                    e += 1
                vs, ve, e = q + 1, e, e + 1
        else:
            delim, e = '', q
            while e < end and text[e] not in ',\n}':
                e += 1
            vs, ve = q, e
            while ve > vs and text[ve - 1].isspace():
                ve -= 1
        out[fm.group(1).lower()] = (fm.start(1), vs, ve, delim)
        p = re.compile(r'\s*,?').match(text, e, end).end()


def _patch_entry(text, ent, findings):
    """Edits [(start, end, new_text)] for one entry from its fix/add findings."""
    ts, te, _, bs, close = ent
    fields = _fields(text, bs, close)
    typ = text[ts:te].lower()
    edits = []
    for f in findings:
        if f.field == 'type':
            edits.append((ts, te, f.proposed))
            rename = {'article': ('booktitle', 'journal'), 'inproceedings': ('journal', 'booktitle')}.get(f.proposed)
            if rename and rename[0] in fields and rename[1] not in fields:
                ns = fields[rename[0]][0]
                edits.append((ns, ns + len(rename[0]), rename[1]))
            typ = f.proposed
    for f in findings:
        if f.field in ('type', 'version'):
            continue
        name = f.field
        if name == 'venue':
            name = 'journal' if typ == 'article' else 'booktitle'
        if name in fields:
            _, vs, ve, delim = fields[name]
            new = f.proposed if delim or re.fullmatch(r'\d+', f.proposed) else '{%s}' % f.proposed
            edits.append((vs, ve, new))
        else:
            edits.append(_insertion(text, bs, close, fields, name, f.proposed))
    return edits


def _insertion(text, bs, close, fields, name, value):
    """Edit that adds 'name={value}' after the last field, copying the entry's indentation and '=' style."""
    if not fields:
        return (close, close, '  %s={%s}\n' % (name, value))
    first = min(fields.values())
    line_start = text.rfind('\n', bs, first[0]) + 1
    indent = text[line_start:first[0]] if line_start and not text[line_start:first[0]].strip() else '  '
    eq = re.compile(r'[\w-]+(\s*=\s*)').match(text, first[0]).group(1)
    last = max(fields.values(), key=lambda v: v[2])
    end = last[2] + (1 if last[3] else 0)
    m = re.compile(r'\s*,').match(text, end, close)
    line = '%s%s%s{%s}' % (indent, name, eq, value)
    if m:
        return (m.end(), m.end(), '\n' + line + ',')
    return (end, end, ',\n' + line)


def apply(bib_text, verdicts):
    """New .bib text with only 'fix'/'add' findings applied; every other byte is kept as it was."""
    todo = collections.defaultdict(list)
    for v in verdicts:
        todo[v.key].append([f for f in v.findings if f.action in APPLIED])
    edits = []
    masked = mask_comments(bib_text)   # same offsets; a commented-out line is neither an entry nor a field
    for ent in _entries(masked):
        queue = todo.get(ent[2])
        if queue:
            edits += _patch_entry(masked, ent, queue.pop(0))
    for s, e, new in sorted(edits, reverse=True):
        bib_text = bib_text[:s] + new + bib_text[e:]
    return bib_text


LABELS = {'changes': '수정 제안', 'held': '출처 불일치', 'published': '출판본 있음', 'published_later': '제출 뒤 출판',
          'accepted': '채택만 확인', 'search': '검색으로 확인', 'unresolved': '판정 못 함', 'unchecked': '조회 실패',
          'ok': '차이 없음', 'skipped': '대상 아님'}
ACTIONS = {'fix': '수정', 'add': '추가', 'hold': '보류', 'note': '알림'}
PAGE = '''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>bibcheck report</title><style>
body{font:14px/1.55 -apple-system,"Apple SD Gothic Neo","Noto Sans KR",sans-serif;color:#1b1b19;background:#fafaf8;margin:0;padding:20px 16px}
main{max-width:980px;margin:auto}h1{font-size:20px;margin:0 0 4px}.sub{color:#666;margin:0 0 12px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 14px}button{font:inherit;border:1px solid #ccc;background:#fff;border-radius:999px;padding:3px 11px;cursor:pointer}
button[aria-pressed=true]{background:#1b1b19;color:#fff;border-color:#1b1b19}
section{background:#fff;border:1px solid #ddd;border-radius:8px;padding:10px 12px;margin:0 0 10px}
h2{font-size:14.5px;margin:0 0 6px;font-family:ui-monospace,Menlo,monospace}.tag{font:12px -apple-system,sans-serif;border-radius:4px;padding:1px 7px;margin-left:6px;background:#eee}
.changes .tag{background:#dff3ea;color:#0b6e56}.held .tag,.unchecked .tag{background:#fdebd3;color:#8a4b00}.published .tag,.published_later .tag,.accepted .tag,.search .tag{background:#e3ecfb;color:#1c4f9c}
table{border-collapse:collapse;width:100%%;table-layout:fixed}td,th{border-top:1px solid #eee;padding:4px 6px;text-align:left;vertical-align:top;overflow-wrap:anywhere}
th{color:#666;font-weight:600;font-size:12px}col.f{width:9%%}col.a{width:8%%}col.v{width:25%%}
del{background:#fde4df;color:#9a2d16;text-decoration:line-through}ins{background:#dff3ea;color:#0b6e56;text-decoration:none}
.ttl{margin:0 0 6px;color:#333}.why{color:#555;margin:4px 0 0;padding-left:18px}.src{font-size:12.5px;color:#444}a{color:#1c4f9c}
</style></head><body><main><h1>bibcheck 리포트</h1><p class="sub">%(total)d개 항목. 초록은 출처가 모두 일치해 fixed.bib에 반영한 값이고, 그 밖의 것은 링크를 열어 직접 판단합니다.</p>
<div class="chips"><button aria-pressed="true" data-s="">전체 %(total)d</button>%(chips)s</div>
%(entries)s</main><script>
document.querySelectorAll('button').forEach(function(b){b.onclick=function(){
document.querySelectorAll('button').forEach(function(x){x.setAttribute('aria-pressed',x===b)});
document.querySelectorAll('section').forEach(function(s){s.hidden=b.dataset.s&&!s.classList.contains(b.dataset.s)})}})
</script></body></html>'''


def to_html(verdicts, titles=None, venue_groups=None):
    """One self-contained HTML page: per entry, the current value struck out next to the proposed one, with every source linked."""
    import html
    esc = lambda s: html.escape(re.sub(r'\s+', ' ', str(s or '')))
    link = lambda url, text: '<a href="%s">%s</a>' % (esc(url), text) if str(url).startswith(('http://', 'https://')) else text
    chips = ''.join('<button aria-pressed="false" data-s="%s">%s %d</button>' % (s, LABELS[s], n) for s, n in counts(verdicts).items())
    blocks = []
    for v in verdicts:
        rows = ''
        for f in v.findings:
            applied = f.action in APPLIED
            cur = ('<del>%s</del>' if f.action == 'fix' else '%s') % esc(f.current) if f.current else '—'
            new = '<ins>%s</ins>' % esc(f.proposed) if applied and f.proposed else esc(f.proposed) or '—'
            src = '<br>'.join('%s: %s' % (link(url, esc(s)), esc(val)) for s, val, url in f.evidence) or '—'
            rows += '<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="src">%s</td></tr>' % (
                esc(f.field), ACTIONS.get(f.action, esc(f.action)), cur, new, src)
        body = ('<table><col class="f"><col class="a"><col class="v"><col class="v"><col>'
                '<tr><th>필드</th><th>처리</th><th>현재값</th><th>제안값</th><th>출처가 말한 값</th></tr>%s</table>' % rows) if rows else ''
        why = ''.join('<li>%s: %s</li>' % (esc(f.field), esc(f.reason)) for f in v.findings if f.reason)
        links = sorted({r.url for r in v.records if getattr(r, 'url', '')})
        recs = '<p class="src">기록: %s</p>' % ' · '.join(link(u, esc(re.sub(r'^https?://', '', u))) for u in links) if links else ''
        title = (titles or {}).get(v.key, '')
        blocks.append('<section class="%s"><h2>%s<span class="tag">%s</span></h2>%s%s%s%s</section>' % (
            v.status, esc(v.key), LABELS.get(v.status, esc(v.status)), '<p class="ttl">%s</p>' % esc(title) if title else '',
            body, '<ul class="why">%s</ul>' % why if why else '', recs))
    extra, groups = '', venue_groups or {}
    if groups.get('venues'):
        extra += '<section class="note"><h2>같은 학회·학술지를 여러 표기로 적음</h2><ul class="why">%s</ul></section>' % ''.join(
            '<li>%s</li>' % esc('; '.join('"%s" (%s)' % (sp, ', '.join(keys)) for sp, keys in g.items())) for g in groups['venues'])
    if groups.get('duplicates'):
        extra += '<section class="note"><h2>같은 논문이 여러 키로 들어 있음</h2><ul class="why">%s</ul></section>' % ''.join(
            '<li>%s</li>' % esc(', '.join(keys)) for keys in groups['duplicates'])
    return PAGE % {'total': len(verdicts), 'chips': chips, 'entries': '\n'.join(blocks) + extra}
