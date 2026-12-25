import copy
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import listed_ships as L

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
ago = lambda **t: (NOW - timedelta(**t)).isoformat()


def ship(n, name, imo=(), mmsi=(), list="SDN", listed="2026-10-08", aka=()):
    return dict(id=f"{list}:{n}", list=list, name=name, aka=[*aka], imo=[*imo], mmsi=[*mmsi], programs=["IRAN-EO13902"], listed=listed)


about = lambda by: dict(by=by, url="https://list.example", publishedAt="2026-12-18T00:00:00Z", readOn="2026-12-25", ships=5)
DOC = dict(version=1, lists={"SDN": about("OFAC SDN"), "uk-fcdo": about("UK"), "un-sc": dict(about("UN"), ships=0)},
           ships=[ship(58821, "MACKEREL", ["9187629"], ["572469210"]), ship(2, "Chintamani", ["9232503"], listed="2026-04-24"),
                  ship(3, "Twin", ["9468853"], ["111111111"]), ship(4, "TWIN", ["9272709"], ["111111111"]), ship(5, "NO NUMBER"),
                  ship("R1", "BREEZE ONE", ["9187629"], list="uk-fcdo", listed="2025-01-10")])
LISTS = L.Lists(DOC)


def crossing(name="KAITY", radio="572469210", mmsi="1", days=1, direction="inbound"):
    return dict(ship_name=name, ais_mmsi=radio, mmsi=mmsi, detected_at=ago(days=days), direction=direction, flag="HT", ship_category="Tanker")


def match(**over):
    return {**dict(confidence="imo", detected_at=ago(days=1), direction="inbound", entity_id="NK-x", flag="HT", ship_flag="HT", listed_name="Chintamani",
                   listing_date="2026-04-24", mmsi="1", ship_name="MIRAAN", ship_category="Oil Products Tanker"), **over}


def tracked(*matches, out=None, last=4, numbers=None):
    out = {} if out is None else out
    return out, L.tracker_matches(dict(last_refreshed=ago(days=last), matches=[*matches]), numbers or L.Numbers(LISTS), NOW, out)


def crossed(rows, bypass=None, ships=()):
    return L.crossings(rows, L.Numbers(LISTS, bypass, ships, rows), NOW)


class OwnMatches(unittest.TestCase):
    def test_a_ship_that_broadcasts_a_listed_number_is_shown_with_every_list_its_hull_is_on(self):
        out, counts = crossed([crossing(days=3, direction="outbound"), crossing(), crossing("CLEAN", "222222222", "2"), crossing("OLD", "333333333", "3", days=8)])
        self.assertEqual((list(out), counts), (["1"], dict(checked=2, unchecked=0)))
        row = out["1"]
        self.assertEqual((row["name"], row["basis"], row["direction"], row["at"]), ("KAITY", "mmsi", "in", "2026-12-24T10:00:00Z"))
        self.assertEqual([(x["by"], x["name"]) for x in row["lists"]], [("OFAC SDN", "MACKEREL"), ("UK", "BREEZE ONE")])

    def test_a_number_on_two_listings_or_a_listed_name_proves_nothing(self):
        out, _ = crossed([crossing("TWIN", "111111111"), crossing("MACKEREL", None, "2")])
        self.assertEqual(out, {})

    def test_a_hulls_own_number_clears_it_everywhere(self):
        known = bypass([transfer(vessel("X", "1087512", "1"), None)])
        self.assertEqual(crossed([crossing(), crossing("Y", "222222222", "2")], known)[0], {})
        ships = [position("X", "1", "572469210")]
        self.assertEqual(L.in_area(ships, L.Numbers(LISTS, known, ships), NOW)["rows"], [])

    def test_two_ships_on_one_listed_number_are_both_left_open(self):
        rows, ships = [crossing(), crossing("Z", "222222222", "3")], [position("KAITY", "1", "572469210"), position("OTHER", "2", "572469210")]
        numbers = L.Numbers(LISTS, None, ships, rows)
        out, _ = L.crossings(rows, numbers, NOW)
        self.assertEqual((out, L.in_area(ships, numbers, NOW)["rows"]), ({}, []))
        self.assertEqual(tracked(match(confidence="mmsi", entity_id="ofac-58821"), numbers=numbers)[1]["untied"], ["MIRAAN", "OTHER"])

    def test_one_bad_crossing_loses_only_itself(self):
        self.assertEqual(list(crossed([None, dict(mmsi="4"), crossing(), dict(crossing(), detected_at="soon")])[0]), ["1"])

    def test_an_empty_week_is_an_error(self):
        with self.assertRaises(ValueError):
            crossed([])


