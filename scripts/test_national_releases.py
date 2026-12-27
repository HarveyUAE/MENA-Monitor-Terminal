"""Offline regression tests based on the issuer's English listing formats."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from national_releases import DOS, SOURCES, actionable, parse


def row(key, body):
    (title, url, published, note), = parse(key, body.encode())
    return dict(title=title, url=url, publishedAt=published, summary=note)


def test_jordan_official_statistics_bind_measure_to_series_and_period():
    source = f"""<rss><channel><item><title>Unemployment Rate for the Total Population Decreased to 16.0% in Q3 2026</title>
        <link>{DOS}unemp_122026/</link><pubDate>Mon, 21 Dec 2026 12:18:40 +0000</pubDate></item></channel></rss>"""
    r = row("jo-dos", source)
    assert actionable("jo-dos", r) == "macro"
    assert r["publishedAt"] == "2026-12-21T12:18:40Z"
    assert not actionable("jo-dos", dict(r, title=r["title"].replace("Q3", "Q4")))
    assert not actionable("jo-dos", dict(r, url=DOS + "extr_122026/"))
    assert not parse("jo-dos", source.replace(".jo/", ".jo.example/").encode())
    assert not parse("jo-dos", source.replace("<item>", "<item><title>Duplicate</title>").encode())
    with pytest.raises(ValueError):
        parse("jo-dos", b"<!DOCTYPE rss>" + source.encode())
    exports = dict(r, title="Total Exports Increased by 10.8% During the First Nine Months of 2026.",
                   url=DOS + "extr_122026/")
    assert actionable("jo-dos", exports) == "macro"


def test_cbj_action_requires_matching_issuer_slug_and_single_card():
    title = "The Open Market Operations Committee decides to raise interest rates on all monetary policy instruments by 25 basis points"
    source = f"""<div class="card-body"><div></div><p class="newsdate SecondaryTxtColor">2026/12/14 </p>
       <p class="card-title">{title}</p>
       <a class="readmore" href="/EN/newsdetails/{title.replace(' ', '_')}">Read More</a></div>"""
    r = row("jo-cbj", source)
    assert actionable("jo-cbj", r) == "macro"
    assert not actionable("jo-cbj", dict(r, title=title.replace("raise", "lower")))
    assert not parse("jo-cbj", source.replace("2026/12/14", "2026/11/31").encode())
    assert not parse("jo-cbj", source.replace("<a ", '</div><div class="card-body"><a ').encode())


def test_tunisia_gdp_requires_exact_reference_period_and_units():
    source = """<div class="press"><div class="first"><span class="date">15-11-2026</span></div>
      <div class="titre"><a href="/en/publication/gross-domestic-product-gdp-third-quarter-2026">Gross Domestic Product (GDP), third quarter 2026</a></div>
      <div class="body">The Real Gross Domestic Product GDP, seasonally adjusted, increased at an annual rate of 1,9% during the third quarter of the year 2026.</div></div>"""
    r = row("tn-ins", source)
    assert actionable("tn-ins", r) == "macro"
    assert not actionable("tn-ins", dict(r, summary=r["summary"].replace("third", "first")))
    assert not actionable("tn-ins", dict(r, summary=r["summary"].replace("%", "")))


@pytest.mark.parametrize("key,body", [
    ("ma-bam", """<div class="item-block-vis-desc"><h5>Bank Al-Maghrib's Board Meeting</h5>
    <span class="date-pos">Published : 15/12/2026</span>
    <a class="link" href="/en/Press-releases/Bank-al-maghrib-board-meeting/2026/board">Read more</a></div>"""),
    ("eg-mof", """<article><time dateTime="2026-12-15">15 December 2026</time>
    <h3 class="news-card-title text">Public Spending Efficiency</h3>
    <a class="link" href="/en/media/press-releases/news-116">Read more</a></article>"""),
    ("dz-energy", """<div class="hero-item fl-wrap"><h2><a href="https://www.energy.gov.dz/en/3582/news">Energy cooperation</a></h2>
    <span class="post-date"><i></i> 15 décembre 2026 </span></div>"""),
])
def test_research_only_issuers(key, body):
    record = row(key, body)
    assert record["url"].startswith(SOURCES[key][3])
    assert record["publishedAt"] == "2026-12-15"
    assert not actionable(key, record)
    assert not parse(key, body.replace('href="', 'href="https://example.org').encode())
