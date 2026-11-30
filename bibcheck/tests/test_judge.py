"""judge.judge and judge.venue_report on hand-built records (no network)."""
import unittest

from bibcheck.bibparse import parse
from bibcheck.judge import judge, venue_report
from bibcheck.model import CONFERENCE, JOURNAL, PREPRINT, Record

BABENKO = """@article{babenko2012imi,
  title={The inverted multi-index},
  author={Babenko, Artem and Lempitsky, Victor},
  journal={IEEE transactions on pattern analysis and machine intelligence},
  volume={37},
  number={6},
  pages={1247--1260},
  year={2014},
  publisher={IEEE}
}"""

FROZEN = """@inproceedings{frozen,
  title={Frozen in time: A joint video and image encoder for end-to-end retrieval},
  author={Bain, Max and Nagrani, Arsha and Varol, G{\\"u}l and Zisserman, Andrew},
  booktitle={Proceedings of the IEEE/CVF international conference on computer vision},
  pages={1728--1738},
  year={2021}
}"""

FROZEN_AUTHORS = ['Max Bain', 'Arsha Nagrani', 'Gül Varol', 'Andrew Zisserman']


def entry(text):
    return parse(text)[0]


def finding(verdict, name):
    return next((f for f in verdict.findings if f.field == name), None)


def tpami(source, **kw):
    base = dict(source=source, url='https://example.org/' + source, kind=JOURNAL,
                title='The Inverted Multi-Index', authors=['Artem Babenko', 'Victor Lempitsky'],
                venue='IEEE Transactions on Pattern Analysis and Machine Intelligence',
                year='2015', volume='37', number='6', pages='1247-1260')
    base.update(kw)
    return Record(**base)


