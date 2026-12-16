import unittest

from lab.density_report import score, summarize


class ReportTests(unittest.TestCase):
    def test_exact_value(self):
        for text,ok in [("742 subscribers.",True),("1742",False),("742 or 743",False),("",False)]:
            row = dict(text=text, turn=0, expected=742, ends=1)
            self.assertEqual(score(row)["read"], ok)
            self.assertFalse(score(dict(row, ends=0))["read"])
            self.assertEqual(score(dict(row, ends=0))["exact"], ok)

    def test_normalized_center_and_edges(self):
        row = dict(text="POINT|500|500", turn=1, bounds=[1280,720,1300,760], ends=1)
        self.assertTrue(score(row)["hit"])
        self.assertFalse(score(dict(row, text="POINT|499|500"))["hit"])
        self.assertFalse(score(dict(row, ends=0))["hit"])

    def test_unpaired_or_duplicate_rows(self):
        row = dict(text="742", turn=0, ends=1, width=1280, tokens=256, expected=742)
        for data in [[],[row],[row,row]]:
            with self.assertRaises(ValueError):
                list(summarize(data))

    def test_compare_paired_profiles(self):
        rows = [dict(width=w,tokens=t,expected=n,turn=i,ends=int(n != 315 or i == 1),
                     text="POINT|500|500" if i else str(n), bounds=[1275,715,1290,730],
                     vision_ms=100+i, prefill_ms=20, peak_mib=42)
                for w,t in [(1280,256),(2560,64),(2560,256),(2560,448),(2560,1024)]
                for n in (742,315,869) for i in (0,1)]
        results = list(summarize(rows))
        self.assertEqual(len(results), 5)
        for group in results:
            self.assertEqual((group["exact"], group["read"], group["hits"]), (3,2,3))
            self.assertEqual(group["vision_ms"], 100.5)
