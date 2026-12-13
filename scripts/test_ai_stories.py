from copy import deepcopy

from news_evidence import extract_update, prepare

DIRECT = {
    "url": "https://apnews.com/article/polling",
    "source": "Associated Press", "reportingOrigin": "AP", "eventKey": "poll",
    "title": "Libya election commission extends voter registration",
    "summary": "Libya's election commission extended voter registration through Sunday after receiving requests from several municipalities.",
    "t": "2026-12-11T06:00:00Z",
}
EVENT = {"key": "poll", "origin": "libya"}


def test_published_claim_is_an_exact_attributed_sentence():
    item, event = deepcopy((DIRECT, EVENT))
    prepare([item], [event])
    assert item["approvedUpdate"]["text"] == DIRECT["summary"]
    assert item["approvedUpdate"]["sourceId"] == item["sourceId"]
    assert item["approvedUpdate"]["sourceVersion"] == item["sourceVersion"]
    assert item["evidenceRevision"] == event["evidenceRevision"]


def test_summary_replaced_at_same_url_revises_event_and_marks_source():
    item, event = deepcopy((DIRECT, EVENT))
    prepare([item], [event])
    changed = dict(item, summary=item["summary"].replace("Sunday", "Monday"))
    revised = dict(event)
    prepare([changed], [revised], [item], [event], "2026-12-12T07:00:00Z")
    assert changed["sourceId"] == item["sourceId"]
    assert changed["sourceVersion"] != item["sourceVersion"]
    assert changed["correction"]["previousVersion"] == item["sourceVersion"]
    assert revised["evidenceRevision"] != event["evidenceRevision"]
    assert revised["materialRevision"] != event["materialRevision"]


def test_reorder_and_changed_lead_preserve_revision_but_withdrawal_changes_it():
    other = dict(DIRECT, url="https://apnews.com/article/another")
    a, b, event = deepcopy((DIRECT, other, EVENT))
    prepare([a, b], [event])
    reordered = dict(EVENT, title="A new lead title")
    prepare([b, a], [reordered], [a, b], [event])
    assert event["evidenceRevision"] == reordered["evidenceRevision"]
    after_hold = dict(EVENT)
    prepare([a], [after_hold], [a, b], [event])
    assert after_hold["evidenceRevision"] != event["evidenceRevision"]


def test_single_unambiguous_recluster_preserves_stable_id():
    a, event = deepcopy((DIRECT, EVENT))
    prepare([a], [event])
    updated, reclustered = dict(a, eventKey="new-root"), dict(EVENT, key="new-root")
    prepare([updated], [reclustered], [a], [event])
    assert reclustered["eventId"] == "poll"
    assert reclustered["aliases"] == ["new-root"]


def test_reject_unrelated_and_scoped_evidence():
    examples = [
        dict(DIRECT, url="https://www.jpost.com/middle-east/article-917911",
             title="Oil tanker struck near entrance to Strait of Hormuz, UKMTO says",
             summary="The US president said a naval blockade had denied Tehran billions in revenue."),
        dict(DIRECT, title="Gaza strikes kill three, officials say",
             summary="Health officials said eight had died in strikes since dawn in Gaza."),
        dict(DIRECT, title="Senate votes to end naval blockade",
             summary="The Senate vote ended the naval blockade and restrictions were lifted with immediate effect."),
        dict(DIRECT, title="إيران تنفي التقارير", summary="Iran confirmed the reports concerning the incident in the Gulf."),
        dict(DIRECT, url="https://apnews.com/live/mena", summary=DIRECT["summary"]),
        dict(DIRECT, summary="Read more for the latest on Libya's election commission and voter registration."),
        dict(DIRECT, summary="Libya election commission extended voter registration through Sunday after an earlier announcement…"),
    ]
    assert all(not extract_update(row)[0] for row in examples)


def test_market_excerpt_retains_direction_number_unit_and_period():
    report = dict(DIRECT, title="Brent crude oil rises 2% on supply concerns",
                  summary="Brent crude oil rose 2% on supply concerns in Friday's session as traders assessed shipments.")
    assert extract_update(report)[0] == report["summary"]
    assert not extract_update(dict(report, summary=report["summary"].replace("rose", "fell")))[0]
    assert not extract_update(dict(report, summary=report["summary"].replace("2%", "2 million")))[0]


def test_rolling_expiry_and_duplicate_wire_copy_do_not_create_material_updates():
    first, event = deepcopy((DIRECT, EVENT))
    prepare([first], [event])
    copy = dict(DIRECT, url="https://apnews.com/article/another-syndication")
    refreshed = dict(EVENT)
    prepare([first, copy], [refreshed], [first], [event])
    assert refreshed["materialRevision"] == event["materialRevision"]
    prepare([copy], [refreshed], [first, copy], [event])
    assert refreshed["materialRevision"] == event["materialRevision"]


def test_direct_regional_excerpt_requires_same_action_and_publisher_host():
    report = dict(DIRECT, title="Iraq approves new investment agreement",
                  summary="Iraq approves a new investment agreement with Jordan covering transport and electricity exports.")
    for host in ("www.kurdistan24.net", "saudigazette.com.sa", "syrianobserver.com"):
        direct = dict(report, url=f"https://{host}/article")
        assert extract_update(direct)[0] == report["summary"]
        assert not extract_update(dict(direct, url=f"https://{host}.example.org/article"))[0]
        assert not extract_update(dict(direct, label="state"))[0]
        assert not extract_update(dict(direct, contentOnly=True))[0]
        opposite = dict(direct, summary=report["summary"].replace("approves", "rejects"))
        assert extract_update(opposite) == ("", "conflicting-action")


def test_story_excerpt_scope_and_mixed_roundups():
    from digest_quality import conflict
    from news_evidence import scoped_updates
    assert conflict("Saudi coalition downs drone near Riyadh", "Saudi coalition intercepts missiles near Riyadh")
    assert not conflict("Saudi coalition downs drone near Riyadh", "Saudi coalition intercepts UAV near Riyadh")
    assert not extract_update(dict(DIRECT, summary=DIRECT["summary"].replace("extended", "=extended")))[0]
    assert not extract_update(dict(DIRECT, summary="Libya election commission extends voter registration as Spain faces flooding and Canada announces tariff changes."))[0]
    row = dict(DIRECT)
    event = dict(EVENT, title="Libya commission opens candidate nominations")
    prepare([row], [event])
    assert row["approvedUpdate"]
    assert not scoped_updates([row], [event], "")
    assert scoped_updates([row], [dict(event,title=row["title"])], "") == [row]
