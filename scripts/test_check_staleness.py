import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_staleness as cs

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)


def stamp(delta):
    return (NOW - delta).strftime("%Y-%m-%dT%H:%M:%SZ")


def write(path, doc):
    path.write_text(json.dumps(doc), encoding="utf8")
    return path


def test_fresh_stale_missing_and_future(tmp_path):
    limit = timedelta(minutes=90)
    assert cs.check("f", write(tmp_path / "a.json", {"lastSuccessfulCheck": stamp(timedelta(minutes=20))}), ("lastSuccessfulCheck",), limit, NOW) is None
    assert "limit 90" in cs.check("f", write(tmp_path / "b.json", {"lastSuccessfulCheck": stamp(timedelta(hours=3))}), ("lastSuccessfulCheck",), limit, NOW)
    assert "valid timestamp" in cs.check("f", write(tmp_path / "c.json", {}), ("lastSuccessfulCheck",), limit, NOW)
    assert "cannot read" in cs.check("f", tmp_path / "missing.json", ("lastSuccessfulCheck",), limit, NOW)
    assert "future" in cs.check("f", write(tmp_path / "d.json", {"lastSuccessfulCheck": stamp(-timedelta(hours=5))}), ("lastSuccessfulCheck",), limit, NOW)


def write_all(root, **override):
    """A complete, fresh data directory; keyword arguments replace one file's document."""
    (root / "data").mkdir(exist_ok=True)
    ago = lambda **kw: stamp(timedelta(**kw))
    docs = {
        "feed": {"lastSuccessfulCheck": ago(minutes=10)},
        "desk": {"asOf": ago(hours=5), "cols": {
            "snapshot": [["latest", {"asOf": ago(hours=5), "chokepointsAssessedAt": ago(hours=20)}]],
            "profiles": [["AE", {"assessedAt": ago(days=2)}], ["SA", {"asOf": "27 Nov 2026"}]],
            "context": [["theatres", {"theatres": {"gulf": {"assessedAt": ago(days=3)}}}]],
            "scorecards": [["latest", {"asOf": ago(days=3)}]],
            "scenarios": [["iran", {"asOf": ago(hours=20)}], ["redsea", {"asOf": ago(hours=20)}]],
            "briefs": [["2026-12-06", {"date": "2026-12-06"}], ["2026-12-05", {"date": "2026-12-05"}]],
        }},
        "situation": {"checkedAt": ago(minutes=20)},
        "signals": {"sources": [{"checked": ago(hours=1)}]},
        "portwatch": {"checked": ago(hours=1), "through": ago(days=3)},
        "research": {"checkedAt": ago(hours=1)},
        "tv": {"updated": ago(hours=2)},
        "calendar": {"checkedAt": ago(hours=3)},
        "commodities": {"series": [{"id": "brent", "lastSuccessAt": ago(hours=4)}]},
        "theatre-levels": {"generatedAt": ago(hours=5)},
        "ai-brief": {"generatedAt": ago(hours=5)},
    }
    docs.update(override)
    for name, doc in docs.items():
        write(root / "data" / f"{name}.json", doc)
    return docs


def test_main_exit_codes(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cs, "ROOT", tmp_path)
    docs = write_all(tmp_path)
    assert cs.main(NOW) == 0
    # The desk counts as written when its newest Gemini section was; its own asOf no longer moves.
    old = stamp(timedelta(days=5))
    cols = dict(docs["desk"]["cols"], snapshot=[["latest", {"asOf": old, "chokepointsAssessedAt": stamp(timedelta(hours=5))}]])
    write_all(tmp_path, desk={"asOf": old, "cols": cols})
    assert cs.main(NOW) == 1
    assert "data/desk.json:" in capsys.readouterr().out
    write_all(tmp_path)
    write_all(tmp_path, feed={"lastSuccessfulCheck": stamp(timedelta(hours=4))})
    assert cs.main(NOW) == 1


