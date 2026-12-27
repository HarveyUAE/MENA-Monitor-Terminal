import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gulf_releases import parse_cbk, parse_ndmc


SA = "https://www.ndmc.gov.sa/en/w/issuance-usd-3.25-billion"
KW = "/en/cbk-news/announcements-and-press-releases/press-releases/2026/12/202612091900-discount-rate"


def ndmc(path=SA, day="15/12/2026", title="Sukuk &amp; debt"):
    return (f'<div class="news-card mof-card"><div class="card-content">'
            f'<h3 class="card-title">{title}</h3><div class="card-tag"><span>{day}</span></div>'
            f'</div><div class="card-action"><a href="{path}">Read more</a></div></div>').encode()


def cbk(path=KW, day="09.12.26", title="CBK raises the discount rate"):
    return (f'<div class="media-body"><p class="media-meta"><span class="date">{day}</span></p>'
            f'<h4><a id="news-title-123" class="title-link" href="{path}">{title}</a></h4>'
            f'<p>Increase to <strong>4.00%</strong> effective December 10.</p>'
            f'<a class="btn btn-more" href="{path}">More</a></div>').encode()


def test_visible_issue_day_not_effective_date_or_month():
    assert parse_ndmc(ndmc()) == [("Sukuk & debt", SA, "2026-12-15", "")]
    assert parse_cbk(cbk()) == [("CBK raises the discount rate", "https://www.cbk.gov.kw"+KW,
                                "2026-12-09", "Increase to 4.00% effective December 10.")]


def test_kuwait_date_must_match_full_timestamp_and_directory():
    for path in (KW.replace("/12/", "/11/"), KW.replace("/2026/", "/2025/"),
                 KW.replace("1900", "2520"), KW.replace("1209", "1232")):
        assert not parse_cbk(cbk(path))
    assert not parse_cbk(cbk(day="10.12.26"))
    assert not parse_cbk(cbk().replace(b'btn-more" href="', b'btn-more" href="/other'))


def test_offsite_ambiguous_malformed_or_incomplete_cards_are_excluded():
    for parser, card, link in ((parse_cbk, cbk, KW), (parse_ndmc, ndmc, SA)):
        for path in (link+"?next=1", link+"/../other", link+"#url", link+"%2F", link+"/other",
                     "https://evil.example"+link, "javascript:void(0)", "//www.cbk.gov.kw"+link):
            assert not parser(card(path))
        assert not parser(card()[:-6])
        assert not parser(card().replace(b'href="', b'href="bad" href="'))
        assert not parser(card(day="29/02/2026"))
        assert not parser(card(day="") + b'<span class="date">09.12.26</span>')
        assert not parser(card(title=""))
        assert not parser(card()+card(title="Conflicting headline")+card())
        assert parser(card()[:-6]+card()) == parser(card()+card()) == parser(card())


def test_recurring_titles_on_distinct_dates_survive():
    rows = parse_cbk(cbk() + cbk(KW.replace("1209", "1208"), "08.12.26"))
    assert [row[2] for row in rows] == ["2026-12-09", "2026-12-08"]
