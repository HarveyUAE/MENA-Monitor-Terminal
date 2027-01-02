from datetime import datetime, timezone
import unittest

from scripts.fetch_feeds import best_report, headline_kind


class GalleryLeads(unittest.TestCase):
    def test_gallery_remains_available_but_yields_to_reporting(self):
        base = dict(_ts=datetime.now(timezone.utc), grade="B2", label="regional", source="Outlet")
        report = dict(base, title="Storm forces schools to close", url="https://example.org/story")
        for title in ("Storm forces schools to close, in photos", "In pictures: School closures", "Photo gallery — Storm",
                      "Photos: Storm", "School closures (in pictures)", "Storm [Photos]"):
            gallery = dict(base, title=title, url="https://example.org/gallery")
            self.assertIs(best_report([gallery]), gallery)
            self.assertIs(best_report([gallery, report]), report)
        self.assertEqual(headline_kind(dict(base, title="Investigators find discrepancies in photos from port")), 0)