def test_scenario_set_and_snapshot_dates_are_checked_on_their_own(tmp_path, monkeypatch, capsys):
    """desk.json can look fresh (a new regional snapshot) while one scenario set keeps an old assessment date."""
    monkeypatch.setattr(cs, "ROOT", tmp_path)
    cols = {
        "snapshot": [["latest", {"asOf": stamp(timedelta(hours=2))}]],
        "scenarios": [["iran", {"asOf": stamp(timedelta(hours=10))}], ["redsea", {"asOf": stamp(timedelta(days=4))}]],
    }
    write_all(tmp_path, desk={"asOf": stamp(timedelta(hours=1)), "cols": cols})
    assert cs.main(NOW) == 1
    out = capsys.readouterr().out
    assert "scenarios.redsea" in out and "scenarios.iran" not in out
    cols["scenarios"][1][1]["asOf"] = stamp(timedelta(hours=30))
    cols["snapshot"][0][1]["asOf"] = stamp(timedelta(days=2))
    write_all(tmp_path, desk={"asOf": stamp(timedelta(hours=1)), "cols": cols})
    assert cs.main(NOW) == 1
    assert "snapshot" in capsys.readouterr().out


def test_other_collectors_are_covered(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cs, "ROOT", tmp_path)
    for name, doc in (("situation", {"checkedAt": stamp(timedelta(hours=9))}),
                      ("commodities", {"series": [{"id": "brent", "lastSuccessAt": stamp(timedelta(days=4))}]}),
                      ("theatre-levels", {"generatedAt": stamp(timedelta(days=3))})):
        write_all(tmp_path, **{name: doc})
        assert cs.main(NOW) == 1
        assert f"data/{name}.json" in capsys.readouterr().out


def test_date_only_values_count_to_the_end_of_the_day(tmp_path):
    same_day = write(tmp_path / "a.json", {"asOf": "2026-12-06"})
    assert cs.check("d", same_day, ("asOf",), timedelta(hours=48), NOW) is None
    assert cs.parse_time("6 Dec 2026", NOW) == NOW.replace(hour=12)
    old = write(tmp_path / "b.json", {"asOf": "3 Dec 2026"})
    assert "limit 2880" in cs.check("d", old, ("asOf",), timedelta(hours=48), NOW)


def test_real_data_files_have_a_parseable_timestamp():
    root = Path(cs.__file__).resolve().parent.parent / "data"
    assert newest_ok(root / "feed.json", ("lastSuccessfulCheck",))
    assert newest_ok(root / "desk.json", ("asOf", "updated"))
    for name, keys in (("situation", ("checkedAt",)), ("research", ("checkedAt",)), ("tv", ("updated",)), ("calendar", ("checkedAt",)),
                       ("theatre-levels", ("generatedAt",)), ("ai-brief", ("generatedAt",))):
        assert newest_ok(root / f"{name}.json", keys), name


def newest_ok(path, keys):
    return cs.newest(json.loads(path.read_text(encoding="utf8")), keys) is not None

def test_recent_attempt_does_not_mask_stale_source_data(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cs, "ROOT", tmp_path)
    write_all(tmp_path, signals={"asOf": stamp(timedelta()), "sources": []},
              portwatch={"checked": stamp(timedelta()), "through": stamp(timedelta(days=12))})
    assert cs.main(NOW) == 1
    report = capsys.readouterr().out
    assert "data/signals.json" in report and "PortWatch, newest day" in report


def test_story_index_is_checked_once_it_exists(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cs, "ROOT", tmp_path)
    write_all(tmp_path)
    assert cs.main(NOW) == 0                      # no news.json yet: the page falls back to feed.json
    write(tmp_path / "data" / "news.json", {"lastSuccessfulCheck": stamp(timedelta(minutes=10))})
    assert cs.main(NOW) == 0
    write(tmp_path / "data" / "news.json", {"lastSuccessfulCheck": stamp(timedelta(hours=5))})
    assert cs.main(NOW) == 1
    assert "data/news.json:" in capsys.readouterr().out


