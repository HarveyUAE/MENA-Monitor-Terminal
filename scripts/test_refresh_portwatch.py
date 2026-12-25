from datetime import datetime, timedelta, timezone
import json
import unittest

from refresh_portwatch import (BAB_URL, CROSSINGS_DAY_URL, CROSSINGS_URL, FUJAIRAH_URL, LOADINGS_SHOWN, OIL_URL, PORTS, PORTS_URL,
                               PORTS_USUAL_URL, ROUTES, USUAL_URL,
                               bab_crossings, crossings, crossings_note, dry_cargo, estimates, fujairah, gas_out, oil_out, port_calls, port_usual, refresh,
                               share_of_usual, usual, weekly)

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

    WATCHED = {NOW.date()-timedelta(days=i) for i in range(17)}

    @staticmethod
    def port(**change):
        ago = lambda i: (NOW-timedelta(days=i)).isoformat()
        call = lambda i, **c: {"name": f"SHIP {i}", "flag": "LR", "status": "counted", "barrels": 1_000_000, "left": ago(i), "destination": "KRUSN", **c}
        return {"generated": (NOW-timedelta(minutes=15)).isoformat(), "prewar_bbl_per_day": 1_200_000,
                "days": [{"day": ago(i)[:10], "barrels": 7_000_000, "calls": 4} for i in (0, 2, 9, 10)],
                "calls": [call(i) for i in range(1, 12)] + [call(1, status="port_midsize"), call(1, left=None),
                                                            call(0.5, name="<b>X\u202e</b>", destination="<img src=x>")],
                "sts": {"exports": [{"day": ago(3)[:10], "barrels": 700_000, "transfers": 1}]}, **change}

    def test_fujairah_counts_whole_weeks_and_lists_only_counted_tankers(self):
        out = fujairah(self.port(), NOW, self.WATCHED)
        self.assertEqual((out["through"], out["current"], out["loadings"], out["prior"], out["priorLoadings"], out["usual"]),
                         ("2026-12-15", 1_000_000, 4, 2_000_000, 8, 1_200_000))   # today's loading is not in a full week
        self.assertEqual(out["atSea"], {"current": 100_000, "transfers": 1})
        self.assertEqual(len(out["ships"]), LOADINGS_SHOWN)
        self.assertEqual((out["ships"][0]["name"], out["ships"][0]["to"]), ("b X /b", "img src x"))   # a ship's own text is cleaned
        self.assertNotIn("atSea", fujairah(self.port(sts={}), NOW, self.WATCHED))
        for bad in (self.port(generated=(NOW-timedelta(hours=7)).isoformat()), self.port(days=[{"day": "2026-12-14", "barrels": -1, "calls": 1}])):
            with self.assertRaises(ValueError):
                fujairah(bad, NOW, self.WATCHED)
        with self.assertRaises(ValueError):   # the tracker saw nothing at all that day, so its silence is not a quiet port
            fujairah(self.port(), NOW, self.WATCHED - {NOW.date()-timedelta(days=5)})

    def test_gas_and_dry_cargo_sum_seven_full_days(self):
        day = lambda i: (NOW.date()-timedelta(days=i)).isoformat()
        self.assertEqual(gas_out({"days": [{"day": day(2), "tons": 50_000, "ships": 1}, {"day": day(8), "tons": 9, "ships": 1}]}, NOW, self.WATCHED),
                         {"through": "2026-12-15", "current": 50_000, "ships": 1})
        self.assertEqual(gas_out({"days": []}, NOW, self.WATCHED)["current"], 0)
        cargo = {"days": [{"day": day(i), "ships": 10, "in_tons": 5, "out_tons": 6, "tons": 11} for i in range(8)]}
        self.assertEqual(dry_cargo(cargo, NOW, self.WATCHED), {"through": "2026-12-15", "current": 70, "tonsIn": 35, "tonsOut": 42})

    def test_estimates_are_marked_dated_and_dropped_when_old(self):
        pages = {OIL_URL: json.dumps(self.oil()), BAB_URL: json.dumps(self.bab()), FUJAIRAH_URL: json.dumps(self.port()),
                 CROSSINGS_URL: json.dumps(self.tracker()[0]), CROSSINGS_DAY_URL: json.dumps(self.tracker()[1])}
        data = refresh({}, NOW, lambda url: pages.get(url) or json.dumps(sample()))
        self.assertNotIn("gasOut", data)
        found = estimates(data, NOW)
        rows = [row for group in found.values() for row in group]
        self.assertEqual({key: len(group) for key, group in found.items()}, {"hormuz": 3, "gulf": 1, "redsea": 3})
        self.assertTrue(all(row["label"] == "estimate" and row["publishedAt"] == "2026-12-15T23:59:59+00:00" for row in rows))
        self.assertIn("1.0 million barrels a day on 4 tankers in the week to 15 Dec, against 2.0 million barrels a day on 8 the week before", found["gulf"][0]["title"])
        self.assertIn("Never set it against total exports", found["hormuz"][2]["note"])
        self.assertEqual(sum(map(len, estimates(data, NOW + timedelta(days=5)).values())), 3)   # PortWatch alone runs a week late
        self.assertEqual(sum(map(len, estimates(data, NOW + timedelta(days=30)).values())), 0)
        # One malformed figure is left out alone.
        for change in ({"fujairah": {**data["fujairah"], "loadings": None}}, {"oilOut": {"through": "2026-12-15", "current": 5}},
                       {"crossings": {"through": "2026-12-15", "current": 5}}, {"babCrossings": "x"}, {"rows": [1]}):
            left = sum(map(len, estimates({**data, **change}, NOW).values()))
            self.assertEqual(left, 4 if "rows" in change else 6, change)
        for broken in (None, {}, {"ok": True, "through": "x", "rows": [1]}, {"oilOut": {"through": "2026-12-15", "current": "5"}}):
            self.assertEqual(sum(map(len, estimates(broken, NOW).values())), 0)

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

    @staticmethod
    def ports(first=1, **change):
        days = [{"attributes": {"portid": key, "portname": said, "portcalls": 0 if key == "port518" else i, "date": (NOW.date()-timedelta(days=i)).isoformat(), **change}}
                for key, (_, _, said) in PORTS.items() for i in range(first, first + 20)]
        year = [{"attributes": {"portid": key, "ships": 730, "days": 365}} for key in PORTS]
        return {"features": days}, {"features": year}

    def test_port_calls_sum_whole_weeks_and_keep_a_zero(self):
        days, year = self.ports(first=7)
        result = port_calls(days, port_usual(year), NOW)
        self.assertEqual((result["through"], result["year"], len(result["rows"])), ("2026-12-09", 2025, len(PORTS)))
        self.assertEqual({k: result["rows"][0][k] for k in ("name", "current", "prior", "usual")}, {"name": "Jebel Ali", "current": 70, "prior": 119, "usual": 14})
        self.assertEqual([r["current"] for r in result["rows"] if r["name"] == "Jeddah"], [0])
        with self.assertRaises(ValueError):
            port_calls(days, port_usual(year), NOW + timedelta(days=30))   # too old to call recent
        for bad in ({"error": {"code": 429}}, self.ports(portname="Another Port")[0], self.ports(portcalls=-1)[0], {"features": days["features"][20:]}):
            with self.assertRaises(ValueError):
                port_calls(bad, port_usual(year), NOW)
        for bad in ({"error": {"code": 400}}, {"features": [{"attributes": {"portid": key, "ships": 9, "days": 40}} for key in PORTS]}):
            with self.assertRaises(ValueError):
                port_usual(bad)

    def test_port_calls_fail_alone_and_the_year_is_read_once(self):
        days, year = self.ports()
        asked = []
        def fetch(url):
            asked.append(url)
            return json.dumps(days if url == PORTS_URL else year if url == PORTS_USUAL_URL else sample())
        good = refresh({}, NOW, fetch)
        self.assertTrue(good["ok"] and good["ports"])
        asked.clear()
        self.assertEqual(refresh(good, NOW, fetch)["ports"], good["ports"])
        self.assertNotIn(PORTS_USUAL_URL, asked)
        kept = refresh(good, NOW, lambda url: '{"error": {"code": 429}}' if url == PORTS_URL else json.dumps(sample()))
        self.assertEqual((kept["ok"], kept["ports"]), (True, good["ports"]))

    def test_preserve_prior(self):
        previous = weekly(sample(), NOW.date())
        for data in ({}, {"features": []}, {"features": sample()["features"][1:]}):
            result = refresh(previous, NOW, lambda _:json.dumps(data))
            self.assertFalse(result["ok"])
            self.assertEqual(result["through"], previous["through"])
            self.assertEqual(result["rows"], previous["rows"])