class TrackerMatches(unittest.TestCase):
    def test_a_match_tied_to_one_entry_is_shown_and_its_listings_dated(self):
        out, left = tracked(match())
        self.assertEqual((out["1"]["name"], out["1"]["basis"], out["1"]["lists"][0]["name"]), ("MIRAAN", "tracker-imo", "Chintamani"))
        self.assertEqual(left, dict(listingsTo="2026-12-21", nameOnly=0, untied=[], unread=0))

    def test_a_name_alone_never_counts(self):
        out, left = tracked(match(confidence="name_only", ship_name="NANDA DEVI", listed_name="Chintamani"))
        self.assertEqual((out, left["nameOnly"]), ({}, 1))

    def test_a_match_that_cannot_be_tied_to_one_entry_is_named_as_that(self):
        for over in (dict(listed_name="UNKNOWN"), dict(listing_date="2020-01-01"), dict(listed_name="twin", listing_date="2026-10-08"),
                     dict(listed_name="NO NUMBER", listing_date="2026-10-08"), dict(entity_id="ofac-999", listed_name="UNKNOWN")):
            out, left = tracked(match(**over))
            self.assertEqual((out, left["untied"]), ({}, ["MIRAAN"]), over)

    def test_ofacs_entry_number_and_an_imo_in_the_name_lead_to_every_list(self):
        for over in (dict(entity_id="ofac-58821", listed_name="?"), dict(listed_name='IMO 9187629 ("KURDOS III")')):
            out, _ = tracked(match(**over))
            self.assertEqual([x["by"] for x in out["1"]["lists"]], ["OFAC SDN", "UK"], over)

    def test_it_strengthens_our_own_match_and_one_bad_row_loses_only_itself(self):
        out, _ = crossed([crossing()])
        out, left = tracked(None, {"mmsi": "9"}, match(entity_id="ofac-58821"), out=out)
        self.assertEqual((out["1"]["basis"], len(out), left["unread"]), ("tracker-imo", 1, 2))

    def test_two_checks_that_disagree_take_the_ship_down(self):
        out, _ = crossed([crossing()])
        out, left = tracked(match(), match(entity_id="ofac-58821"), out=out)
        self.assertEqual((out, left["untied"]), ({}, ["MIRAAN"]))
        ships = [position("MIRAAN", "1", "572469210")]
        numbers = L.Numbers(LISTS, None, ships, [crossing()])
        tracked(match(), out=L.crossings([crossing()], numbers, NOW)[0], numbers=numbers)
        self.assertEqual(L.in_area(ships, numbers, NOW)["rows"], [], "nor is it named in the area")
        kept, left = tracked(match(listed_name="UNKNOWN"), out=crossed([crossing()])[0])
        self.assertEqual((list(kept), left["untied"]), (["1"], []), "a match tied to no entry says nothing against ours")
        clean = L.Numbers(LISTS, bypass([transfer(vessel("X", "1087512", "1"), None)]))
        self.assertEqual(tracked(match(), numbers=clean)[0], {})

    def test_listings_a_month_old_are_refused(self):
        with self.assertRaises(ValueError):
            tracked(match(), last=31)


def vessel(name, imo=None, mmsi="7"):
    return dict(name=name, imo=imo, mmsi=mmsi, flag="LR", category="Tanker")


def transfer(big, small, days=1):
    return dict(big=big, small=small, start=ago(days=days, hours=5), end=ago(days=days), area="Muscat")


def bypass(transfers=(), calls=()):
    return dict(generated=ago(hours=1), sts=dict(transfers=[*transfers]), calls=[*calls])


call = lambda name, mmsi: dict(name=name, mmsi=mmsi, flag="LR", status="counted", left=ago(days=2))
position = lambda name, mmsi, radio, zone="gulf_of_oman", hours=1: dict(name=name, mmsi=mmsi, ais_mmsi=radio, zone=zone, flag="IR", ship_category="Tanker", timestamp=ago(hours=hours))


def sea(page, ships=()):
    return L.at_sea(page, L.Numbers(LISTS, page, ships), NOW)