def test_assessments_do_not_inherit_file_freshness(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cs, "ROOT", tmp_path)
    doc = write_all(tmp_path)["desk"]
    doc["cols"]["snapshot"][0][1]["updated"] = stamp(timedelta(hours=9))
    for value in (None, "2026-02-31", stamp(timedelta(days=8))):
        doc["cols"]["scorecards"][0][1]["asOf"] = value
        write_all(tmp_path, desk=doc)
        assert cs.main(NOW) == 1
        out = capsys.readouterr().out
        assert "scorecards.latest" in out and "snapshot" in out


def test_missed_daily_brief_is_flagged(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cs, "ROOT", tmp_path)
    docs = write_all(tmp_path)
    cols = dict(docs["desk"]["cols"], briefs=[["2026-12-04", {"date": "2026-12-04"}]])
    write_all(tmp_path, desk=dict(docs["desk"], cols=cols))
    assert cs.main(NOW) == 1
    assert "daily brief" in capsys.readouterr().out


def test_report_file_lists_problems_or_is_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(cs, "ROOT", tmp_path)
    report = tmp_path / "report.md"
    monkeypatch.setenv("STALENESS_REPORT", str(report))
    docs = write_all(tmp_path)
    assert cs.main(NOW) == 0 and report.read_text() == ""
    write_all(tmp_path, feed={"lastSuccessfulCheck": stamp(timedelta(hours=4))})
    assert cs.main(NOW) == 1 and report.read_text().startswith("- data/feed.json")


LINE = "- data/feed.json: last updated 2026-12-01T00:00:00+00:00 ({} minutes ago, limit 90)\n"


def test_an_alert_is_sent_for_something_new_and_then_once_a_day():
    fail, marker = cs.alert(LINE.format(999), "", NOW)
    assert fail
    body = lambda text: "The hourly check found\n\n" + LINE.format(999) + "\nupdates itself\n" + text
    sent = 0
    for hour in range(1, 48):   # the same problem, an hour older each time
        fail, marker = cs.alert(LINE.format(999 + 60 * hour), body(marker), NOW + timedelta(hours=hour))
        sent += fail
    assert sent == 1
    # A second problem is news, and restarts the day for both.
    both = LINE.format(5) + "- Worker refresh is late: 3 of 5 jobs\n"
    later = NOW + timedelta(hours=49)
    fail, marker = cs.alert(both, body(marker), later)
    assert fail and not cs.alert(both.replace("3 of 5", "4 of 5"), body(marker), later + timedelta(hours=20))[0]


def test_a_problem_that_comes_and_goes_does_not_alert_each_time():
    other = "- source maize (data/commodities.json): last updated 2026-12-01T00:00:00+00:00 (9 minutes ago, limit 5)\n"
    _, marker = cs.alert(LINE.format(1) + other, "", NOW)
    fail, marker = cs.alert(LINE.format(1), marker, NOW + timedelta(hours=1))
    assert not fail and not cs.alert(LINE.format(1) + other, marker, NOW + timedelta(hours=2))[0]


def test_an_unreadable_marker_alerts_and_different_reviews_are_told_apart():
    for broken in ("<!-- alerted {nope} -->", '<!-- alerted {"a": 3} -->', '<!-- alerted {"data/feed.json": "2999-01-01T00:00:00+00:00"} -->'):
        assert cs.alert(LINE.format(1), broken, NOW)[0]
    keys = {cs.problem_key(f"- data/desk.json scenarios.{name}: last updated 2026-12-01 (1 minutes ago, limit 2)") for name in ("iran", "redsea")}
    assert len(keys) == 2


def test_brief_odds_that_disagree_with_the_scenarios_fail(tmp_path, monkeypatch):
    import check_staleness as C
    desk = {"cols": {"scenarios": [["iran", {"history": [{"p": {"base": 46}}],
                                             "cases": [{"id": "base", "name": "Armed stalemate", "prob": 51}]}]],
                     "briefs": [["2026-12-23", {"keyJudgments": [{"t": "Armed stalemate holds at 46%."}]}]]}}
    (tmp_path / "desk.json").write_text(json.dumps(desk))
    found = C.consistency_checks(tmp_path, datetime(2026, 12, 23, tzinfo=timezone.utc))
    assert found == ["figures disagree: Armed stalemate: brief says 46%, scenarios say 51%"]


