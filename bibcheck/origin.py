"""Guess where a BibTeX entry was copied from, by its shape. A guess, not a fact: say so when reporting."""
import re

SCHOLAR_FIELDS = {'title', 'author', 'journal', 'booktitle', 'volume', 'number', 'pages', 'year',
                  'publisher', 'organization', 'school', 'institution', 'howpublished', 'note'}


def origin(entry, order=None):
    """'scholar' | 'dblp' | 'anthology' | 'other'.

    Google Scholar's export writes title first and author second, uses only a small fixed set of
    fields (never doi, url, month, editor) and cuts long author lists with 'and others'.
    order: field names in the order they appear in the file, when the caller has it.
    """
    f = entry['fields']; key = entry['key']
    if key.startswith('DBLP:') or 'biburl' in f or 'bibsource' in f:
        return 'dblp'
    if re.search(r'aclanthology\.org', f.get('url', '')) or re.fullmatch(r'[a-z\-]+-(etal-)?\d{4}-[a-z0-9\-]+', key):
        return 'anthology'
    names = list(order or f)
    if set(f) <= SCHOLAR_FIELDS and names[:2] == ['title', 'author'] and 'note' not in f:
        return 'scholar'
    return 'other'
