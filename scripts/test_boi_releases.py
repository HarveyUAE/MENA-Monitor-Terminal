import unittest

from boi_releases import ORIGIN, parse_boi

PATH = "/en/communication-and-publications/press-releases/22-12-2026a/"


def card(path=PATH, date="21/12/2026", title="Reserves &amp; liquidity", visible=None):
    return (f'<a href="{path}" title="{title}"><div class="publicationBlock pressReleasesBlock">'
            f'<div class="date">{date}</div><div class="spoiler ps-5">{visible or title}</div>'
            '</div></a>').encode()


class TestBankOfIsrael(unittest.TestCase):
    def test_card_date_not_path_date_and_no_invented_summary(self):
        second = PATH.replace("22-12-2026a", "exchange-reserves-november")
        self.assertEqual(parse_boi(card() + card(ORIGIN + second, "07/12/2026",
                                               "Bank &#x201C;update&#x201D;")), [
            ("Reserves & liquidity", ORIGIN + PATH, "2026-12-21", ""),
            ("Bank “update”", ORIGIN + second, "2026-12-07", ""),
        ])

    def test_dates_and_headlines_cannot_bleed_between_cards(self):
        for date in ("", "29/02/2026", "31/04/2026", "11/30/2026", "21/12/26", "21/12/2026 08:00"):
            self.assertEqual(parse_boi(card(date=date) + b'<div class="date">21/12/2026</div>'), [])
        self.assertEqual(parse_boi(card(visible="Other headline")), [])
        self.assertEqual(parse_boi(card().replace(b'</a>', b'<div class="date">22/12/2026</div></a>')), [])
        self.assertEqual(parse_boi(card().replace(b'</a>', b'')), [])
        self.assertEqual(parse_boi(card(date="") + card()), parse_boi(card()))

    def test_only_canonical_release_paths(self):
        for path in ("https://untrusted.test"+PATH, "//www.boi.org.il"+PATH, ORIGIN+".test"+PATH,
                     PATH+"?url=x", PATH+"../", PATH+"%2F", "/en/archive/", "javascript:alert(1)"):
            self.assertEqual(parse_boi(card(path)), [])

    def test_duplicate_urls_are_not_extra_support(self):
        self.assertEqual(len(parse_boi(card()+card(ORIGIN+PATH))), 1)
        self.assertEqual(parse_boi(card()+card(date="22/12/2026")+card()), [])