def test_ai_brief_panel_odds_are_checked_too(tmp_path):
    import check_staleness as C
    desk = {"cols": {"scenarios": [["iran", {"history": [{"p": {"base": 46}}],
                                             "cases": [{"id": "base", "name": "Armed stalemate", "prob": 51}]}]],
                     "briefs": [["2026-12-23", {"keyJudgments": [{"t": "Armed stalemate holds at 51%."}]}]]}}
    (tmp_path / "desk.json").write_text(json.dumps(desk))
    (tmp_path / "ai-brief.json").write_text(json.dumps({"brief": {"keyJudgments": [{"t": "Armed stalemate holds at 46%."}]}}))
    found = C.consistency_checks(tmp_path, datetime(2026, 12, 23, tzinfo=timezone.utc))
    assert found == ["figures disagree: AI daily brief panel: Armed stalemate: brief says 46%, scenarios say 51%"]


def test_one_failed_source_is_reported_while_the_others_answer(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cs, "ROOT", tmp_path)
    report = tmp_path / "report.md"
    monkeypatch.setenv("STALENESS_REPORT", str(report))
    fresh, old = stamp(timedelta(minutes=20)), stamp(timedelta(days=5))
    failing = {
        "situation": {"checkedAt": fresh, "sources": {"ukmto": {"lastSuccessAt": fresh}, "ofac": {"lastSuccessAt": old}}},
        "signals": {"sources": [{"name": "Bellingcat", "kind": "social", "checked": old}, {"name": "Bellingcat", "kind": "web", "checked": fresh}]},
        "calendar": {"checkedAt": fresh, "sources": {"fed": {"checkedAt": fresh}, "opec": {"checkedAt": old}}},
        "research": {"checkedAt": fresh, "sources": [{"name": "Chatham House", "lastSuccessfulCheck": old}]},
        "commodities": {"series": [{"id": "brent", "lastSuccessAt": fresh}, {"id": "maize", "lastSuccessAt": old}]}}
    for name, doc in failing.items():
        write_all(tmp_path, **{name: doc})
        assert cs.main(NOW) == 1, name
        assert report.read_text().count("- source ") == 1
    # The same source failing again shares the open alert; another one is news.
    current = report.read_text()
    marker = cs.alert(current, "", NOW)[1]
    assert not cs.alert(current, marker, NOW)[0] and cs.alert(current.replace("maize", "wheat"), marker, NOW)[0]


def test_quotes_freight_and_gps_are_checked_once_they_exist(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cs, "ROOT", tmp_path)
    write_all(tmp_path)
    (tmp_path / "data" / "layers").mkdir()
    old = stamp(timedelta(days=30))
    for name, doc in (("market-quotes", {"BZ": {"checkedAt": old}}), ("shipping", {"rates": [{"asOf": old}]}), ("layers/gps", {"generatedAt": old})):
        path = tmp_path / "data" / f"{name}.json"
        write(path, doc)
        assert cs.main(NOW) == 1 and f"data/{name}.json" in capsys.readouterr().out
        path.unlink()


def test_every_limit_catches_a_dead_collector(tmp_path, monkeypatch, capsys):
    """Each file frozen for ten days is reported by name, so loosening one limit by mistake fails here."""
    monkeypatch.setattr(cs, "ROOT", tmp_path)
    old = stamp(timedelta(days=10, hours=1))
    for name, doc in {"feed": {"lastSuccessfulCheck": old}, "situation": {"checkedAt": old}, "signals": {"sources": [{"checked": old}]},
                      "portwatch": {"checked": old, "through": stamp(timedelta(days=3))}, "research": {"checkedAt": old}, "tv": {"updated": old},
                      "calendar": {"checkedAt": old}, "commodities": {"series": [{"lastSuccessAt": old}]},
                      "theatre-levels": {"generatedAt": old}, "ai-brief": {"generatedAt": old}}.items():
        write_all(tmp_path, **{name: doc})
        assert cs.main(NOW) == 1, name
        assert f"data/{name}.json: last updated" in capsys.readouterr().out
    write_all(tmp_path, portwatch={"checked": stamp(timedelta(hours=1)), "through": old})
    assert cs.main(NOW) == 1 and "PortWatch, newest day" in capsys.readouterr().out


