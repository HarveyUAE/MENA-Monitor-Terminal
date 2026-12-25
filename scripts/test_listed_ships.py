import json
import unittest
from datetime import datetime, timedelta, timezone

import listed_ships as L

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
ago = lambda **t: (NOW - timedelta(**t)).isoformat()


def ship(n, name, imo=(), list="SDN", listed="2026-10-08", aka=()):
    return dict(id=f"{list}:{n}", list=list, name=name, aka=[*aka], imo=[*imo], programs=["IRAN-EO13902"], listed=listed)


DOC = dict(version=1, lists={"SDN": dict(by="OFAC SDN", url="https://ofac.example", publishedAt="2026-12-18T00:00:00Z", ships=4),
                             "uk-fcdo": dict(by="UK", url="https://uk.example", publishedAt="2026-12-23T00:00:00Z", ships=1)},
           ships=[ship(58821, "MACKEREL", ["9187629"]), ship(2, "Chintamani", ["9232503"], listed="2026-04-24"),
                  ship(3, "Twin", ["9468853"]), ship(4, "TWIN", ["9272709"]),
                  ship("R1", "BREEZE ONE", ["9187629"], list="uk-fcdo", listed="2025-01-10")])
LISTS = L.Lists(DOC)


def match(**over):
    return {**dict(confidence="imo", detected_at=ago(days=1), direction="inbound", dwt=1, entity_id="NK-x", flag="HT", ship_flag="HT", listed_name="Chintamani",
                   listing_date="2026-04-24", mmsi="1", ship_name="MIRAAN", ship_category="Oil Products Tanker"), **over}


def crossed(*matches):
    return L.crossings(dict(last_refreshed=ago(hours=1), matches=[*matches]), LISTS, NOW)


class Crossings(unittest.TestCase):
    def test_a_renamed_ship_is_shown_with_the_name_it_was_listed_under(self):
        (row,), left = crossed(match())
        self.assertEqual((row["name"], row["lists"][0]["name"], row["basis"], row["direction"]), ("MIRAAN", "Chintamani", "IMO number", "in"))
        self.assertEqual(left, dict(nameOnly=0, notOnLists=0))

    def test_a_name_alone_never_counts(self):
        rows, left = crossed(match(confidence="name_only", ship_name="NANDA DEVI", listed_name="NANDA DEVI"))
        self.assertEqual((rows, left["nameOnly"]), ([], 1))

    def test_a_match_the_official_lists_do_not_confirm_is_left_out(self):
        for over in (dict(listed_name="UNKNOWN"), dict(listing_date="2020-01-01"), dict(listed_name="twin", listing_date="2026-10-08"),
                     dict(entity_id="ofac-999", listed_name="UNKNOWN")):
            rows, left = crossed(match(**over))
            self.assertEqual((rows, left["notOnLists"]), ([], 1), over)

    def test_ofacs_own_entry_number_and_an_imo_in_the_name_lead_to_every_list(self):
        for over in (dict(entity_id="ofac-58821", listed_name="?"), dict(listed_name='IMO 9187629 ("KURDOS III")')):
            (row,), _ = crossed(match(**over))
            self.assertEqual([x["by"] for x in row["lists"]], ["OFAC SDN", "UK"], over)

    def test_one_row_for_each_ship_with_its_latest_crossing(self):
        (row,), _ = crossed(match(detected_at=ago(days=3), direction="outbound"), match(), match(detected_at=ago(days=2), direction="outbound"))
        self.assertEqual((row["at"], row["direction"]), ("2026-12-24T10:00:00Z", "in"))
        self.assertEqual(crossed(match(detected_at=ago(days=9)))[0], [])

    def test_old_matches_are_an_error(self):
        with self.assertRaises(ValueError):
            L.crossings(dict(last_refreshed=ago(days=5), matches=[]), LISTS, NOW)


def vessel(name, imo=None, mmsi="7"):
    return dict(name=name, imo=imo, mmsi=mmsi, flag="LR")


def bypass(transfers=(), calls=()):
    return dict(generated=ago(hours=1), sts=dict(transfers=[*transfers]), calls=[*calls])


def transfer(big, small, days=1):
    return dict(big=big, small=small, start=ago(days=days, hours=5), end=ago(days=days), open=False, area="Muscat")


class AtSea(unittest.TestCase):
    def test_a_listed_ship_in_a_transfer_is_shown_with_the_other_and_the_unknown_are_counted(self):
        part, _ = L.at_sea(bypass([transfer(vessel("AY 7", "9187629", "1"), vessel("CLEAN", "1087512", "2")), transfer(vessel("A", None, "3"), vessel("MACKEREL", None, "4")),
                                   transfer(vessel("OLD", "9187629", "5"), None, days=12)]), LISTS, NOW)
        (row,) = part["rows"]
        self.assertEqual([("lists" in s, s["name"]) for s in row["ships"]], [(True, "AY 7"), (False, "CLEAN")])
        self.assertEqual((part["checked"], part["unchecked"]), (2, 2))

    def test_a_loading_is_checked_through_an_earlier_transfer_or_counted_as_unchecked(self):
        call = lambda name, mmsi: dict(name=name, mmsi=mmsi, flag="LR", status="counted", left=ago(days=2))
        _, part = L.at_sea(bypass([transfer(vessel("SESTREA", "9187629", "1"), vessel("B"), days=20)], [call("SESTREA", "1"), call("MACKEREL", "9")]), LISTS, NOW)
        self.assertEqual(([r["ships"][0]["name"] for r in part["rows"]], part["checked"], part["unchecked"]), (["SESTREA"], 1, 1))

    def test_a_mistyped_number_is_no_number(self):
        self.assertEqual((L.valid_imo("9187629"), L.valid_imo("9187628"), L.valid_imo(None), L.valid_imo("918762")), ("9187629", "", "", ""))


class Update(unittest.TestCase):
    def test_a_part_that_fails_keeps_its_last_answer_and_the_other_goes_on(self):
        good = {L.MATCHES_URL: dict(last_refreshed=ago(hours=1), matches=[match()]), L.BYPASS_URL: bypass()}
        first = L.update({}, DOC, NOW, lambda url: json.dumps(good[url]))
        self.assertTrue(first["crossings"]["ok"] and first["transfers"]["ok"] and first["loadings"]["ok"])
        later = L.update(first, DOC, NOW + timedelta(hours=1), lambda url: json.dumps(good[url]) if url == L.BYPASS_URL else "<html>")
        self.assertEqual((later["crossings"]["ok"], later["crossings"]["checkedAt"], len(later["crossings"]["rows"])), (False, "2026-12-25T10:00:00Z", 1))
        self.assertEqual(later["transfers"]["checkedAt"], "2026-12-25T11:00:00Z")
        self.assertNotIn("crossings", L.update({}, DOC, NOW, lambda url: "<html>"))

    def test_without_the_official_ships_nothing_is_said(self):
        with self.assertRaises(ValueError):
            L.Lists(dict(version=1, lists={}, ships=[]))


if __name__ == "__main__":
    unittest.main()
