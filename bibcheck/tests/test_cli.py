"""Command-line behaviour: comment lines, replay of search hits, argument checks."""
import io
import json
import os
import tempfile
import pathlib
import unittest
from contextlib import redirect_stderr, redirect_stdout

from bibcheck import cli
from bibcheck.bibparse import parse
from bibcheck.model import Finding, Verdict
from bibcheck.report import apply

COMMENTED = """% @article{old, title={Dropped}, year={2001}}
@article{kept,
  title={Kept Paper},
  % check the year
  year={2010}
}
"""


def run(args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = cli.main(args)
        except SystemExit as stop:
            code = stop.code
    return code, out.getvalue(), err.getvalue()


class CommentTest(unittest.TestCase):
    def test_commented_entry_and_field_line(self):
        entries = parse(COMMENTED)
        self.assertEqual([e['key'] for e in entries], ['kept'])
        self.assertEqual(entries[0]['fields']['year'], '2010')

    def test_apply_keeps_comment_and_edits_the_field_below_it(self):
        fixed = apply(COMMENTED, [Verdict('kept', 'changes', [Finding('year', '2010', 'fix', '2011')])])
        self.assertIn('% check the year', fixed)
        self.assertIn('% @article{old, title={Dropped}, year={2001}}', fixed)
        self.assertEqual(fixed.count('year={2011}'), 1)
        self.assertNotIn('year={2010}', fixed)


class DoiTest(unittest.TestCase):
    def test_escaped_underscore_is_the_same_doi(self):
        from bibcheck import judge
        self.assertEqual(judge.doi_key('10.1162/TACL\\_A\\_00160'), judge.doi_key('https://doi.org/10.1162/tacl_a_00160'))


class ArgumentTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.bib = os.path.join(self.dir.name, 'a.bib')
        with open(self.bib, 'w', encoding='utf-8') as f:
            f.write('@article{p, title={A Paper Nobody Indexed Yet}, author={Doe, Jane}, journal={Some Journal}, year={2020}}\n')

    def tearDown(self):
        self.dir.cleanup()

    def test_missing_file_is_a_message_not_a_traceback(self):
        code, _, _ = run([os.path.join(self.dir.name, 'none.bib'), '--offline', '--records', self.bib])
        self.assertIn('cannot read', str(code))

    def test_offline_needs_records(self):
        code, _, err = run([self.bib, '--offline'])
        self.assertEqual(code, 2)
        self.assertIn('--records', err)

    def test_as_of_format(self):
        code, _, err = run([self.bib, '--offline', '--records', self.bib, '--as-of', '09/25/2026'])
        self.assertEqual(code, 2)
        self.assertIn('YYYY', err)

    def test_saved_search_hit_is_shown_but_not_applied(self):
        records = os.path.join(self.dir.name, 'r.json')
        hit = dict(source='edu', title='A Paper Nobody Indexed Yet', authors=['Jane Doe'], year='2021', venue='Some Journal',
                   kind='journal', url='https://example.org/paper', doi='', pages='', volume='', number='')
        with open(records, 'w', encoding='utf-8') as f:
            json.dump({'p': [hit]}, f)
        out = os.path.join(self.dir.name, 'out')
        code, _, _ = run([self.bib, '--offline', '--records', records, '--out', out])
        self.assertEqual(code, 0)
        fixed = pathlib.Path(os.path.join(out, 'fixed.bib')).read_text(encoding='utf-8')
        self.assertEqual(fixed, pathlib.Path(self.bib).read_text(encoding='utf-8'))
        self.assertIn('### p — search', pathlib.Path(os.path.join(out, 'report.md')).read_text(encoding='utf-8'))
        self.assertNotIn('— changes', pathlib.Path(os.path.join(out, 'report.md')).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