def test_the_worker_is_checked_for_stopped_refreshes(monkeypatch):
    fresh = {"at": stamp(timedelta(minutes=10)), "failed": 0, "total": 4}

    def checks(aircraft=(200, {"ac": []}), limit=cs.WORKER_LIMIT, **health):
        replies = {"/health": (200, {"refresh": True, "lastDispatch": fresh, **health}), "/adsb/mil": aircraft}
        monkeypatch.setattr(cs, "worker_answer", lambda url: replies[url.removeprefix("https://w.example")])
        return cs.worker_checks("https://w.example", NOW, limit)
    assert checks() == ([], [])
    assert "limit 50 minutes" in checks(lastDispatch={**fresh, "at": stamp(timedelta(hours=2))})[0][0]
    # One missed start is enough for the backup, but not for an alert.
    late = {**fresh, "at": stamp(timedelta(minutes=17))}
    assert checks(lastDispatch=late)[0] == [] and "limit 16 minutes" in checks(lastDispatch=late, limit=cs.ONE_START)[0][0]
    assert checks(lastDispatch={**fresh, "at": stamp(timedelta(minutes=15, seconds=10))}, limit=cs.ONE_START)[0] == []
    assert "unknown time" in checks(lastDispatch=None)[0][0]
    assert "expired" in checks(lastDispatch={**fresh, "failed": 4})[0][0]
    assert checks(lastDispatch={**fresh, "failed": 1})[0] == []        # one refused job is not an outage
    assert "no GitHub token" in checks(refresh=False)[0][0]
    problems, notices = checks(aircraft=(502, None))
    assert problems == [] and "502" in notices[0]
    monkeypatch.setattr(cs, "worker_answer", lambda url: (0, None))
    assert "does not answer" in cs.worker_checks("https://w.example", NOW)[0][0]


def test_the_watch_is_checked_for_its_wait_timer(tmp_path, monkeypatch, capsys):
    path = tmp_path / "watch.json"

    def run(created, minutes=None):
        began = NOW - timedelta(minutes=created)
        ended = minutes is not None
        return {"created_at": began.isoformat(), "updated_at": (began + timedelta(minutes=minutes or 0)).isoformat(), "conclusion": "success" if ended else None}

    def found(*runs):
        path.write_text(json.dumps(runs))
        return cs.watch_checks(path, NOW)
    assert found(run(2), run(17), run(32, 17.5)) == ([], [])           # two waiting, one that waited
    assert "waited 0 minutes" in found(run(2, 0.5))[0][0]              # no timer, so it ended at once
    assert "waited 0 minutes" in found(run(2), run(17, 0.5), run(32, 17.5))[0][0]
    assert "waited 170 minutes" in found(run(2), run(180, 170.5))[0][0]
    assert "limit 90 minutes" in found(run(95, 17.5))[0][0]
    assert found(run(2)) == ([], [])
    assert found() == ([], ["Backup watch has not run yet"])
    path.write_text("")
    assert cs.watch_checks(path, NOW)[0] == [] and "could not be read" in cs.watch_checks(path, NOW)[1][0]
    # While the Worker is down it leaves none behind, and that is one problem, not two.
    found(run(200, 17.5))
    monkeypatch.setenv("CHECK_WATCH", str(path))
    monkeypatch.setenv("CHECK_WORKER", "https://w.example")
    for problems, expected in (([], True), (["Worker /health does not answer"], False)):
        monkeypatch.setattr(cs, "worker_checks", lambda base, now: (list(problems), []))
        cs.main(NOW)
        assert ("Backup watch last ran" in capsys.readouterr().out) is expected


