"""Snapshot accounting must measure lost support, never assume exclusive reporting."""
from datetime import datetime, timedelta, timezone
import json

import pytest

import development_coverage as d
import fetch_feeds as wire
import source_coverage as s

NOW = datetime(2026, 12, 27, 17, tzinfo=timezone.utc)
TITLE = "Sudan army reports fighting in Khartoum"
HOST = "Al-Monitor"
HOST_KEY = wire.feed_key((HOST, d.CONTROLS[HOST]))


def clock(m):
    return wire.iso(NOW + timedelta(minutes=m))


def report(i, name=HOST, title=TITLE, **fields):
    return dict(dict(title=title, url=f"https://example.org/{i}", source=name, t=clock(-25),
                     eventKey="key", eventId="eid", sourceId=str(i), sourceVersion="v", grade="B3",
                     label="regional", evidenceRole="counted"), **fields)


def edition(at, rows, n=1):
    proof = dict(independentCount=n, status="reported", provenance=True, contestChecked=True)
    event = dict(key="key", eventId="eid", evidence=proof, digestEligible=True, severity=3,
                 evidenceSources=[[x["sourceId"],x["sourceVersion"]] for x in rows], title=TITLE, items=[])
    feed = dict(lastSuccessfulCheck=clock(at), checkedAt=clock(at), coverage=dict(state="fresh"),
                health={HOST_KEY:dict(name=HOST, status="ok", lastOk=clock(at-1))},
                items=rows, events=[event])
    return feed, dict(lastSuccessfulCheck=clock(at), contestChecked=True, rows=[dict(id="eid", title=TITLE)])


def audit(editions, local=True):
    feed, top = editions[-1]
    return s.audit(feed, top, d.index(reversed(editions), NOW), NOW, local)


def baseline(m=-30):
    return edition(m, [report(0, title="Prior", t=clock(-35))])


def test_a_republisher_is_not_a_sole_source_when_an_alternative_survives():
    copies = [report(1, reportingOrigin="Reuters"), report(2, "Reuters" + s.GOOGLE, evidenceRole="shared")]
    other = report(3, "AFP"+s.GOOGLE, "Families flee renewed Sudan battles outside capital")
    rows = copies + [other]
    editions = [baseline(), edition(-20, copies), edition(-10, rows, 2), edition(0, rows, 2)]
    result = audit(editions)
    x = result["dependence"]
    assert x["scope"] == {"assessed":1}
    assert len(x["details"]) == 1
    detail = x["details"][0]
    assert detail["publisher"] == {HOST:2, "Reuters":2, "AFP":1}
    assert detail["origin"] == {"Reuters":1, "AFP":1}
    assert detail["firstSupport"]["publishers"] == [HOST, "Reuters"]
    assert detail["firstSupport"]["minutes"] == 5
    assert x["firstSupport"]["timed"] == 1
    assert all(y["belowTwo"] == 1 and y["top"] == 1 for y in x["origin"])
    assert result["arrivals"]["versions"] == 4


def test_direct_and_google_share_a_publisher_and_related_rows_never_supply_backup():
    rows = [report(1), report(2, HOST+s.GOOGLE, evidenceRole="shared"),
            report(3, "BBC News", claimRole="reacts", evidenceRole=None),
            report(4, "IRNA", label="state", evidenceRole="excluded")]
    d = audit([baseline(),edition(0,rows)])["dependence"]
    assert len(d["publisher"]) == 1
    assert d["publisher"][0]["sole"] == 1
    assert d["details"][0]["publisher"] == {HOST:0}


def test_text_copy_under_another_name_is_a_substitute_even_without_a_credit():
    rows = [report(1), report(2, "Gulf News", evidenceRole="shared")]
    d = audit([baseline(), edition(0,rows)])["dependence"]
    assert len(d["publisher"]) == 2
    assert all(not r.get("reduced") for r in d["publisher"])
    assert d["firstSupport"]["excluded"] == 1  # unmonitored second publisher


@pytest.mark.parametrize("reason,proof", [
    ("contested-or-withheld", {"contest":{"state":"active"}}),
    ("contested-or-withheld", {"withheld":True}), ("official",{"official":True}),
    ("unverified",{"independentCount":2}), ("unverified",{"contestChecked":False})])
def test_exclusions_are_reported_separately(reason, proof):
    feed, top = edition(0,[report(1)])
    feed["events"][0]["evidence"].update(proof)
    result = audit([(feed,top)])["dependence"]
    assert result["scope"] == {reason:1} and not result["publisher"]


