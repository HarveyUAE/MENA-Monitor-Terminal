import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from aramco_releases import parse_aramco

PATH = "/en/news-media/news/2026/aramco-quarterly-results"
URL = "https://www.aramco.com" + PATH
STAMP = "2026-11-25T06:42:00Z"


def listing(**changes):
    article = dict(articleType="News", url=PATH, title="Aramco   results", teaser="A summary",
                   publishDate=STAMP, attributePublishDate=STAMP[:10])
    header = {"placeholders": {"page-header-featured": [{"customData": {"featuredArticle": article | changes}}]}}
    data = {"sitecore": {"context": {"language": "en", "itemPath": "/news-media/news"},
                         "route": {"placeholders": {"page-top": [header]}}, "related": [article]}}
    return ('<script type="application/json" id="__JSS_STATE__">' + json.dumps(data) + '</script>').encode()


def test_aramco_only_the_listing_featured_release():
    expected = [("Aramco results", URL, STAMP, "A summary")]
    assert parse_aramco(listing()) == parse_aramco(listing(url=URL)) == expected
    assert not parse_aramco(listing() + listing())
    assert not parse_aramco(listing()[:-9])
    assert not parse_aramco(listing().replace(b"application/json", b"text/javascript"))


def test_aramco_rejects_mismatches_without_falling_back_to_related_items():
    for path in ("https://untrusted.example"+PATH, "//www.aramco.com"+PATH, URL+"?target=1", URL+"/../",
                 URL+"#external", URL.replace("2026", "2025"), PATH.replace("/news/", "/about/")):
        assert not parse_aramco(listing(url=path))
    for patch in (dict(title=" "), dict(articleType="Blog"), dict(publishDate="2026-02-30T06:42:00Z"),
                  dict(attributePublishDate="2026-11-24"), dict(publishDate=None), dict(teaser=2)):
        assert not parse_aramco(listing(**patch))