def test_a_job_that_keeps_failing_is_reported(tmp_path):
    path = tmp_path / "jobs.json"

    def found(*results):
        path.write_text(json.dumps([{"name": "News comparison", "url": "https://x/1", "runs": [{"conclusion": r} for r in results]}]))
        return cs.job_checks(path)[0]
    assert "News comparison has failed in each of its last 3 runs" in found("failure", "timed_out", "failure", "success")[0]
    assert "failed" in found("cancelled", "failure", "skipped", "failure", "failure")[0]
    assert found("failure", "failure", "success") == found("success", "failure", "failure", "failure") == found("failure", "failure") == []
    first, later = found("failure", "failure", "failure")[0], "Failing job: News comparison has failed in each of its last 3 runs. See https://x/2"
    assert cs.problem_key(first) == cs.problem_key(later)   # one email, not one for each new run
    path.unlink()
    assert cs.job_checks(path) == ([], ["The recent runs of the jobs could not be read, so a failing job would not show"])


def test_feeds_that_answer_but_say_nothing_new(tmp_path):
    day = lambda n: stamp(timedelta(days=n))
    rows = {
        "a": {"name": "Abandoned", "fails": 0, "lastOk": day(0), "latestPublishedAt": day(108)},
        "b": {"name": "Weekly", "fails": 0, "lastOk": day(0), "latestPublishedAt": day(12)},
        "c": {"name": "Refused", "fails": 40, "lastOk": day(11), "latestPublishedAt": None},
        "d": {"name": "Refused, backup works", "fails": 40, "lastOk": day(11), "fallback": {"status": "ok"}},
        "e": {"name": "One bad run", "fails": 1, "lastOk": day(0), "latestPublishedAt": day(108)},
        "f": {"name": "Reserve", "standby": True, "latestPublishedAt": day(200)},
        "g": "not a feed",
    }
    write(tmp_path / "feed.json", {"health": rows})
    notices = cs.silent_feeds(tmp_path, NOW)
    assert [n.split(":")[0] for n in notices] == ["Abandoned", "Refused"]
    assert cs.silent_feeds(tmp_path / "missing", NOW) == []


def test_one_silent_government_is_noticed_while_the_other_answers(tmp_path):
    row = lambda us, uk: {"us": {"checkedAt": stamp(timedelta(hours=us))}, "uk": {"checkedAt": stamp(timedelta(hours=uk))}}
    write(tmp_path / "travel-advice.json", {"checkedAt": stamp(timedelta(0)), "countries": {"AE": row(80, 1), "SA": row(90, 1), "QA": {}}})
    found = cs.source_checks(tmp_path, NOW)
    assert len(found) == 1 and "US travel advice" in found[0]
    late = lambda days: {"checkedAt": stamp(timedelta(days=days))}
    write(tmp_path / "travel-advice.json", {"checkedAt": stamp(timedelta(0)), "countries": {"AE": {**row(1, 1), "ca": late(16), "alerts": late(3)},
                                                                                            "SA": {"alerts": {"items": [], "since": stamp(timedelta(days=11))}}}})
    assert [n.split(" (")[0] for n in cs.source_checks(tmp_path, NOW)] == ["source US embassy alerts", "source US embassy alerts, SA"]
    write(tmp_path / "travel-advice.json", {"checkedAt": stamp(timedelta(0)), "countries": {"AE": {"ca": late(31)}}})
    assert [n.split(" (")[0] for n in cs.source_checks(tmp_path, NOW)] == ["source Canada's travel advice"]


