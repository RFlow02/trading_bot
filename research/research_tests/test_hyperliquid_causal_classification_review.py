"""Keep strictly later source timestamps distinct from equal-time ambiguity."""
import unittest

from research.research_tests.test_hyperliquid_causal_markouts import quote,trade,native,diagnostic


class EntryClassificationReviewTests(unittest.TestCase):
    def test_already_received_strictly_later_source_quote_is_no_predecessor(self):
        for source in (901,920,950):
            with self.subTest(source=source):
                events=[quote(950000000,source),trade(),quote(2000000000,1900),quote(6000000000,5900)]
                report=diagnostic(events)
                self.assertEqual(report['counts']['NO_PRECEDING_QUOTE'],2)
                self.assertEqual(report['counts']['PRE_ENTRY_TIMESTAMP_AMBIGUOUS'],0)
                for row in report['rows']:
                    self.assertEqual(row['entry_reason'],'NO_PRECEDING_QUOTE')
                    self.assertEqual(row['reason'],'NO_PRECEDING_QUOTE')
                    self.assertIsNone(row['entry']);self.assertIsNone(row['same_source_quote'])
                    self.assertIsNone(row['post_fill_bps'])
                self.assertTrue(all(row['post_fill_bps'] is None for row in native(events)))

    def test_equal_source_is_ambiguous_even_with_an_additional_later_source_quote(self):
        events=[quote(940000000,900),quote(950000000,920),trade(),quote(2000000000,1900)]
        row=diagnostic(events)['rows'][0]
        self.assertEqual(row['entry_reason'],'PRE_ENTRY_TIMESTAMP_AMBIGUOUS')
        self.assertEqual(row['same_source_quote']['source_ms'],900)
        self.assertIsNone(row['entry']);self.assertIsNone(native(events)[0]['post_fill_bps'])

    def test_strict_predecessors_keep_valid_or_stale_reason_despite_later_source_quote(self):
        for source,reason in ((800,'VALID'),(600,'PRE_ENTRY_QUOTE_STALE')):
            with self.subTest(source=source):
                events=[quote(900000000,source),quote(950000000,920),trade(),quote(2000000000,1900)]
                row=diagnostic(events)['rows'][0]
                self.assertEqual(row['entry_reason'],reason)
                self.assertEqual(row['nearest_strict_source_quote']['source_ms'],source)
                self.assertEqual(row['post_fill_bps'] is not None,reason=='VALID')
                self.assertEqual(native(events)[0]['post_fill_bps'] is not None,reason=='VALID')

    def test_future_obstacle_keeps_priority_and_exclusive_accounting(self):
        report=diagnostic([quote(950000000,920),trade()])
        self.assertEqual(report['counts']['FUTURE_QUOTE_ABSENT'],2)
        self.assertEqual(sum(report['counts'].values()),2)
        self.assertTrue(all(row['entry_reason']=='NO_PRECEDING_QUOTE' for row in report['rows']))
        self.assertTrue(all(row['reason']=='FUTURE_QUOTE_ABSENT' for row in report['rows']))


if __name__=='__main__':unittest.main()
