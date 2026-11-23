"""Offline search and independent evidence verification tests."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bibcheck import edu


class EduTests(unittest.TestCase):
    """Model suggestions are accepted only with page evidence."""
    def setUp(self):
        self.entry = {'key': 'private-key', 'type': 'article', 'fields': {
            'title': 'A {Secure} System', 'author': 'Ada Example', 'year': '2024',
            'journal': 'Proceedings', 'note': 'PRIVATE DO NOT SEND'}}
        self.candidate = {'url': 'https://example.org/paper', 'venue': 'Proceedings',
                          'year': '2024', 'kind': 'conference', 'pages': '', 'doi': '',
                          'quote': 'A Secure System. Proceedings 2024.'}
        self.page = '<html><body>A Secure System. Proceedings 2024.</body></html>'

    def run_search(self, page=None):
        """Use a fake runner and saved page text, with no network or Codex."""
        with tempfile.TemporaryDirectory() as directory:
            saved = Path(directory) / 'page.html'
            saved.write_text(self.page if page is None else page)
            with patch.object(edu, '_fetch', side_effect=lambda *args: saved.read_text()), \
                    patch.object(edu, '_public', return_value=True):
                return edu.search(self.entry, runner=lambda prompt: json.dumps([self.candidate]))

    def test_internal_address_is_refused(self):
        for url in ('http://127.0.0.1:9232/q', 'http://localhost/admin', 'http://10.0.0.5/', 'http://169.254.169.254/latest/meta-data'):
            self.candidate['url'] = url
            with patch.object(edu, '_fetch', side_effect=AssertionError('must not fetch')):
                result = edu.search(self.entry, runner=lambda prompt: json.dumps([self.candidate]))
            self.assertEqual(len(result), 0)
            self.assertEqual(result.rejected[0][1], 'not a public address')

    def test_quote_present(self):
        result = self.run_search('<p>a SECURE system.\n Proceedings 2024.</p>')
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].source, 'edu')
        self.assertEqual(result[0].quote, self.candidate['quote'])
        self.assertEqual(result.rejected, [])

    def test_quote_absent(self):
        result = self.run_search('<p>A Secure System. Different evidence.</p>')
        self.assertEqual(result, [])
        self.assertEqual(result.rejected[0][1], 'quote absent')

    def test_title_absent(self):
        self.candidate['quote'] = 'Proceedings 2024.'
        result = self.run_search('<p>Another Paper. Proceedings 2024.</p>')
        self.assertEqual(result, [])
        self.assertEqual(result.rejected[0][1], 'title absent')

    def test_malformed_json(self):
        with contextlib.redirect_stderr(io.StringIO()):
            result = edu.search(self.entry, runner=lambda prompt: 'not JSON')
        self.assertEqual(result, [])
        self.assertTrue(result.error)

    def test_prompt_has_only_allowed_metadata(self):
        def runner(prompt):
            self.assertIn('Ada Example', prompt)
            self.assertNotIn('PRIVATE DO NOT SEND', prompt)
            self.assertNotIn('private-key', prompt)
            return '[]'
        self.assertEqual(edu.search(self.entry, runner=runner), [])

    def test_blocked_page(self):
        result = self.run_search(self.page + '<p>Verify you are human</p>')
        self.assertEqual(result.rejected[0][1], 'could not verify')

    def test_script_is_not_evidence(self):
        result = self.run_search('<script>' + self.candidate['quote'] + '</script>')
        self.assertEqual(result.rejected[0][1], 'quote absent')

    def test_fetch_failure(self):
        with patch.object(edu, '_fetch', side_effect=OSError('blocked')):
            result = edu.search(self.entry, runner=lambda prompt: json.dumps([self.candidate]))
        self.assertEqual(result.rejected[0][1], 'could not verify')

    def test_missing_codex(self):
        with patch.object(edu.subprocess, 'run', side_effect=FileNotFoundError('codex missing')):
            with contextlib.redirect_stderr(io.StringIO()) as errors:
                result = edu.search(self.entry)
        self.assertEqual(result, [])
        self.assertIn('codex missing', errors.getvalue())

    def test_bad_candidate(self):
        result = edu.search(self.entry, runner=lambda prompt: '[{"year": 2024}]')
        self.assertEqual(result.rejected[0][1], 'malformed candidate')

    def test_malformed_url(self):
        self.candidate['url'] = 'https://[invalid'
        result = self.run_search()
        self.assertEqual(result.rejected[0][1], 'could not verify')

    def test_web_search_unavailable(self):
        response = type('Response', (), {'returncode': 0, 'stdout': ''})()
        with patch.object(edu.subprocess, 'run', return_value=response):
            with contextlib.redirect_stderr(io.StringIO()) as errors:
                result = edu.search(self.entry)
        self.assertEqual(result, [])
        self.assertIn('web search unavailable', errors.getvalue())
