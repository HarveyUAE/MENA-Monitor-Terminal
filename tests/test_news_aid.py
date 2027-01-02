import unittest
from scripts.fetch_feeds import report_tag


class AidRouting(unittest.TestCase):
    def test_un_relief_appeals(self):
        for title in ("Worsening conditions in Gaza, West Bank require $4.6 billion in aid: UN",
                      "UN seeks $2 billion in aid for Sudanese refugees"):
            self.assertEqual(report_tag(title, ""), "Humanitarian")

    def test_other_funding(self):
        for title in ("UN debates $2 billion in military aid for Lebanon",
                      "IMF seeks $3 billion in aid for central bank",
                      "UN seeks $2 billion in aid for bank bailout"):
            self.assertNotEqual(report_tag(title, ""), "Humanitarian")