class JudgeTest(unittest.TestCase):
    def test_online_first_year_fixed_when_sources_agree(self):
        v = judge(entry(BABENKO), [tpami('crossref'), tpami('dblp', venue='IEEE Trans. Pattern Anal. Mach. Intell.')])
        f = finding(v, 'year')
        self.assertEqual((f.action, f.current, f.proposed), ('fix', '2014', '2015'))
        self.assertEqual(len(f.evidence), 2)
        self.assertEqual(v.status, 'changes')

    def test_year_held_when_sources_disagree(self):
        v = judge(entry(BABENKO), [tpami('crossref'), tpami('dblp', year='2014')])
        f = finding(v, 'year')
        self.assertEqual((f.action, f.proposed), ('hold', ''))
        self.assertEqual({e[1] for e in f.evidence}, {'2014', '2015'})

    def test_pages_held_when_cvf_and_crossref_disagree(self):
        recs = [Record('cvf', 'https://openaccess.thecvf.com/x', CONFERENCE, title='Frozen in Time: A Joint Video and Image Encoder for End-to-End Retrieval',
                       authors=FROZEN_AUTHORS, venue='ICCV', year='2021', pages='1728-1738'),
                Record('crossref', 'https://doi.org/10.1109/ICCV48922.2021.00175', CONFERENCE,
                       title='Frozen in Time: A Joint Video and Image Encoder for End-to-End Retrieval',
                       authors=FROZEN_AUTHORS, venue='2021 IEEE/CVF International Conference on Computer Vision (ICCV)',
                       year='2021', pages='1708-1718', doi='10.1109/ICCV48922.2021.00175')]
        v = judge(entry(FROZEN), recs)
        f = finding(v, 'pages')
        self.assertEqual(f.action, 'hold')
        self.assertEqual(f.current, '1728--1738')
        self.assertEqual({(e[0], e[1]) for e in f.evidence}, {('cvf', '1728-1738'), ('crossref', '1708-1718')})
        self.assertTrue(all(e[2] for e in f.evidence))
        self.assertIsNone(finding(v, 'author'))  # accents and name order match
        self.assertEqual(finding(v, 'doi').action, 'add')

    def test_journal_entry_not_replaced_by_conference_version(self):
        cvpr = Record('crossref', 'https://doi.org/10.1109/CVPR.2012.6248038', CONFERENCE, title='The inverted multi-index',
                      authors=['Artem Babenko', 'Victor Lempitsky'], venue='2012 IEEE Conference on Computer Vision and Pattern Recognition',
                      year='2012', pages='3069-3076', doi='10.1109/CVPR.2012.6248038')
        v = judge(entry(BABENKO), [cvpr])
        self.assertEqual(v.status, 'unresolved')
        self.assertFalse([f for f in v.findings if f.action in ('fix', 'add')])
        v = judge(entry(BABENKO), [cvpr, tpami('crossref', doi='10.1109/TPAMI.2014.2361319')])
        self.assertIsNone(finding(v, 'pages'))
        self.assertIsNone(finding(v, 'type'))
        self.assertEqual(finding(v, 'doi').proposed, '10.1109/TPAMI.2014.2361319')
        self.assertEqual(finding(v, 'year').proposed, '2015')

    def test_and_others_expanded(self):
        e = entry("""@article{guidelines, title={Security guidelines}, author={Bossuat, Jean-Philippe and Cammarota, Rosario and others},
          journal={IACR Communications in Cryptology}, year={2024}}""")
        names = ['Jean-Philippe Bossuat', 'Rosario Cammarota', 'Ilaria Chillotti']
        r = Record('crossref', 'https://doi.org/x', JOURNAL, title='Security Guidelines', authors=names,
                   venue='IACR Communications in Cryptology', year='2024')
        f = finding(judge(e, [r]), 'author')
        self.assertEqual((f.action, f.proposed), ('fix', ' and '.join(names)))

    def test_preprint_published_as(self):
        e = entry("""@article{p, title={A paper}, author={Doe, Jane}, journal={arXiv preprint arXiv:2506.05176}, year={2025}}""")
        r = Record('arxiv', 'https://arxiv.org/abs/2506.05176', PREPRINT, title='A Paper', authors=['Jane Doe'], year='2025',
                   published_as='USENIX Security 2026', quote='Journal reference: USENIX Security 2026')
        v = judge(e, [r])
        self.assertEqual(v.status, 'published')
        f = finding(v, 'version')
        self.assertEqual(f.action, 'note')
        self.assertIn('USENIX Security 2026', f.reason)

    def test_accepted_is_not_published(self):
        e = entry("""@article{p, title={A paper}, author={Doe, Jane}, journal={arXiv preprint arXiv:2605.21965}, year={2026}}""")
        r = Record('arxiv', 'https://arxiv.org/abs/2605.21965', PREPRINT, title='A Paper', authors=['Jane Doe'], year='2026',
                   published_as='Accepted at the 40th Conference on Neural Information Processing Systems (NeurIPS 2026)')
        self.assertEqual(judge(e, [r]).status, 'accepted')

    def test_published_after_submission_date(self):
        e = entry("""@article{p, title={A paper}, author={Doe, Jane}, journal={arXiv preprint arXiv:2305.14325}, year={2023}}""")
        r = Record('dblp', 'https://dblp.org/rec/conf/icml/x', CONFERENCE, title='A paper.', authors=['Jane Doe'], author_count=1, venue='ICML', year='2024')
        self.assertEqual(judge(e, [r]).status, 'published')
        self.assertEqual(judge(e, [r], as_of='2023-09-25').status, 'published_later')
        self.assertEqual(judge(e, [r], as_of='2025-01-10').status, 'published')

    def test_first_page_only_source_does_not_shorten_a_range(self):
        e = entry("""@inproceedings{w, title={A paper}, author={Doe, Jane}, booktitle={Proceedings of the Symposium on Operating Systems Design and Implementation}, pages={181--194}, year={2002}}""")
        r = Record('crossref', 'https://doi.org/10.1145/x', CONFERENCE, title='A paper', authors=['Jane Doe'], author_count=1,
                   venue='Proceedings of the 5th Symposium on Operating Systems Design and Implementation', year='2002', pages='181')
        self.assertFalse([f for f in judge(e, [r]).findings if f.field == 'pages'])

    def test_page_count_comment_is_not_publication(self):
        e = entry("""@article{p, title={A paper}, author={Doe, Jane}, journal={arXiv preprint arXiv:2506.05176}, year={2025}}""")
        for said in ('17 pages, 14 figures', 'Preprint.'):
            r = Record('arxiv', 'https://arxiv.org/abs/2506.05176', PREPRINT, title='A Paper', authors=['Jane Doe'], year='2025', published_as=said)
            self.assertEqual(judge(e, [r]).status, 'unresolved')

    def test_renamed_preprint_still_matches_by_id(self):
        e = entry("""@article{p, title={Old name of the work}, author={Doe, Jane}, journal={arXiv preprint arXiv:2512.11269}, year={2025}}""")
        r = Record('arxiv', 'https://arxiv.org/abs/2512.11269', PREPRINT, title='Completely different new title', authors=['Jane Doe'], year='2025',
                   published_as="18 pages\nSymposium on Operating Systems Principles (SOSP '26)")
        v = judge(e, [r])
        self.assertEqual(v.status, 'published')
        self.assertEqual(finding(v, 'title').action, 'note')
        self.assertNotIn('18 pages', finding(v, 'version').reason)

    def test_long_and_short_venue_names_are_one_version(self):
        e = entry("""@article{t, title={A paper}, author={Doe, Jane}, journal={Advances in neural information processing systems}, volume={33}, year={2020}}""")
        r = Record('dblp', 'https://dblp.org/rec/conf/nips/x', CONFERENCE, title='A paper.', authors=['Jane Doe'], author_count=1, venue='NeurIPS', year='2020')
        self.assertEqual(finding(judge(e, [r]), 'type').proposed, 'inproceedings')

    def test_preprint_without_publication_is_unresolved(self):
        e = entry("""@misc{p, title={A paper}, author={Doe, Jane}, howpublished={arXiv preprint arXiv:2506.05176}, url={https://arxiv.org/abs/2506.05176}, year={2025}}""")
        r = Record('arxiv', 'https://arxiv.org/abs/2506.05176', PREPRINT, title='A Paper', authors=['Jane Doe'], year='2025')
        self.assertEqual(judge(e, [r]).status, 'unresolved')

    def test_no_records_and_skipped(self):
        self.assertEqual(judge(entry(BABENKO), []).status, 'unresolved')
        web = entry("""@misc{milvus, title={Milvus}, url={https://milvus.io}}""")
        self.assertEqual(judge(web, []).status, 'skipped')
        self.assertEqual(judge(entry("@book{b, title={A book}, year={2000}}"), []).status, 'skipped')

    def test_agreeing_entry_is_ok(self):
        v = judge(entry(BABENKO), [tpami('crossref', year='2014')])
        self.assertEqual(v.status, 'ok')

    def test_venue_spellings_and_duplicates(self):
        es = parse("""@article{a, title={One}, journal={Advances in neural information processing systems}}
@article{b, title={Two}, journal={Advances in Neural Information Processing Systems}}
@article{c, title={One}, journal={The VLDB Journal}}
@inproceedings{d, title={Three}, booktitle={Vldb}}""")
        r = venue_report(es)
        self.assertEqual(r['venues'], [{'Advances in neural information processing systems': ['a'],
                                        'Advances in Neural Information Processing Systems': ['b']}])
        self.assertEqual(r['duplicates'], [['a', 'c']])


if __name__ == '__main__':
    unittest.main()


class LetterCommandTests(unittest.TestCase):
    """A name written with a LaTeX letter command is the same name as its plain spelling."""
    def test_dotless_i_and_slashed_letters(self):
        from bibcheck import judge
        same = [(r'Ar{\i}k, Sercan {\"O}', 'Sercan Ö. Arik'), ('Sercan Ö. Arık', 'Sercan O. Arik'), (r'M{\o}ller, Anders', 'Anders Møller'),
                (r'{\L}ukasz Kaiser', 'Lukasz Kaiser'), (r'Stra{\ss}e, B', 'B Strasse')]
        for a, b in same:
            self.assertEqual(judge.family_names(a), judge.family_names(b), (a, b))
