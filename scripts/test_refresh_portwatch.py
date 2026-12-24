from datetime import datetime, timedelta, timezone
import json
import unittest

from refresh_portwatch import (BAB_URL, CROSSINGS_DAY_URL, CROSSINGS_URL, OIL_URL, ROUTES, USUAL_URL, bab_crossings, crossings,
                               crossings_note, oil_out, refresh, share_of_usual, usual, weekly)

NOW = datetime(2026, 12, 16, tzinfo=timezone.utc)


def sample():
    return {"features": [
        {"attributes": {"portid": key, "portname": name, "n_total": i,
                        "date": (NOW.date()-timedelta(days=i)).isoformat()}}
        for key, name in ROUTES.items() for i in range(1, 17)]}


class PortWatch(unittest.TestCase):
    @staticmethod
    def tracker(skip=None, **day):
        daily = [{"day": (NOW.date()-timedelta(days=i)).isoformat(), "direction": way, "count": n}
                 for i in range(0, 17) if i != skip for way, n in (("inbound", 10), ("outbound", 5), ("in_strait", 90))]
        return daily, {"period_hours": 24, "last_poll": (NOW-timedelta(minutes=20)).isoformat(), "inbound": 13,
                       "outbound": 17, "total_crossings": 30, **day}

    def test_wider_count_uses_full_days_and_only_crossings(self):
        result = crossings(*self.tracker(), NOW)
        self.assertEqual((result["through"], result["current"], result["prior"]), ("2026-12-15", 105, 105))
        self.assertEqual(result["day"]["total"], 30)
        self.assertNotIn("day", crossings(*self.tracker(last_poll=(NOW-timedelta(hours=9)).isoformat()), NOW))
        self.assertNotIn("day", crossings(*self.tracker(total_crossings=300), NOW))   # does not add up
        with self.assertRaises(ValueError):
            crossings(*self.tracker(skip=4), NOW)

    def test_the_two_counts_fail_separately(self):
        daily, summary = self.tracker()
        wide = {CROSSINGS_URL: json.dumps(daily), CROSSINGS_DAY_URL: json.dumps(summary)}
        good = refresh({}, NOW, lambda url: wide.get(url) or json.dumps(sample()))
        self.assertEqual((good["ok"], good["crossings"]["current"]), (True, 105))
        only_portwatch = refresh(good, NOW + timedelta(hours=1), lambda url: "<html>" if url in wide else json.dumps(sample()))
        self.assertTrue(only_portwatch["ok"])
        self.assertEqual(only_portwatch["crossings"], good["crossings"])
        only_tracker = refresh({}, NOW, lambda url: wide.get(url, "{}"))
        self.assertEqual((only_tracker["ok"], only_tracker["crossings"]["current"]), (False, 105))

    @staticmethod
    def oil(skip=(), **change):
        return {"days": [{"day": (NOW.date()-timedelta(days=i)).isoformat(), "total_barrels": 1_400_000, "crude": {"barrels": 0, "ships": 1},
                          "petrochem": {"barrels": 0, "ships": 2}, **change} for i in range(0, 17) if i not in skip]}

    @staticmethod
    def bab(skip=None):
        return {"days": [{"day": (NOW.date()-timedelta(days=i)).isoformat(), "northbound": 20, "southbound": 30}
                         for i in range(0, 17) if i != skip]}

    def test_oil_estimate_tells_a_day_without_a_tanker_from_an_outage(self):
        watched = {NOW.date()-timedelta(days=i) for i in range(17)}
        self.assertEqual(oil_out(self.oil(), NOW, watched), {"through": "2026-12-15", "current": 1_400_000, "tankers": 21})
        quiet = oil_out(self.oil(skip=(1, 4)), NOW, watched)   # other ships were counted on those days
        self.assertEqual((quiet["current"], quiet["tankers"]), (1_000_000, 15))
        with self.assertRaises(ValueError):   # nothing at all was counted four days ago: the tracker was down
            oil_out(self.oil(skip=(1, 4)), NOW, watched - {NOW.date()-timedelta(days=4)})
        for bad in (self.oil(total_barrels=-1), self.oil(total_barrels=None), {"days": []}):
            with self.assertRaises((ValueError, TypeError)):
                oil_out(bad, NOW, watched)

    def test_bab_count_needs_all_seven_days(self):
        self.assertEqual(bab_crossings(self.bab(), NOW), {"through": "2026-12-15", "current": 350})
        with self.assertRaises(KeyError):
            bab_crossings(self.bab(skip=4), NOW)

    def test_oil_and_bab_fail_alone_and_keep_their_own_date(self):
        pages = {OIL_URL: json.dumps(self.oil()), BAB_URL: json.dumps(self.bab())}
        good = refresh({}, NOW, lambda url: pages.get(url) or json.dumps(sample()))
        self.assertEqual((good["ok"], good["oilOut"]["tankers"], good["babCrossings"]["current"]), (True, 21, 350))
        later = refresh(good, NOW + timedelta(days=1), lambda url: "<html>" if url == OIL_URL else pages.get(url) or json.dumps(sample()))
        self.assertEqual((later["ok"], later["oilOut"]), (True, good["oilOut"]))

    def test_an_old_wider_count_is_not_quoted(self):
        data = {"crossings": crossings(*self.tracker(), NOW)}
        self.assertIn("found 105 crossings in the week to 15 Dec", crossings_note(data, NOW))
        self.assertEqual(crossings_note(data, NOW + timedelta(days=6)), "")
        self.assertEqual(crossings_note({}, NOW), "")

    def test_same_window(self):
        payload = sample()
        payload["features"][0]["attributes"]["n_total"] = None
        result = weekly(payload, NOW.date())
        self.assertEqual(result["through"], "2026-12-14")
        for row in result["rows"]:
            self.assertEqual(row["current"], 35)
            self.assertEqual(row["prior"], 84)

    def test_zero_is_observed(self):
        payload = sample()
        payload["features"][0]["attributes"]["n_total"] = 0
        self.assertEqual(weekly(payload, NOW.date())["rows"][0]["current"], 27)

    def test_reject_duplicate_or_partial(self):
        payload = sample()
        payload["features"].append(payload["features"][0])
        with self.assertRaises(ValueError):
            weekly(payload, NOW.date())
        payload = sample()
        del payload["features"][6]
        with self.assertRaises(ValueError):
            weekly(payload, NOW.date())

    def test_reference_year_keeps_a_disrupted_strait_from_reading_as_normal(self):
        def year(days=365, keys=ROUTES):
            return {"features": [{"attributes": {"portid": key, "ships": 36500, "days": days}} for key in keys]}

        def fetch(payload):
            return lambda url: json.dumps(payload if url == USUAL_URL else sample())

        result = refresh({}, NOW, fetch(year()))
        self.assertEqual(result["ok"], True)
        self.assertEqual({row["name"]: (row["usual"], row["usualYear"]) for row in result["rows"]},
                         {"Strait of Hormuz": (700, 2025), "Bab el-Mandeb Strait": (700, 2023), "Suez Canal": (700, 2023)})
        for bad in (year(days=200), year(keys=["chokepoint6"]), {"error": {}}):
            with self.assertRaises((ValueError, KeyError)):
                usual(bad)
            # The weekly counts still publish, with the averages already held or with none.
            kept = refresh(result, NOW, fetch(bad))
            self.assertEqual((kept["ok"], kept["rows"]), (True, result["rows"]))
            bare = refresh({}, NOW, fetch(bad))
            self.assertTrue(bare["ok"])
            self.assertFalse(any("usual" in row for row in bare["rows"]))
        self.assertEqual(share_of_usual({"current": 26, "usual": 599, "usualYear": 2025}), "4% of 2025 average")
        self.assertEqual(share_of_usual({"current": 1, "usual": 599, "usualYear": 2025}), "under 1% of 2025 average")
        self.assertEqual(share_of_usual({"current": 26}), "")

    def test_preserve_prior(self):
        previous = weekly(sample(), NOW.date())
        for data in ({}, {"features": []}, {"features": sample()["features"][1:]}):
            result = refresh(previous, NOW, lambda _:json.dumps(data))
            self.assertFalse(result["ok"])
            self.assertEqual(result["through"], previous["through"])
            self.assertEqual(result["rows"], previous["rows"])
