import re
def mask_comments(text):
    """The text with every line that starts with % blanked to spaces of the same length, so offsets stay valid."""
    return re.sub(r'(?m)^[ \t]*%.*$', lambda m: ' ' * len(m.group(0)), text)
def parse(text):
    """Entries of a .bib text: [{'type','key','fields':{name: raw value}}]. Brace-balanced, no macros expanded. Lines starting with % are ignored."""
    text = mask_comments(text)
    out, i, n = [], 0, len(text)
    while True:
        m = re.compile(r'@([A-Za-z]+)\s*\{').search(text, i)
        if not m: break
        typ = m.group(1).lower(); j = m.end(); depth = 1; k = j
        while k < n and depth:
            depth += (text[k] == '{') - (text[k] == '}'); k += 1
        body = text[j:k-1]; i = k
        if typ in ('comment', 'string', 'preamble'): continue
        key, _, rest = body.partition(',')
        fields = {}; p = 0
        while True:
            fm = re.compile(r'\s*([A-Za-z][\w-]*)\s*=\s*').match(rest, p)
            if not fm: break
            q = fm.end()
            if q < len(rest) and rest[q] == '{':
                d = 1; e = q + 1
                while e < len(rest) and d: d += (rest[e] == '{') - (rest[e] == '}'); e += 1
                val = rest[q+1:e-1]
            elif q < len(rest) and rest[q] == '"':
                e = q + 1; d = 0
                while e < len(rest) and (rest[e] != '"' or d): d += (rest[e] == '{') - (rest[e] == '}'); e += 1
                val = rest[q+1:e]; e += 1
            else:
                e = q
                while e < len(rest) and rest[e] not in ',\n': e += 1
                val = rest[q:e].strip()
            fields[fm.group(1).lower()] = re.sub(r'\s+', ' ', val).strip()
            cm = re.compile(r'\s*,?').match(rest, e); p = cm.end()
        out.append({'type': typ, 'key': key.strip(), 'fields': fields})
    return out
# LaTeX commands that stand for a letter of their own (not an accent on the next letter).
LETTERS = {'i': 'i', 'j': 'j', 'o': 'o', 'O': 'O', 'l': 'l', 'L': 'L', 'ss': 'ss', 'ae': 'ae', 'AE': 'AE', 'oe': 'oe', 'OE': 'OE', 'aa': 'a', 'AA': 'A'}
def plain(s):
    s = re.sub(r'\\(%s)(?![a-zA-Z])\s*' % '|'.join(sorted(LETTERS, key=len, reverse=True)), lambda m: LETTERS[m.group(1)], s or '')
    s = re.sub(r'\\[a-zA-Z]+\s*|\\.', '', s)
    return re.sub(r'[{}$]', '', s)
def squash(s): return re.sub(r'[^a-z0-9]', '', plain(s).lower())