class AtSea(unittest.TestCase):
    def test_transfers_are_checked_by_imo_and_the_unknown_are_counted(self):
        part, _ = sea(bypass([transfer(vessel("AY 7", "9187629", "1"), vessel("CLEAN", "1087512", "2")), transfer(vessel("A", None, "3"), vessel("MACKEREL", None, "4")),
                                   transfer(vessel("OLD", "9187629", "5"), None, days=12)]))
        (row,) = part["rows"]
        self.assertEqual([("lists" in s, s["name"], s["imo"]) for s in row["ships"]], [(True, "AY 7", "9187629"), (False, "CLEAN", "1087512")])
        self.assertEqual((part["checked"], part["unchecked"]), (2, 2))

    def test_a_loading_is_checked_by_an_earlier_transfer_or_by_radio_number(self):
        _, part = sea(bypass([transfer(vessel("SESTREA", "9187629", "1"), vessel("B"), days=20)], [call("SESTREA", "1"), call("KAITY", "8"), call("MACKEREL", "9")]), [position("KAITY", "8", "572469210")])
        self.assertEqual([(r["ships"][0]["name"], r["ships"][0]["basis"]) for r in part["rows"]], [("SESTREA", "imo"), ("KAITY", "mmsi")])
        self.assertEqual((part["checked"], part["unchecked"]), (2, 1))

    def test_a_hull_known_to_be_another_ship_is_not_accused_by_its_radio_number(self):
        _, part = sea(bypass([transfer(vessel("X", "1087512", "8"), None)], [call("X", "8")]), [position("X", "8", "572469210")])
        self.assertEqual((part["rows"], part["checked"]), ([], 1))

    def test_a_tracker_number_given_two_hulls_is_unknown(self):
        both = [transfer(vessel("X", "1087512", "8"), None, days=20), transfer(vessel("Y", "9187629", "8"), None, days=15), transfer(vessel("X", "1087512", "8"), None, days=12)]
        _, part = sea(bypass(both, [call("X", "8")]))
        self.assertEqual((part["rows"], part["unchecked"]), ([], 1))

    def test_a_mistyped_number_is_no_number(self):
        self.assertEqual((L.valid_imo("9187629"), L.valid_imo("9187628"), L.valid_imo(None), L.valid_imo("918762")), ("9187629", "", "", ""))

    def test_the_area_now(self):
        ships = [position("A", "1", "572469210"), position("B", "2", None), position("GONE", "3", "333333333", hours=40), position("RED SEA", "4", "444444444", "other"), dict(name="NO TIME")]
        part = L.in_area(ships, L.Numbers(LISTS, None, ships), NOW)
        self.assertEqual(([r["name"] for r in part["rows"]], part["total"], part["checked"], part["unchecked"]), (["A"], 1, 1, 1))


class Update(unittest.TestCase):
    PAGES = {L.CROSSED_URL: [crossing()], L.MATCHES_URL: dict(last_refreshed=ago(days=4), matches=[match(mmsi="5")]), L.SHIPS_URL: [position("A", "1", "572469210")],
             L.BYPASS_URL: bypass([transfer(vessel("AY 7", "9187629", "1"), vessel("CLEAN", "1087512", "2"))])}

    def run_at(self, now=NOW, previous=None, doc=DOC, down=()):
        return L.update(previous or {}, doc, now, lambda url: "<html>" if url in down else json.dumps(self.PAGES[url]))

    def test_every_part_is_read_and_only_lists_with_ships_are_named(self):
        out = self.run_at()
        self.assertEqual([(p, out[p]["ok"], len(out[p]["rows"])) for p in ("crossings", "transfers", "loadings", "area")],
                         [("crossings", True, 2), ("transfers", True, 1), ("loadings", True, 0), ("area", True, 1)])
        self.assertEqual([x["by"] for x in out["listsRead"]], ["OFAC SDN", "UK"])

    def test_our_own_matches_do_not_need_the_trackers(self):
        out = self.run_at(down=[L.MATCHES_URL])["crossings"]
        self.assertEqual((out["ok"], len(out["rows"]), out["tracker"]), (True, 1, None))
        with mock.patch.object(L, "USE_TRACKER_MATCHES", False):
            self.assertNotIn("tracker", self.run_at()["crossings"])

    def test_an_old_answer_loses_what_has_aged_out_or_left_the_lists(self):
        first, everything = self.run_at(), list(self.PAGES)
        soon = self.run_at(NOW + timedelta(hours=1), first, down=everything)
        self.assertEqual((soon["crossings"]["ok"], soon["crossings"]["checkedAt"], len(soon["crossings"]["rows"])), (False, "2026-12-25T10:00:00Z", 2))
        self.assertEqual([len(self.run_at(NOW + timedelta(days=8), first, down=everything)[p]["rows"]) for p in ("crossings", "transfers", "area")], [0, 0, 0])
        doc = copy.deepcopy(DOC)
        doc["ships"] = [s for s in doc["ships"] if s["id"] not in ("SDN:58821", "uk-fcdo:R1")]
        gone = self.run_at(NOW + timedelta(hours=1), first, doc, everything)
        self.assertEqual([r["name"] for r in gone["crossings"]["rows"]], ["MIRAAN"])
        self.assertEqual((gone["transfers"]["rows"], gone["area"]["rows"], gone["area"]["total"]), ([], [], 0))

    def test_a_ship_cleared_by_its_imo_number_stays_cleared_while_the_transfers_are_down(self):
        pages = {**self.PAGES, L.SHIPS_URL: [position("CLEAN", "2", "572469210")], L.CROSSED_URL: [crossing("Z", "222222222", "3")]}
        with mock.patch.object(self, "PAGES", pages):
            first = self.run_at()
            self.assertEqual((first["area"]["rows"], self.run_at(NOW + timedelta(hours=1), first, down=[L.BYPASS_URL])["area"]["rows"]), ([], []))

    def test_without_both_official_lists_nothing_is_said(self):
        for lost in ("SDN", "uk-fcdo"):
            doc = copy.deepcopy(DOC)
            del doc["lists"][lost]
            with self.assertRaises(ValueError):
                self.run_at(doc=doc)


if __name__ == "__main__":
    unittest.main()
