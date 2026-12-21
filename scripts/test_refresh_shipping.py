import unittest
from datetime import date
from unittest.mock import patch

import refresh_shipping as shipping

TODAY = date(2026, 12, 21)
REPORT = """<h4>Our detailed assessment for Thursday, 17 Dec 2026</h4>
<li>The Drewry World Container Index (WCI) rose 6% to $4,609 per 40ft container.</li>
<li>Rates from Shanghai to Rotterdam and Shanghai to Genoa rose 15% to $4,869 and
$6,670 per 40ft container, respectively.</li>"""


class ShippingTest(unittest.TestCase):
    def test_routes_and_prewar_change(self):
        with patch.object(shipping, "fetch", return_value=REPORT.encode()):
            rows = shipping.collect([], TODAY)
        assert [(r["id"], r["price"], r["changePct"]) for r in rows] == [
            ("genoa", 6670, 136.0), ("rotterdam", 4869, 132.5), ("global", 4609, 142.7)]
        assert all(r["baseDate"] == "2026-02-26" and r["asOf"] == "2026-12-17" for r in rows)

    def test_reversed_route_order(self):
        page = REPORT.split("Rates")[0] + (
            "Shanghai–Genoa rose to $5,577 per 40ft container, "
            "while rates from Shanghai to Rotterdam rose to $3,994 per 40ft container.")
        assert shipping.parse(page, TODAY)[1] == {"genoa": 5577, "rotterdam": 3994, "global": 4609}

    def test_incomplete_or_invalid_report_retains_dated_price(self):
        for page in [
            REPORT.replace("$4,869", "unavailable"),
            REPORT.replace("17 Dec", "31 Dec"),
            REPORT.replace("17 Dec", "1 Dec"),
            REPORT.replace("40ft", "20ft"),
            REPORT.replace("Rotterdam", "Genoa"),
        ]:
            prior = {"asOf": "2026-12-10", "price": 4244, "status": "ok"}
            with patch.object(shipping, "fetch", return_value=page.encode()):
                assert shipping.collect([prior], TODAY) == [{**prior, "status": "retained"}]
