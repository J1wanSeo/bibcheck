"""Offline source contracts using saved official responses and small edge cases."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from urllib.parse import parse_qs
from bibcheck import cache
from bibcheck.model import Record
from bibcheck.sources import crossref, dblp, arxiv, eprint, openalex, cvf, lookup

FIXTURES = Path(__file__).parent / 'fixtures' / 'sources'


def entry(title, **fields):
    """Make a parsed entry without invoking any network source."""
    return {'key': 'paper', 'type': 'article', 'fields': {'title': title, **fields}}


class SourceTests(unittest.TestCase):
    def test_crossref_all_versions_and_print_year(self):
        response = (FIXTURES / 'q_theinvertedmultiindex.json').read_text()
        with patch.object(cache, 'get', return_value=response):
            records = crossref.find(entry('The inverted multi-index'))
        self.assertEqual({(r.kind, r.year) for r in records}, {('conference', '2012'), ('journal', '2015')})
        self.assertEqual(records[0].authors, ['A. Babenko', 'V. Lempitsky'])

    def test_crossref_doi_does_not_hide_other_versions(self):
        response = json.loads((FIXTURES / 'q_theinvertedmultiindex.json').read_text())
        journal = response['message']['items'][1]
        journal['published-online'] = {'date-parts': [[2014]]}
        with patch.object(cache, 'get', side_effect=[json.dumps({'message': journal}), json.dumps(response)]) as get:
            records = crossref.find(entry('The inverted multi-index', doi=journal['DOI']))
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0].year, '2015')
        self.assertEqual(get.call_count, 2)
        self.assertNotIn('author', get.call_args.args[0])

    def test_dblp_saved_count_and_batch(self):
        response = (FIXTURES / 'dblp_sparql.json').read_text()
        paper = entry('Improving language models by retrieving from trillions of tokens')
        with patch.object(cache, 'get', return_value=response) as get:
            records = dblp.find_many([paper])['paper']
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0].author_count, 28)
        self.assertEqual(records[0].authors, [])
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.args[0], 'https://sparql.dblp.org/sparql')
        query = parse_qs(get.call_args.kwargs['data'].decode())['query'][0]
        self.assertIn('signatureOrdinal', query)

    def test_dblp_author_order_and_duplicate_rows(self):
        rows = []
        for ordinal, name in [('2', 'Second Author'), ('1', 'First Author'), ('2', 'Second Author')]:
            rows.append({k: {'value': v} for k, v in {'p': 'https://dblp.org/rec/conf/test/a', 'title': 'Test.', 'name': name, 'ordinal': ordinal, 'n': '2'}.items()})
        with patch.object(cache, 'get', return_value=json.dumps({'results': {'bindings': rows}})):
            record = dblp.find(entry('Test'))[0]
        self.assertEqual(record.authors, ['First Author', 'Second Author'])

    def test_arxiv_saved_html(self):
        html = (FIXTURES / 'arxiv_2506.05176.html').read_text()
        paper = entry('Qwen3 Embedding: Advancing Text Embedding and Reranking Through Foundation Models', eprint='2506.05176', archiveprefix='arXiv')
        with patch.object(cache, 'get', return_value=html):
            record = arxiv.find(paper)[0]
        self.assertEqual(record.author_count, 12)
        self.assertEqual(record.authors[0], 'Yanzhao Zhang')
        self.assertEqual(record.year, '2025')
        self.assertEqual(record.published_as, '')

    def test_arxiv_verbatim_publication_cells(self):
        html = '<meta name="citation_title" content="Test"><table><tr><td>Journal reference:</td><td>J. Test 4 (2026), 1–9</td></tr><tr><td>Comments:</td><td>Accepted at <a>Venue</a></td></tr></table>'
        record = arxiv._record(html, 'https://arxiv.org/abs/1234.12345')[0]
        self.assertEqual(record.quote, 'J. Test 4 (2026), 1–9\nAccepted at Venue')
        self.assertEqual(record.published_as, record.quote)

    def test_eprint_publication_info(self):
        html = '<meta name="citation_title" content="Test"><dl><dt>Publication info:</dt><dd>USENIX Security 2026</dd></dl>'
        record = eprint._record(html, 'https://eprint.iacr.org/2025/123')[0]
        self.assertEqual(record.quote, 'USENIX Security 2026')
        self.assertEqual(record.year, '')

    def test_cvf_official_bibtex(self):
        html = '<div class="bibref">@InProceedings{A, title={Test}, author={Smith, Jane and Doe, John}, year={2021}, booktitle={ICCV}, pages={1--9}}</div>'
        record = cvf._record(html, 'https://openaccess.thecvf.com/test.html', 'Test')[0]
        self.assertEqual(record.authors, ['Jane Smith', 'John Doe'])
        self.assertEqual(record.pages, '1--9')

    def test_openalex_matches_title_and_published_location(self):
        work = {'title': 'Test', 'id': 'https://openalex.org/W1', 'type': 'article', 'publication_year': 2026, 'locations': [{'source': {'display_name': 'A Journal', 'type': 'journal'}}], 'authorships': [{'author': {'display_name': 'Jane Smith'}}]}
        with patch.object(cache, 'get', return_value=json.dumps({'results': [work, {'title': 'Unrelated'}]})):
            records = openalex.find(entry('Test', journal='arXiv'))
        self.assertEqual(len(records), 1)
        self.assertEqual((records[0].kind, records[0].venue), ('journal', 'A Journal'))
        self.assertEqual(records[0].volume, '')

    def test_transport_failure_and_malformed_json(self):
        paper = entry('Test', journal='arXiv preprint arXiv:1234.12345')
        for body in (None, '<html>blocked</html>'):
            with patch.object(cache, 'get', return_value=body):
                self.assertEqual(lookup(paper), [])

    def test_live_saved_dblp_retro_names(self):
        with patch.object(cache, 'get', return_value=(FIXTURES / 'dblp_retro.json').read_text()):
            records = dblp.find(entry('Improving language models by retrieving from trillions of tokens'))
        for record in records:
            self.assertEqual(len(record.authors), 28)
            self.assertEqual(record.authors[0], 'Sebastian Borgeaud')
            self.assertEqual(record.authors[-1], 'Laurent Sifre')

    def test_live_saved_cerium_renamed_title_and_publication(self):
        with patch.object(cache, 'get', return_value=(FIXTURES / 'arxiv_cerium.html').read_text()):
            records = arxiv.find(entry('A Scalable Multi-GPU Framework for Encrypted Large-Model Inference', journal='arXiv preprint arXiv:2512.11269'))
        self.assertEqual(len(records), 1)
        self.assertIn('Cerium:', records[0].title)
        self.assertIn("SOSP '26", records[0].published_as)
        self.assertIn('https://doi.org/10.1145/3830418.3843864', records[0].quote)
        self.assertNotIn('Focus to learn more', records[0].quote)

    def test_live_saved_rotom_publication_info(self):
        records = eprint._record((FIXTURES / 'eprint_rotom.html').read_text(), 'https://eprint.iacr.org/2025/1319')
        self.assertEqual(records[0].published_as, 'Published elsewhere. Minor revision. Usenix Security 2026')

    def test_live_saved_cvf_frozen_pages(self):
        records = cvf._record((FIXTURES / 'cvf_frozen.html').read_text(), 'https://openaccess.thecvf.com/', 'Frozen in Time: A Joint Video and Image Encoder for End-to-End Retrieval')
        self.assertEqual(records[0].pages, '1728-1738')

    def test_cache_success_failure_and_body_key(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = b'cached body'
        response.headers.get_content_charset.return_value = 'utf-8'
        with tempfile.TemporaryDirectory() as directory, patch('urllib.request.urlopen', return_value=response) as request, patch.object(cache.time, 'sleep'):
            self.assertEqual(cache.get('https://example.org/', cache_dir=directory), 'cached body')
            self.assertEqual(cache.get('https://example.org/', cache_dir=directory), 'cached body')
            self.assertEqual(request.call_count, 1)
            cache.get('https://example.org/', data=b'different', cache_dir=directory)
            self.assertEqual(request.call_count, 2)
            self.assertEqual(request.call_args.args[0].get_header('User-agent'), 'bibcheck/0.1')
            request.side_effect = TimeoutError()
            self.assertIsNone(cache.get('https://example.org/missing', cache_dir=directory))


if __name__ == '__main__':
    unittest.main()
