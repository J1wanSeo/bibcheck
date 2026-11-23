"""report.apply and report.to_markdown."""
import os
import unittest

from bibcheck.bibparse import parse
from bibcheck.model import Finding, Verdict
from bibcheck.report import apply, to_html, to_markdown

BIB = """% my references
@article{a,
  title={First},
  author={Doe, Jane},
  year={2014},
  pages={1-2}
}

@inproceedings{ b ,
  title = "Second",
  year  = 2020
}
% trailing comment
"""

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class HtmlTest(unittest.TestCase):
    def test_diff_and_escaping(self):
        page = to_html([Verdict('a<b', 'changes', [
            Finding('year', '2014', 'fix', '2015', evidence=[('crossref', '<i>2015</i>', 'https://doi.org/10.1/x')]),
            Finding('pages', '1-2', 'hold', evidence=[('cvf', '1-2', 'javascript:alert(1)')])])])
        self.assertIn('<del>2014</del>', page)
        self.assertIn('<ins>2015</ins>', page)
        self.assertIn('href="https://doi.org/10.1/x"', page)
        self.assertIn('&lt;i&gt;2015&lt;/i&gt;', page)       # text from a source is never markup
        self.assertNotIn('javascript:', page)                 # only web links become links
        self.assertIn('a&lt;b', page)
        self.assertNotIn('<del>1-2</del>', page)              # a held value is not struck out


class ApplyTest(unittest.TestCase):
    def verdicts(self):
        return [Verdict('a', 'changes', [
                    Finding('year', '2014', 'fix', '2015', evidence=[('crossref', '2015', 'u')]),
                    Finding('pages', '1-2', 'hold', evidence=[('cvf', '1-2', 'u'), ('crossref', '3-4', 'u')]),
                    Finding('doi', '', 'add', '10.1/x', evidence=[('crossref', '10.1/x', 'u')])]),
                Verdict('b', 'ok')]

    def test_only_fix_and_add_change(self):
        out = apply(BIB, self.verdicts())
        self.assertIn('year={2015}', out)
        self.assertIn('pages={1-2}', out)
        self.assertIn('  doi={10.1/x}\n}', out)
        self.assertTrue(out.startswith('% my references\n@article{a,\n  title={First},'))
        self.assertEqual(out.split('\n\n', 1)[1], BIB.split('\n\n', 1)[1])  # untouched entry byte-identical

    def test_bare_and_quoted_values(self):
        out = apply(BIB, [Verdict('b', 'changes', [Finding('year', '2020', 'fix', '2021'),
                                                    Finding('title', 'Second', 'fix', 'Second!')])])
        self.assertIn('year  = 2021\n}', out)
        self.assertIn('title = "Second!"', out)

    def test_type_fix_renames_venue_field(self):
        bib = '@article{n,\n  title={T},\n  journal={Advances in Neural Information Processing Systems},\n  year={2020},\n}\n'
        out = apply(bib, [Verdict('n', 'changes', [Finding('type', 'article', 'fix', 'inproceedings')])])
        self.assertEqual(out, bib.replace('@article', '@inproceedings').replace('journal=', 'booktitle='))

    def test_round_trip_on_real_file_keeps_keys(self):
        path = next((p for p in (os.path.join(ROOT, 'ref.bib'), os.path.join(ROOT, 'bibtex-ref', 'ref.bib')) if os.path.exists(p)), None)
        if not path:
            self.skipTest('no personal ref.bib on this machine')
        with open(path, encoding='utf-8') as fh:
            text = fh.read()
        entries = parse(text)
        vs = [Verdict(e['key'], 'changes', [Finding('year', e['fields'].get('year', ''),
                                                    'fix' if e['fields'].get('year') else 'add', '1999')])
              for e in entries[:20]]
        out = apply(text, vs)
        self.assertEqual([e['key'] for e in parse(out)], [e['key'] for e in entries])
        self.assertTrue(all(e['fields']['year'] == '1999' for e in parse(out)[:20]))
        self.assertEqual(apply(text, []), text)

    def test_markdown(self):
        md = to_markdown(self.verdicts(), {'venues': [{'NeurIPS': ['x'], 'Neurips': ['y']}], 'duplicates': [['p', 'q']]})
        self.assertIn('| changes | 1 |', md)
        self.assertIn('| ok | 1 |', md)
        self.assertIn('| pages | 1-2 | — | hold | cvf: 1-2 ([link](u))<br>crossref: 3-4 ([link](u)) |', md)
        self.assertIn('### b — ok', md)
        self.assertIn('p, q', md)


if __name__ == '__main__':
    unittest.main()
