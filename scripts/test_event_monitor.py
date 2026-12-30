import json
import unittest
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from event_monitor import (
    MINE_LIVE_BLOG, MINE_LIVE_HEADLINE, MINE_WIRE, UKMTO,
    article, build_events, collect_snapshot, ofac_rows, rss_rows, ukmto_position, ukmto_rows,
)
from fetch_feeds import merge

NOW = datetime(2026, 11, 28, 10, tzinfo=timezone.utc)
TITLE = "Authorities report strike on tanker in Strait of Hormuz"


class EventMonitorTests(unittest.TestCase):
    def test_ukmto_keeps_the_position_in_its_own_feed(self):
        def record(number, lat, lon, place="Strait of Hormuz"):
            return {"incidentIssuer": "UKMTO", "incidentNumber": number, "sitecoreId": f"key-{number}", "utcDateCreated": "2026-11-28T08:00:00Z",
                    "utcDateOfIncident": "2026-11-28T07:55:00Z", "incidentTypeName": "Attack", "place": place,
                    "otherDetails": "UKMTO has received a report of an incident.", "locationLatitude": lat, "locationLongitude": lon}
        cases = [(1, 26.6, 56.516666666666666, [56.517, 26.6]), (2, 0, 0, None), (3, None, 56.5, None), (4, "26.6", "56.5", None),
                 (5, 126.6, 56.5, None), (6, True, True, None), (7, 26, 56, [56, 26])]
        # Real mistakes in UKMTO's figures: off Pakistan for Khor Fakkan, and inland Saudi Arabia for Al Faw.
        seas = [(25.267, 65.483, "Gulf of Oman", None), (21.15, 48.933, "Northern Arabian Gulf", None), (24.967, 56.533, "Gulf of Oman", [56.533, 24.967]),
                (29.4, 49.0, "Northern Arabian Gulf", [49.0, 29.4]), (17.3, 42.1, "Southern Red Sea", [42.1, 17.3]), (26.4, 56.5, "A sea not listed", None)]
        with patch("event_monitor.fetch", return_value=json.dumps([record(*case[:3]) for case in cases]).encode()):
            rows = ukmto_rows()
        self.assertEqual([row.get("position") for row in rows], [case[3] for case in cases])
        for lat, lon, place, expected in seas:
            self.assertEqual(ukmto_position(record(8, lat, lon, place)), expected, place)
        # A position added to a notice we already hold is not new evidence, so no assessment is written again.
        bare = [{k: v for k, v in row.items() if k != "position"} for row in rows]
        before = build_events(bare[:1], [], NOW)
        self.assertEqual(build_events(rows[:1], before, NOW)[0]["evidenceVersion"], before[0]["evidenceVersion"])
        self.assertEqual(build_events(rows[:1], before, NOW)[0]["reports"][0]["position"], [56.517, 26.6])

    def test_broad_merge_preserves_dates_and_urls(self):
        old = {"url":"https://www.bbc.com/news/older","title":TITLE,
               "source":"BBC News","t":"2026-11-28T09:10:00Z","grade":"B2"}
        new = {**old,"url":"https://example.com/new","source":"Example",
               "t":"2026-11-28T09:55:00Z","grade":"C3"}
        result = merge([new],[old],NOW)
        self.assertEqual({row["url"]:row["t"] for row in result},{row["url"]:row["t"] for row in (old,new)})

    def test_syndicated_copy_keeps_id_and_material_date(self):
        old = article("monitor", TITLE, "https://www.al-monitor.com/old", "2026-11-28T09:10:00Z",
                      "DUBAI (Reuters) - Authorities reported the incident.")
        new = article("national", TITLE, "https://www.thenationalnews.com/new", "2026-11-28T09:55:00Z",
                      "DUBAI (Reuters) - Authorities reported the incident.")
        [first] = build_events([old], [], NOW)
        [next_event] = build_events([old,new], [first], NOW + timedelta(minutes=5))
        for key in ("id","updatedAt","materialReportAt","leadId","evidenceVersion"):
            self.assertEqual(next_event[key],first[key])
        self.assertEqual(next_event["origins"],["Reuters"])
        self.assertEqual(len(next_event["reports"]),2)
        self.assertEqual(next_event["status"],"multiple")

    def test_story_split_retains_original_id_without_reusing_it(self):
        older = article("ft", TITLE, "https://example.com/older", "2026-11-28T09:10:00Z")
        newer = article("ft", TITLE, "https://example.com/newer", "2026-11-28T09:55:00Z")
        [original] = build_events([older, newer], [], NOW)
        revised = {**older, "title": "Cargo traffic resumes after inspections"}
        first_split = build_events([revised, newer], [original], NOW + timedelta(minutes=5))
        self.assertEqual(len(first_split), 2)
        self.assertEqual(len({event["id"] for event in first_split}), 2)
        self.assertEqual(first_split[0]["id"], original["id"])
        recheck = build_events([revised, newer], first_split, NOW + timedelta(minutes=10))
        self.assertEqual(recheck, first_split)

    def test_reviewed_lng_report_joins_official_notice_and_keeps_its_id(self):
        key = "8691109d-7385-4cce-8b5e-6c0595755e1c"
        notice = article("ukmto", "UKMTO #229 · Attack · Strait of Hormuz", UKMTO,
                         "2026-12-02T13:12:22Z", record="ukmto:" + key)
        notice["url"] += "#" + key
        other = article("ukmto", "UKMTO #228 · Attack · Strait of Hormuz", UKMTO + "/other",
                        "2026-12-02T12:14:35Z", record="ukmto:other")
        media = article("gcap", "LNG Carrier Struck by Projectile in Strait of Hormuz",
                        "https://gcaptain.com/lng-carrier-struck-by-projectile-in-strait-of-hormuz/",
                        "2026-12-02T21:15:21Z")
        checked = datetime(2026, 12, 3, tzinfo=timezone.utc)
        [official] = build_events([notice], [], checked)
        [duplicate] = build_events([media], [], checked - timedelta(hours=2))
        self.assertNotEqual(duplicate["id"], official["id"])
        joined, nearby = build_events([media, notice, other], [duplicate, official], checked)
        self.assertEqual(joined["id"], official["id"])
        self.assertEqual(joined["leadId"], notice["id"])
        self.assertEqual(joined["firstSeenAt"], duplicate["firstSeenAt"])
        self.assertEqual(joined["status"], "official")
        self.assertEqual(joined["reports"], [media, notice])
        self.assertNotEqual(joined["evidenceVersion"], official["evidenceVersion"])
        self.assertEqual(nearby["reports"], [other])
        self.assertEqual(build_events([other, notice, media], [joined, nearby], checked + timedelta(minutes=5)),
                         [joined, nearby])

    def test_distinct_official_records_cannot_merge_through_a_media_title(self):
        first = article("ukmto", TITLE, UKMTO + "/first", "2026-11-28T08:10:00Z", record="ukmto:first")
        second = article("ukmto", TITLE, UKMTO + "/second", "2026-11-28T09:10:00Z", record="ukmto:second")
        media = article("gcap", TITLE, "https://gcaptain.com/report/", "2026-11-28T09:55:00Z")
        events = build_events([first, media, second], [], NOW)
        self.assertEqual(len(events), 2)
        self.assertEqual([row["id"] for event in events for row in event["reports"] if row["kind"] == "official"],
                         [second["id"], first["id"]])

    def test_a_reissued_notice_is_one_event_with_its_revision_history(self):
        def issue(key, created, text, place="Gulf of Aden"):
            row = article("ukmto", f"UKMTO #239 · Attack · {place}", UKMTO + "#" + key, created, text,
                          record="ukmto:" + key)
            row["notice"] = "ukmto:239:2026"
            row["noticeFacts"] = {"type": "Attack", "place": place, "incidentAt": "2026-12-11T07:30:00Z", "text": text}
            return row
        first = issue("cf2261fe", "2026-12-11T09:40:00Z", "A vessel reported an explosion nearby.")
        same = issue("f0b6467f", "2026-12-11T14:25:00Z", "A vessel reported an explosion nearby.")
        [event] = build_events([first, same], [], NOW)
        self.assertEqual(len(event["reports"]), 2)
        self.assertEqual([r["change"] for r in event["revisions"]],
                         ["First issued", "Reissued with no visible change to type, location, incident time or text"])
        later = issue("f0b6467f", "2026-12-11T14:25:00Z", "Crew safe; vessel proceeding to next port.")
        [event] = build_events([first, later], [], NOW)
        self.assertEqual(event["revisions"][1]["changed"], ["notice text"])
        self.assertEqual(event["revisions"][1]["change"], "Revised: notice text updated")
        [single] = build_events([first], [], NOW)
        self.assertNotIn("revisions", single)

    def test_reviewed_mine_claim_preserves_material_clock_and_checks_live_headline(self):
        wire = article("gcap", "Iran’s Revolutionary Guards Say Three Oil Tankers Hit Naval Mines in Strait of Hormuz",
                       MINE_WIRE, "2026-12-04T09:40:35Z")
        live = article("national", MINE_LIVE_HEADLINE, MINE_LIVE_BLOG, "2026-12-04T11:04:09Z")
        checked = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        [original] = build_events([wire], [], checked)
        [merged] = build_events([live, wire], [original], checked + timedelta(minutes=5))
        for key in ("id", "leadId", "materialReportAt", "updatedAt", "evidenceVersion", "insight"):
            self.assertEqual(merged[key], original[key])
        self.assertEqual(merged["latestReportAt"], live["publishedAt"])
        self.assertEqual(merged["origins"], ["Reuters"])
        self.assertEqual(merged["status"], "multiple")
        self.assertEqual(len(merged["reports"]), 2)

        revised = {**live, "title": "Middle East latest: Oil tanker catches fire east of Fujairah"}
        after = build_events([wire, revised], [merged], checked + timedelta(minutes=10))
        self.assertEqual(len(after), 2)
        self.assertEqual(after[0]["reports"], [revised])
        self.assertEqual(after[1]["id"], original["id"])
        self.assertEqual(after[1]["evidenceVersion"], original["evidenceVersion"])

        [live_only] = build_events([live], [], checked)
        [changed_topic] = build_events([revised], [live_only], checked + timedelta(minutes=5))
        self.assertNotEqual(changed_topic["id"], live_only["id"])

    def test_reviewed_aden_boarding_reports_share_one_event(self):
        wire = article("gcap", "Armed Individuals Exit Ship Off Yemen With Crew Safe",
                       "https://gcaptain.com/armed-individuals-exit-ship-off-yemen-with-crew-safe/",
                       "2026-11-28T15:12:48Z", "Nov 28 (Reuters) – The crew are safe.")
        regional = article("national", "UAE-based cargo ship briefly seized by armed men in Gulf of Aden",
                           "https://www.thenationalnews.com/news/gulf/2026/11/29/uae-based-cargo-ship-briefly-seized-by-armed-men-in-gulf-of-aden/",
                           "2026-11-29T06:54:42Z")
        [original] = build_events([wire], [], NOW)
        [joined] = build_events([wire, regional], [original], NOW + timedelta(days=1))
        self.assertEqual(joined["id"], original["id"])
        self.assertEqual(joined["origins"], ["Reuters"])
        self.assertEqual(joined["reports"], [regional, wire])

        key = "bf775019-4101-4a1e-904b-b38eff9cb0d7"
        notice = article("ukmto", "UKMTO #225 · Hijack · Gulf of Aden", UKMTO,
                         "2026-11-28T07:59:57Z", record="ukmto:" + key)
        notice["url"] += "#" + key
        [confirmed] = build_events([wire, regional, notice], [joined], NOW + timedelta(days=1))
        self.assertEqual(confirmed["id"], joined["id"])
        self.assertEqual(confirmed["leadId"], notice["id"])
        self.assertEqual(confirmed["status"], "official")

    def test_revised_live_blog_url_has_its_own_tracking_time(self):
        checked = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        live = article("national", MINE_LIVE_HEADLINE, MINE_LIVE_BLOG, "2026-12-04T11:04:09Z")
        def source(key, _):
            return {"lastSuccessAt": checked.isoformat(), "status": "ok",
                    "rows": [live] if key == "national" else []}

        with TemporaryDirectory() as folder, patch("event_monitor.fetch_source", side_effect=source):
            path = Path(folder) / "snapshot.json"
            first = collect_snapshot(path, now=checked, broad={})
            live = {**live, "title": "Middle East latest: Oil tanker catches fire east of Fujairah"}
            second = collect_snapshot(path, now=checked + timedelta(minutes=5), broad={})
        [before], [after] = first["events"], second["events"]
        self.assertEqual(before["firstSeenAt"], "2026-12-04T12:00:00Z")
        self.assertEqual(after["firstSeenAt"], "2026-12-04T12:05:00Z")
        self.assertEqual(after["reports"][0]["firstSeenAt"], after["firstSeenAt"])
        self.assertEqual(after["reports"][0]["publishedAt"], live["publishedAt"])

    def test_gulf_ofac_records_have_date_precision(self):
        [row] = ofac_rows('[{"url":"/recent-actions/20261123/","title":"Iran-related Designations"}]')
        self.assertEqual(row["publishedAt"],"2026-11-23")
        self.assertEqual(row["precision"],"day")
        self.assertEqual(row["kind"],"official")
        self.assertEqual(row["url"],"https://ofac.treasury.gov/recent-actions/20261123")

    def test_an_ofac_reply_without_actions_is_a_failure_not_a_quiet_week(self):
        for body in ("[]", "{}", '[{"title":"Iran-related Designations"}]', "<html>Loading actions...</html>"):
            with self.assertRaises(ValueError):
                ofac_rows(body)

    def test_non_english_titles_are_not_ingested_without_a_verified_translation(self):
        title = "ماذا يحدث لسفن الشحن في مضيق هرمز؟"
        rss = f'<rss version="2.0"><channel><item><title>{title}</title><link>https://www.bbc.com/arabic/test</link><pubDate>Sat, 28 Nov 2026 08:30:00 GMT</pubDate></item></channel></rss>'
        self.assertEqual(rss_rows("bbc", rss.encode()), [])

    def test_undated_feed_is_a_failed_check(self):
        with patch("event_monitor.parse", return_value=[{"title": TITLE, "date": "invalid"}]):
            with self.assertRaisesRegex(ValueError, "publication dates"):
                rss_rows("bbc", b"feed")

    def test_failed_check_retains_source_records(self):
        ofac = ofac_rows('[{"url":"/recent-actions/20261126/","title":"Iran-related Designations"}]')
        def initial(key, _):
            return {"lastSuccessAt":"2026-11-28T10:00:00Z","status":"ok",
                    "rows":ofac if key == "ofac" else []}
        def failed(key, previous):
            return {**previous, "status":"retained"}
        with TemporaryDirectory() as folder:
            path = Path(folder) / "snapshot.json"
            with patch("event_monitor.fetch_source", side_effect=initial):
                one = collect_snapshot(path, now=NOW, broad={})
            with patch("event_monitor.fetch_source", side_effect=failed):
                two = collect_snapshot(path, now=NOW + timedelta(minutes=5), broad={})
        self.assertEqual(two["events"],one["events"])
        self.assertEqual(two["sources"]["ofac"]["status"],"retained")
        self.assertEqual(two["shadow"]["completeRuns"],1)


if __name__ == "__main__":
    unittest.main()


def test_a_story_set_elsewhere_is_not_a_story_on_these_routes():
    import event_monitor as m
    assert m.classify("‘Houthis of the Caribbean’: Could Cuba threaten shipping as the US claims?") == ""
    assert m.classify("Israeli former PM Bennett submits bill to designate Qatar as ‘enemy state’") == ""
    assert m.classify("US designates Houthi leaders as terrorists") == "sanctions"
    assert m.classify("Venezuela tanker reroutes to Red Sea after Houthi threat") == "redsea"
    for title in ("OFAC designates Iran oil traders", "US designates Houthi financiers", "EU designates IRGC-linked firms over Iran drones"):
        assert m.classify(title) == "sanctions"