def test_what_a_source_says_has_its_own_age_limit_with_an_early_warning(tmp_path):
    day = lambda n: (NOW - timedelta(days=n)).date().isoformat()
    # Checked a minute ago, but the tracker's newest day is old.
    write(tmp_path / "portwatch.json", {"checked": stamp(timedelta(minutes=1)), "through": day(4), "fujairah": {"through": day(7)}, "oilOut": {"through": day(5)},
                                          **{key: {"through": day(1)} for key in ("crossings", "gasOut", "dryCargo", "babCrossings")}})
    write(tmp_path / "commodities.json", {"series": [
        {"id": "brent", "title": "Brent", "lastSuccessAt": stamp(timedelta(hours=1)), "frequency": "Daily", "observations": [[day(20), 1]]},
        {"id": "rice", "title": "Rice", "lastSuccessAt": stamp(timedelta(hours=60)), "frequency": "Monthly", "observations": [[day(50), 1]]}]})
    write(tmp_path / "research.json", {"items": [{"org": "RUSI", "date": day(90)}, {"org": "RUSI", "date": day(60)}, {"org": "INSS", "date": day(3)}]})
    notices = []
    problems = cs.source_checks(tmp_path, NOW, notices)
    assert [p.split(" (")[0] for p in problems] == ["source Fujairah loadings, newest day", "source Brent, newest reading"]
    assert [n.split(" (")[0] for n in notices] == ["source rice", "source Hormuz oil, newest day", "source RUSI, newest publication"]
    # A repeat of the same silence stays in the open incident instead of raising a new one.
    report = "- " + problems[0]
    assert not cs.alert(report, cs.alert(report, "", NOW)[1], NOW)[0]


def test_an_early_warning_is_no_failure(tmp_path):
    write(tmp_path / "portwatch.json", {"fujairah": {"through": (NOW - timedelta(days=5)).date().isoformat()}})
    assert cs.source_checks(tmp_path, NOW) == []


def test_an_empty_ai_account_is_named_until_a_reply_comes_back(tmp_path):
    usage = tmp_path / "ai-usage"
    usage.mkdir()
    write(usage / "facts.json", {"refusedSince": stamp(timedelta(hours=7)), "lastReply": stamp(timedelta(hours=9))})
    write(usage / "ai_drafts.json", {"refusedSince": stamp(timedelta(hours=6))})
    write(usage / "story_notes.json", {"days": {}})
    found = cs.credit_checks(tmp_path)
    assert len(found) == 1 and stamp(timedelta(hours=7))[:16] in found[0]
    write(usage / "story_notes.json", {"lastReply": stamp(timedelta(hours=1))})
    assert cs.credit_checks(tmp_path) == []
    assert cs.credit_checks(tmp_path / "none") == []


def test_a_refusing_opec_is_an_incident_only_once_its_held_meeting_has_passed(tmp_path):
    calendar = lambda day: {"sources": {"opec": {"checkedAt": stamp(timedelta(days=25))}}, "items": [{"id": "opec-ministerial-43", "date": day}]}
    notices = []
    write(tmp_path / "calendar.json", calendar("2999-06-06"))
    assert cs.source_checks(tmp_path, NOW, notices) == [] and "opec, held date" in notices[0]
    write(tmp_path / "calendar.json", calendar("2020-06-06"))
    assert "source opec (" in cs.source_checks(tmp_path, NOW)[0]
    write(tmp_path / "calendar.json", {"sources": {}, "items": [{"id": "opec-ministerial-43", "date": "2999-06-06"}]})
    assert cs.source_checks(tmp_path, NOW) == []   # an odd file must not stop the whole check


def test_an_old_credit_note_does_not_hide_or_date_a_second_outage(tmp_path):
    usage = tmp_path / "ai-usage"
    usage.mkdir()
    write(usage / "weekly.json", {"refusedSince": stamp(timedelta(days=9))})   # has not run since the first outage
    write(usage / "facts.json", {"lastReply": stamp(timedelta(days=2)), "refusedSince": stamp(timedelta(hours=3))})
    found = cs.credit_checks(tmp_path)
    assert stamp(timedelta(hours=3))[:16] in found[0]
    same = "- " + found[0]
    marker = cs.alert(same, "", NOW)[1]
    write(usage / "facts.json", {"lastReply": stamp(timedelta(days=2)), "refusedSince": stamp(timedelta(hours=1))})
    assert not cs.alert("- " + cs.credit_checks(tmp_path)[0], marker, NOW)[0]   # the same account, still refusing


