"""Reconcile publication and observation clocks on synthetic first-party records."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from notice_coverage import assess, BASE, NGA
from fetch_feeds import title_key

NOW = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
CHECK = "2026-12-27T11:59:00Z"
PUBLISHED = "2026-12-27T10:00:00Z"
SEEN = "2026-12-27T10:09:00Z"
UID = "174a65d5-7e11-4e9a-b70a-6ab2e6d81ca5"
TITLE = "UKMTO #272 · Attack · Strait of Hormuz"


def snapshots():
    item = dict(url=BASE+"?incident="+UID, title=TITLE, publishedAt=PUBLISHED, t=PUBLISHED,
                firstSeenAt=SEEN, source="UKMTO", label="official", eventKey="k", eventId="event")
    feed = dict(coverage=dict(state="fresh"), checkedAt=CHECK, lastSuccessfulCheck=CHECK,
                health=dict(h=dict(name="UKMTO", status="ok", lastOk=CHECK)),
                items=[item], events=[dict(key="k", eventId="event", items=[item["url"]])])
    bulletin = dict(source="ukmto", publisher="UKMTO", kind="official", title=TITLE, url=BASE+"#"+UID,
                    recordId="ukmto:"+UID, notice="ukmto:272:2026", publishedAt=PUBLISHED,
                    eventAt="2026-12-26T09:00:00Z", firstSeenAt="2026-12-27T10:02:00Z")
    situation = dict(checkedAt=CHECK, events=[dict(reports=[bulletin])],
                     sources=dict(ukmto=dict(status="ok", checkedAt=CHECK, lastSuccessAt=CHECK)))
    warning = dict(id="HYDROPAC 3835/2026", text="STRAIT OF HORMUZ. M/V AL TARF SUFFERED A SECURITY INCIDENT.",
                   issuedAt=PUBLISHED, kind="threat")
    official = dict(warnings=dict(url=NGA, ok=True, checkedAt=CHECK, asOf=CHECK, items=[warning]))
    return feed, situation, official


def test_exact_record_rank_and_clocks():
    f, s, o = snapshots()
    report = assess(f, s, o, NOW)
    u = report["ukmto"]
    assert u["notices"] == u["matched"] == u["ranked"] == 1
    assert u["lag"]["wire"]["medianMinutes"] == 9 and u["lag"]["monitor"]["medianMinutes"] == 2
    assert report["nga"]["unmatched"] == 1
    assert all(x not in json.dumps(report) for x in (TITLE, UID, "AL TARF", "https:"))
    f["items"][0]["claimRole"] = "related"
    assert assess(f, s, o, NOW)["ukmto"]["ranked"] == 0
    f["items"][0].pop("claimRole")
    f["events"][0]["items"] = ["https://example.test"]
    assert assess(f, s, o, NOW)["ukmto"]["ranked"] == 0


def test_amendment_requires_latest_uuid_and_grace():
    f, s, o = snapshots()
    group = s["events"][0]["reports"]
    key = UID[:-1]+"7"
    latest = dict(group[0], url=BASE+"#"+key, recordId="ukmto:"+key,
                  publishedAt="2026-12-27T11:55:00Z", firstSeenAt=CHECK)
    group.insert(0, latest)
    u = assess(f, s, o, NOW)["ukmto"]
    assert u["pending"] == u["amendments"] == u["notices"] == 1 and u["matched"] == 0
    latest["publishedAt"] = "2026-12-27T11:10:00Z"
    assert assess(f, s, o, NOW)["ukmto"]["missing"] == 1
    latest["publishedAt"] = PUBLISHED
    assert assess(f, s, o, NOW)["ukmto"]["status"] == "unavailable"


def test_holds_hide_entire_notice_across_aliases():
    f, s, o = snapshots()
    for url in (BASE, BASE+"#"+UID, BASE+"?incident="+UID):
        assert assess(f, s, o, NOW, {url})["ukmto"]["notices"] == 0
    f["heldTitleKeys"] = [title_key(TITLE)]
    assert assess(f, s, o, NOW)["ukmto"]["notices"] == 0
    assert assess(f, s, o, NOW, {NGA})["nga"]["status"] == "unavailable"


@pytest.mark.parametrize("override", [
    dict(backfill=True), dict(firstSeenAt="2026-12-27T10:00:00"), dict(firstSeenAt="2026-12-27T09:59:59Z"),
    dict(firstSeenAt="2026-12-27T12:01:00Z"), dict(t=SEEN), dict(publishedAt=SEEN),
])
def test_no_clock_repair(override):
    f, s, o = snapshots()
    f["items"][0].update(override)
    u = assess(f, s, o, NOW)["ukmto"]
    assert u["matched"] == 1 and u["lag"]["wire"]["samples"] == 0


def test_snapshot_freshness_and_degradation():
    f, s, o = snapshots()
    f["coverage"]["providerDegraded"] = True
    assert all(v["status"] == "unavailable" for v in assess(f, s, o, NOW).values())
    f["coverage"]["providerDegraded"] = False
    s["curatedOnly"] = True
    assert assess(f, s, o, NOW)["ukmto"]["status"] == "unavailable"
    o["warnings"]["asOf"] = "2026-12-26T15:15:00Z"   # NGA dates its list once a day
    assert assess(f, s, o, NOW)["nga"]["status"] == "ok"
    for field, old in (("checkedAt", "2026-12-27T01:00:00Z"), ("asOf", "2026-12-26T01:00:00Z")):
        for stamp in ("2026-12-27T12:10:00Z", old):
            o["warnings"][field] = stamp
            assert assess(f, s, o, NOW)["nga"]["status"] == "unavailable"
            o["warnings"][field] = CHECK


def test_named_ship_matches_are_only_literal_hints_never_locations():
    f, s, o = snapshots()
    news = dict(title="Gulf tanker Al Tarfy", publishedAt=SEEN, url="https://example.com/news")
    f["items"].append(news)
    assert assess(f, s, o, NOW)["nga"]["unmatched"] == 1
    news["summary"] = "The tanker Al Tarf was towed."
    assert assess(f, s, o, NOW)["nga"]["textOnly"] == 1
    news["title"] = "Ship Al Tarf in tow"
    assert assess(f, s, o, NOW)["nga"]["headline"] == 1
    assert assess(f, s, o, NOW, {news["url"]})["nga"]["unmatched"] == 1
    o["warnings"]["items"][0]["issuedAt"] = "2026-12-19T00:00:00Z"
    assert assess(f, s, o, NOW)["nga"]["threats"] == 0

def test_batch_import_does_not_count_as_live_observation():
    f, s, o = snapshots()
    for end in ("a", "b"):
        f["items"].append(dict(f["items"][0], url=BASE+"?incident="+UID[:-1]+end))
    u = assess(f, s, o, NOW)["ukmto"]
    assert u["lag"]["wire"] == dict(samples=0, excluded=1, medianMinutes=None, maxMinutes=None)
    assert u["lag"]["monitor"]["samples"] == 1


def test_expired_and_held_warnings_and_explicit_detail_bound():
    f, s, o = snapshots()
    warning = o["warnings"]["items"][0]
    assert assess(f, s, o, NOW, {NGA+"#HYDROPAC%203835/2026"})["nga"]["named"] == 0
    o["warnings"]["items"] = [dict(warning, id=f"HYDROPAC {i}/2026") for i in range(1, 43)]
    o["warnings"]["items"][0]["until"] = PUBLISHED
    result = assess(f, s, o, NOW)["nga"]
    assert result["threats"] == result["unmatched"] == 41
    assert result["omitted"] == 1 and len(result["details"]) == 40


def test_both_number_formats_group_together_and_held_previous_issue_suppresses_amendment():
    f, s, o = snapshots()
    group = s["events"][0]["reports"]
    key = UID[:-1]+"b"
    group.append(dict(group[0], notice="ukmto:272-26:2026", recordId="ukmto:"+key, url=BASE+"#"+key,
                      publishedAt="2026-12-27T09:00:00Z"))
    report = assess(f, s, o, NOW)["ukmto"]
    assert report["matched"] == report["amendments"] == report["notices"] == 1
    assert assess(f, s, o, NOW, {BASE+"?incident="+key.upper()})["ukmto"]["notices"] == 0