def test_membership_requires_complete_versioned_reports_and_current_top():
    feed, top = edition(0,[report(1)])
    top.update(lastSuccessfulCheck=clock(-10))
    event = feed["events"][0]
    event.update(severity=2)
    result = audit([(feed,top)])["dependence"]
    assert not result["topChecked"] and result["details"][0]["top"] is None
    assert not result["details"][0]["priority"]
    event["evidenceSources"].append(["unseen","v"])
    assert audit([(feed,top)])["dependence"]["scope"] == {"unverified":1}
    event["evidenceSources"] = [["1","old"]]
    assert audit([(feed,top)])["dependence"]["scope"] == {"unverified":1}


def test_stale_or_unbound_history_never_reports_current_contributions():
    for patch in ({"curatedOnly":True}, {"heldTitleKeys":["x"]}, {"moderationRevision":"x"},
                  {"coverage":{"state":"partial"}}, {"coverage":{"state":"fresh","providerDegraded":True}}):
        feed,top = edition(0,[report(1)])
        feed.update(patch)
        assert audit([baseline(),(feed,top)]) == {"status":"unavailable"}
    assert audit([baseline(-60)]) == {"status":"unavailable"}
    feed,top = edition(0,[report(1)])
    assert s.audit(feed,top,([],[],{}),NOW) == {"status":"unavailable"}


def test_unknown_publisher_is_opaque_in_ci_and_local_links_are_optional():
    name = "Secret | publisher\n::warning::bad"
    rows = [report(1,name, reportingOrigin=name, recoveryFeed="private")]
    sample = [baseline(),edition(0,rows)]
    public = audit(sample,False)
    raw = json.dumps(public) + "\n".join(s.summary(public))
    for text in (name, "Secret", TITLE, "https://", "::warning::", "private"):
        assert text not in raw
    assert audit(sample)["dependence"]["details"][0]["links"] == [rows[0]["url"]]


def test_detection_excludes_retitles_revised_publications_and_gaps():
    first = edition(-20,[report(1,title="Original"),report(2),report(3)])
    later = edition(0,[report(1), report(2,t=clock(-22)),report(3),report(4,firstSeenAt=clock(-50))])
    traffic = audit([baseline(),first,later])["arrivals"]
    assert traffic["versions"] == 6 and traffic["timed"] == 2
    assert traffic["exclusions"] == {"no-baseline":1,"retitled-url":1,"changed-publication":1,"prior-arrival":1}
    assert audit([baseline(-60),later])["arrivals"]["exclusions"]["gap"] >= 1


def test_backup_activation_separates_initial_import_from_normal_delivery():
    key = wire.feed_key(wire.recovery.FEEDS[0])
    rows = [report(1,"Radio Tamazuj",recoveryFeed=key,recoveryArea="Sudan")]
    feed, top = edition(0,rows)
    prior = baseline()
    route = dict(recovery=dict(areas=["Sudan"]))
    feed["health"][key] = route
    for status in (dict(standby=True),dict(recovery=dict(areas=["Shipping"])),{}):
        prior[0]["health"][key] = status
        traffic = audit([prior,(feed,top)])["arrivals"]
        assert traffic["exclusions"]["backup-catch-up"] == 1 and not traffic["timed"]
    prior[0]["health"][key] = route
    assert audit([prior,(feed,top)])["arrivals"]["routes"]["direct-backup"]["timed"] == 1


def test_distribution_and_late_reporting_do_not_imply_first_incident():
    assert s.distribution([])["median"] is None and s.distribution([4]*9)["p90"] is None
    assert s.distribution([1,2,3,4,5,6,7,8,45,60]) == dict(timed=10, median=5.5, p90=45, over45=1)
    earlier = edition(-30,[report(1,t=clock(-50))])
    late = edition(0,[report(2,t=clock(-50))])
    result = audit([baseline(-60),earlier,late])["arrivals"]
    assert result["over45"] == 1 and result["late"][0]["earlierWording"]


def test_panel_suppresses_retitle_in_article_median_and_credits_earlier_wording():
    url = "https://www.dawn.com/news/123"
    panel = {"Dawn":[dict(title=TITLE,link=url,date=clock(-60))]}
    history = [baseline(-80),edition(-50,[report(1,title="Original",url=url,t=clock(-60)),
                                        report(2,t=clock(-60))]),edition(-30,[report(1,url=url,t=clock(-60))]),
               edition(0,[report(1,url=url,t=clock(-60))])]
    result = d.compare(panel,d.index(history,NOW),NOW)
    item = result["details"][0]
    assert item["earlierWording"] == clock(-50) and item["minutes"] == 30
    assert item["timingExclusion"] == "retitled-url" and item["limitedLookback"]
    assert not next(r for r in result["publishers"] if r["name"] == "Dawn")["timed"]


def test_ineligible_event_does_not_get_top_status_even_when_title_matches():
    feed,top = edition(0,[report(1)])
    feed["events"][0]["digestEligible"] = False
    assert not d.index([(feed,top)],NOW)[1][0]["stages"]
