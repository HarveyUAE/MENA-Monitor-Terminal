import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from boi_detail import extract

TITLE = "Foreign Exchange Reserves at the Bank of Israel, November 2026"
DATE = "2026-12-07"
QUOTE = ("Israel’s foreign exchange reserves at the end of November 2026 stood at $234,711 million, "
         "a decrease of $3,062 million from their level at the end of the previous month.")
PAGE = f"""<article id="printArea"><div class="articleHeader"><h2>{TITLE}</h2>
<div class="h3">{QUOTE.replace('’', '&#x2019;')} The level of the reserves relative to GDP was 32.1 percent.</div>
<div class="articleDetails d-flex align-center"><div class="detailsRight">
<span class="author"></span><span>07/12/2026</span></div></div></div>
<div class="articleBody"><p>{QUOTE} Additional details.</p></div></article>""".encode()


def test_fx_quote_matches_the_previous_month_including_year_rollover():
    assert extract(TITLE, DATE, PAGE) == QUOTE
    january = PAGE.replace(b"November", b"December").replace(b"07/12/2026", b"07/01/2027")
    assert extract(TITLE.replace("November", "December"), "2027-01-07", january) == QUOTE.replace("November", "December")


def test_ignore_wrong_release_conflicts_and_incomplete_html():
    assert not extract("The Expected Rate of Inflation Derived from Various Sources", DATE, PAGE)
    assert not extract(TITLE, "2026-12-08", PAGE)
    assert not extract(TITLE, "2026-11-07", PAGE.replace(b"07/12/", b"07/11/"))
    for page in (PAGE.replace(b"234,711", b"237,773", 1), PAGE.replace(b"million", b"billion"),
                 PAGE.replace(b"November", b"October", 1), PAGE.replace(b"articleBody", b"footer"),
                 PAGE.replace(b"printArea", b"related"), PAGE + PAGE, PAGE[:-10], b"\xff"):
        assert not extract(TITLE, DATE, page)