def test_a_listed_source_without_a_date_is_a_notice(tmp_path):
    write(tmp_path / "research.json", {"sources": [{"name": "INSS", "lastSuccessfulCheck": stamp(timedelta(hours=1))},
                                                     {"name": "Carnegie", "status": "directory"}], "items": []})
    notices = []
    assert cs.source_checks(tmp_path, NOW, notices) == []
    assert notices == ["source INSS, newest publication (data/research.json): no date, so never read or missing"]


def test_a_missed_fatf_plenary_is_reported(tmp_path):
    write(tmp_path / "fatf.json", {"nextPlenary": "2027-02"})
    asks = lambda now: cs.fatf_checks(tmp_path, now)
    assert asks(datetime(2027, 2, 27, tzinfo=timezone.utc)) == []
    assert "2027-02 plenary" in asks(datetime(2027, 3, 10, tzinfo=timezone.utc))[0]


def test_the_fatf_file_names_only_countries_on_the_page():
    root = Path(__file__).resolve().parent.parent
    fatf = json.loads((root / "data/fatf.json").read_text(encoding="utf8"))
    countries = json.loads((root / "data/travel-advice.json").read_text(encoding="utf8"))["countries"]
    assert set(fatf["countries"]) == set(countries)   # each is looked up, also those on neither list
    datetime.strptime(fatf["nextPlenary"], "%Y-%m")
    assert all(row["list"] in {*fatf["sources"], "neither"} for row in fatf["countries"].values())
    assert all(url.startswith("https://www.fatf-gafi.org/") for url in fatf["sources"].values())


def test_the_bypass_routes_ask_to_be_checked_again(tmp_path):
    assert cs.bypass_checks(tmp_path, NOW) == []
    write(tmp_path / "bypass-routes.json", {"checkedOn": "2026-12-25"})
    assert cs.bypass_checks(tmp_path, datetime(2027, 2, 1, tzinfo=timezone.utc)) == []
    assert "25 December 2026" in cs.bypass_checks(tmp_path, datetime(2027, 3, 1, tzinfo=timezone.utc))[0]


def test_the_bab_el_mandeb_figures_ask_to_be_checked_again_and_have_sources(tmp_path):
    write(tmp_path / "bab-exposure.json", {"checkedOn": "2026-12-28"})
    assert cs.bypass_checks(tmp_path, datetime(2027, 2, 1, tzinfo=timezone.utc)) == []
    assert "28 December 2026" in cs.bypass_checks(tmp_path, datetime(2027, 3, 15, tzinfo=timezone.utc))[0]
    table = json.loads((Path(__file__).resolve().parent.parent / "data/bab-exposure.json").read_text(encoding="utf8"))
    assert all(row["source"][1].startswith("https://") for row in [table["oil"], *table["countries"]])
    assert all(row["period"] and row["measure"] and row["usual"] > 0 for row in table["countries"] if "now" in row)


def test_every_bypass_route_has_a_source_and_no_undated_flow():
    routes = [r for g in json.loads((Path(__file__).resolve().parent.parent / "data/bypass-routes.json").read_text(encoding="utf8"))["groups"] for r in g["routes"]]
    assert len(routes) == 6
    assert all(r["sources"] and all(url.startswith("https://") for _, url in r["sources"]) for r in routes)
    assert all(r["asOf"] or r["now"] == "No recent figure found" for r in routes)


def test_a_day_without_a_brief_is_flagged_even_after_a_late_rewrite(tmp_path):
    (tmp_path / "ai-brief.json").write_text(json.dumps({"generatedAt": "2026-12-26T18:09:00Z", "brief": {"date": "2026-12-26"}}))
    at = lambda hour: datetime(2026, 12, 27, hour, tzinfo=timezone.utc)
    assert cs.brief_day(tmp_path, at(7)) == []
    assert cs.brief_day(tmp_path, at(8)) == ["data/ai-brief.json: no brief for today; the newest is for 2026-12-26"]
