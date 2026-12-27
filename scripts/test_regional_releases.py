"""Offline regression samples for the regional issuer listings."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import regional_releases as regional


@pytest.mark.parametrize("key,slug", [("ir", "3404387/Iran-maintains-gas-supply"),
                                      ("ly", "monetary-policy-committee/"), ("ye", "statistical-yearbook/")])
def test_rss_requires_trusted_document_and_publication_zone(key, slug):
    url = regional.SOURCES[key][3] + slug
    text = (f"<rss><channel><item><title>Iran maintains gas supply</title><link>{url}</link>"
            "<pubDate>Sun, 27 Dec 2026 09:02:03 +0300</pubDate></item></channel></rss>")
    assert regional.parse(key, text.encode()) == [("Iran maintains gas supply", url, "2026-12-27T06:02:03Z", "")]
    assert not regional.parse(key, text.replace(" +0300", "").encode())
    assert not regional.parse(key, text.replace("https://", "https://example.org/").encode())
    if key == "ir":
        assert not regional.parse(key, text.replace("Iran maintains gas supply", "Iran oil minister extends greetings").encode())
    with pytest.raises(ValueError):
        regional.parse(key, b"<!DOCTYPE rss>" + text.encode())


def test_syria_requires_publication_date_and_attached_bulletin():
    pdf = "a" * 64 + ".pdf"
    table = ('<table class="data" id="list-fx"><caption>Official Bulletin of Exchange Rates in New and Old Syrian Pounds'
             '</caption><thead><tr><th>Publication date</th></tr></thead><tbody>'
             '<tr data-date="2026-12-27"><td class="num">2026-12-27</td><td class="num">138.50</td>'
             f'<td class="num">137.50</td><td><a class="filelink" href="/media/n/{pdf}">View file</a>'
             '</td></tr></tbody></table>')
    title, url, stamp, summary = regional.parse("sy", table.encode())[0]
    assert stamp == "2026-12-27" and url == "https://cb.gov.sy/media/n/" + pdf
    assert not summary and "138.50" not in title and not regional.actionable("sy", {"title": title})
    for bad in (table.replace("27", "26", 1), table.replace(pdf, "invalid.pdf"), table.replace("Publication", "Effective")):
        assert not regional.parse("sy", bad.encode())


def test_iraq_translation_applies_only_to_exact_auction_notice():
    title = "نتائج مزاد شهادات الايداع الاسلامية"
    card = (f'<div class="news-list-item"><h2><a href="https://cbi.iq/news/view/3422" title="{title}">{title}</a></h2>'
            '<div class="date">December 07, 2026</div></div>')
    translated, url, day, original = regional.parse("iq", card.encode())[0]
    assert "Auction results" in translated and day == "2026-12-07" and original == title
    assert not regional.actionable("iq", dict(title=translated, url=url))
    assert not regional.parse("iq", card.replace(title, title + " تعديل").encode())


def test_oman_requires_matching_issuance_title_and_slug():
    slug = "oman-launches-82nd-issue-of-government-development-bonds"
    title = "Oman Launches 82nd Issue of Government Development Bonds"
    card = (f'''<div class="service-box" onclick="location.href='/en/{slug}';">'''
            f'<img class="img-fluid" alt="{title}" title="{title}" /><h3>Tuesday <span>17/03/2026</span> </h3>'
            f'<a href="/en/{slug}" class="service-btn">Read more</a></div>')
    headline, url, day, _ = regional.parse("om", card.encode())[0]
    assert headline == title and day == "2026-03-17"
    assert regional.actionable("om", dict(title=title, url=url)) == "credit"
    assert not regional.actionable("om", dict(title=title, url=url.replace("82nd", "83rd")))
    assert not regional.parse("om", card.replace(slug, "other", 1).encode())


def test_qatar_uses_card_publication_not_date_in_the_title():
    card = dict(title="Qatar Budget 2027", publishedOn="20261204T210000Z", url={"url": "/en/News/budget"})
    text = '<script id="__NEXT_DATA__" type="application/json">' + json.dumps({"items": [card]}) + '</script>'
    assert regional.parse("qa", text.encode())[0][2] == "2026-12-04T21:00:00Z"
    assert not regional.parse("qa", text.replace("/en/News/", "//example.com/").encode())


def test_sudan_requires_consistent_visible_and_structured_dates():
    text = ('<div class="title"><a href="/en/news/monetary-policy">Monetary Policy</a></div>'
            '<div class="date"><span content="2026-09-07T00:00:00+03:00">07/09/2026</span></div>')
    assert regional.parse("sd", text.encode())[0][2] == "2026-09-07"
    assert not regional.parse("sd", text.replace("07/09", "06/09").encode())
