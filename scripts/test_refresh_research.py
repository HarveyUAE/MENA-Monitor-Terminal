"""Tests for publication attribution, source adapters and retained results."""
import unittest
from datetime import datetime, timezone

from refresh_research import (
    PUBLISHERS, collect_publisher, date_stamp, html_records, publication, rss_records,
)


NOW = datetime(2026, 11, 30, 7, tzinfo=timezone.utc)
FOREIGN_AFFAIRS, CFR, MEI, DOHA, CHATHAM, RUSI, CARNEGIE, *_ = PUBLISHERS


class ResearchPublications(unittest.TestCase):
    def test_advocacy_outlets_are_labelled_and_analysis_stays_the_default(self):
        statecraft = next(p for p in PUBLISHERS if p.name == "Responsible Statecraft")
        row = ("Gaza force", "https://responsiblestatecraft.org/gaza-force/", "2026-11-29", "Analysis", "")
        self.assertEqual(publication(statecraft, row)["label"], "advocacy")
        self.assertEqual(publication(MEI, ("Iraq oil", "https://mei.edu/iraq-oil", "2026-11-29", "Analysis", ""))["label"], "analysis")

    def test_verified_english_rss_publisher_keeps_its_first_party_link(self):
        publisher = next(p for p in PUBLISHERS if p.name == "World Politics Review")
        payload = b"""<rss><channel><item>
        <title>Washington Needs a New Map of the Middle East</title>
        <link>https://www.worldpoliticsreview.com/west-asia-new-map-middle-east/?utm_source=rss</link>
        <pubDate>Sun, 29 Nov 2026 13:05:00 +0000</pubDate>
        </item></channel></rss>"""
        state, rows = collect_publisher(publisher, [], {}, NOW, lambda _url: payload)
        self.assertEqual(state["status"], "checked")
        self.assertEqual(rows[0]["org"], "World Politics Review")
        self.assertEqual(rows[0]["url"], "https://www.worldpoliticsreview.com/west-asia-new-map-middle-east/")

    def test_foreign_affairs_filters_the_global_feed_and_preserves_first_party_link(self):
        payload = b"""<rss><channel>
        <item><title>The Iran Deal &amp; Oil</title>
        <link>https://www.foreignaffairs.com/iran/the-deal?utm_source=rss</link>
        <pubDate>Tue, 24 Nov 2026 04:00:00 -0500</pubDate><description>Do not republish this</description></item>
        <item><title>Japan and the Philippines</title><link>https://www.foreignaffairs.com/asia/japan</link>
        <pubDate>Tue, 24 Nov 2026 04:00:00 -0500</pubDate></item>
        </channel></rss>"""
        state, rows = collect_publisher(FOREIGN_AFFAIRS, [], {}, NOW, lambda _url: payload)
        self.assertEqual(state["status"], "checked")
        self.assertEqual(state["count"], 1)
        row = rows[0]
        self.assertEqual(row["url"], "https://www.foreignaffairs.com/iran/the-deal")
        self.assertEqual(row["title"], "The Iran Deal & Oil")
        self.assertEqual(row["publishedAt"], "2026-11-24T09:00:00Z")
        self.assertIn("Energy and shipping", row["topics"])
        self.assertEqual(row["summary"], "")

    def test_cfr_filters_events_and_offtopic_recommendations(self):
        payload = b"""<main>
        <article><h3><a href="/articles/gulf-trade">Gulf trade patterns</a></h3><time datetime="2026-11-05T15:00:00Z"></time></article>
        <article><h3><a href="/articles/china-rates">Trade in China</a></h3><time datetime="2026-11-05T15:00:00Z"></time></article>
        <article><h3><a href="/event/gulf">Gulf trade roundtable</a></h3><time datetime="2026-11-05T15:00:00Z"></time></article>
        </main>"""
        rows = list(html_records(payload, "cfr"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(publication(CFR, rows[0])["title"], "Gulf trade patterns")

    def test_regional_publisher_cards_handle_date_only_and_real_labels(self):
        mei = b"""<main><article data-pattern="article-card"><a class="overlink" href="/publication/a/"></a>
          <h3>Politics in Sudan</h3><span class="tag__text">Policy Memo</span>
          <p class="meta-list__item--date">November 25, 2026</p><p class="meta-list__item--byline">Analyst A</p>
          </article></main>"""
        doha = b"""<div class="post-type-item"><a class="learn-more" href="/publication/b/"></a>
          <span class="author">Advancing Sudan peace talks</span><span class="date">November 26, 2026</span>
          <span class="category">Issue Brief</span></div>"""
        chatham = b"""<main><article class="teaser--default"><a class="teaser__link" href="/2026/11/c"></a>
          <h3>Iraq energy investments</h3><p class="c-label">Research paper</p>
          <time datetime="2026-11-24T12:00:00Z">24 November 2026</time></article></main>"""
        for publisher, payload, kind in ((MEI, mei, "Policy Memo"), (DOHA, doha, "Issue Brief"), (CHATHAM, chatham, "Research paper")):
            with self.subTest(publisher=publisher.name):
                state, rows = collect_publisher(publisher, [], {}, NOW, lambda _url: payload)
                self.assertEqual(state["count"], 1)
                self.assertEqual(rows[0]["kind"], kind)
                if publisher != CHATHAM:
                    self.assertNotIn("publishedAt", rows[0])
        self.assertEqual(date_stamp("not the date"), ("", ""))

    def test_metadata_rejects_external_hosts_and_bad_dates(self):
        self.assertIsNone(publication(MEI, ("Iran", "https://elsewhere.test/article", "2026-11-05", "Analysis", "")))
        self.assertIsNone(publication(MEI, ("Iran", "https://mei.edu/article", "2026-11-40", "Analysis", "")))

    def test_source_failure_keeps_old_check_and_expires_noncurrent_articles(self):
        def failed(_url):
            raise OSError("network unavailable")

        recent = {"url": "https://www.cfr.org/articles/iran", "date": "2026-11-10", "title": "Iran", "org": CFR.name}
        old = {**recent, "url": "https://www.cfr.org/articles/gulf", "date": "2026-01-10"}
        future = {**recent, "url": "https://www.cfr.org/articles/suez", "date": "2026-12-10"}
        previous = {"lastSuccessfulCheck": "2026-11-29T05:00:00Z"}
        state, rows = collect_publisher(CFR, [old, recent, future], previous, NOW, failed)
        self.assertEqual(rows, [recent])
        self.assertEqual(state["status"], "retained")
        self.assertEqual(state["lastSuccessfulCheck"], previous["lastSuccessfulCheck"])

    def test_directory_institutions_are_explicitly_distinguished(self):
        state, rows = collect_publisher(CARNEGIE, [], {}, NOW)
        self.assertEqual(state["status"], "directory")
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
