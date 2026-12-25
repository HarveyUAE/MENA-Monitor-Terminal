import json
from datetime import datetime, timedelta, timezone

import pytest

import deep_brief as deep
import facts
import refresh_risk as risk
from ai_drafts import DraftError, NoReply, iso

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
WRITTEN = iso(NOW - timedelta(hours=6))
TANKER = "The tanker Shinas was struck by a missile off Fujairah. Two crew were hurt."


def row(i, title, hours=2, grade="A2", publisher="Reuters", theatre="hormuz", label="wire"):
    return {"id": i, "title": title, "note": "", "publisher": publisher, "origin": publisher, "grade": grade, "label": label,
            "publishedAt": iso(NOW - timedelta(hours=hours)), "url": f"https://example.com/{i}", "theatre": theatre}


ROWS = [row(1, "UKMTO says tanker Shinas suffered an engine fire off Fujairah, not an attack", publisher="UKMTO", grade="A1", label="official"),
        row(2, "Tanker Shinas struck by missile off Fujairah", hours=9),
        row(3, "Channel says 40 ships burned off Fujairah", publisher="Channel X", grade="D4", label="partisan")]


def fact(**extra):
    return {"theatre": "hormuz", "topic": "Shinas fire", "status": "corrected", "refs": [1, 2], "before": "Struck by a missile.",
            "now": "UKMTO says the tanker Shinas had an engine fire off Fujairah and was not attacked.", **extra}


def conflict(**extra):
    return {"where": "theatre:hormuz", "key": "line", "textAt": WRITTEN, "kind": "reversed", "fact": "f1",
            "quote": "Shinas was struck by a missile", "now": "The tanker Shinas had an engine fire.", "changedAt": iso(NOW - timedelta(hours=2)),
            "refs": [{"title": "t", "url": "https://example.com/1", "publisher": "UKMTO"}], "at": iso(NOW), "since": iso(NOW), **extra}


def store(*conflicts, hours=0, rows=()):
    return {"version": facts.VERSION, "generatedAt": iso(NOW - timedelta(hours=hours)), "facts": list(rows), "conflicts": list(conflicts)}


def desk():
    return {"cols": {
        "snapshot": [["latest", {"theatres": {"hormuz": {"line": TANKER, "assessedAt": WRITTEN}}}]],
        "scenarios": [["iran", {"currentState": "Talks go on. The truce holds.", "assessedAt": WRITTEN}]],
        "briefs": [["2026-12-23", {"title": "Old", "updates": [1]}],
                   ["2026-12-24", {"title": "Tanker struck", "bottomLine": TANKER, "generatedAt": WRITTEN, "keyJudgments": [{"t": "More strikes are likely."}],
                                   "implications": {"investors": ["Premiums could rise."]}, "watch": ["The truce deadline."]}]]}}


def line_of(doc):
    return doc["cols"]["snapshot"][0][1]["theatres"]["hormuz"]["line"]


def test_a_fact_must_rest_on_its_reports():
    kept, refused = facts.read_facts([
        fact(), fact(topic="Count", now="UKMTO says 12 tankers burned off Fujairah."), fact(topic="No reports", refs=[99]),
        fact(topic="One weak source", status="confirmed", now="Channel X says 40 ships burned off Fujairah.", before="", refs=[3])], ROWS)
    assert [(f["topic"], f["status"]) for f in kept] == [("Shinas fire", "corrected"), ("One weak source", "claimed")]
    assert kept[0]["changedAt"] == ROWS[0]["publishedAt"] and len(refused) == 2
    # The same matter keeps its id from one list to the next, whatever it is now called.
    again, _ = facts.read_facts([fact(id=kept[0]["id"], topic="Shinas engine fire")], ROWS, kept)
    assert again[0]["id"] == kept[0]["id"]


def test_a_dated_fact_is_kept_and_a_wrong_date_is_not():
    dated = "UKMTO said on 24 Dec that the tanker Shinas had an engine fire off Fujairah. Nobody was hurt, reports of 23 and 24 December said."
    kept, refused = facts.read_facts([fact(now=dated), fact(topic="Wrong day", now="UKMTO said on 14 Dec that the tanker Shinas had an engine fire.")], ROWS)
    assert [f["now"] for f in kept] == [dated] and "14" in refused[0]


def test_a_conflict_must_quote_the_text_and_a_weak_source_cannot_overturn_it():
    kept, _ = facts.read_facts([fact(), fact(topic="Weak", status="confirmed", now="Channel X says 40 ships burned off Fujairah.", before="", refs=[3])], ROWS)
    lines = facts.published(desk())
    n = next(i for i, x in enumerate(lines, 1) if x["where"] == "theatre:hormuz")
    first = next(i for i, x in enumerate(lines, 1) if x["key"] == "bottomLine")
    found = facts.read_conflicts([
        {"line": f"L{n}", "fact": kept[0]["id"], "kind": "reversed", "quote": "was struck by a missile"},
        {"line": f"L{first}", "fact": kept[1]["id"], "kind": "detail", "quote": "Shinas was struck"},
        {"line": "L1", "fact": kept[0]["id"], "kind": "reversed", "quote": "words that are not there"},
        {"line": "L999", "fact": kept[0]["id"], "kind": "reversed", "quote": "was struck by a missile"}], lines, kept, NOW)
    assert [(c["where"], c["kind"]) for c in found] == [("theatre:hormuz", "reversed"), ("brief", "disputed")]


def test_labels_replace_the_overtaken_sentence_and_come_off_again():
    doc = desk()
    facts.apply(doc, store(conflict(), conflict(where="brief", key="bottomLine"), conflict(where="brief", key="keyJudgments.0", kind="disputed", quote="More strikes are likely")), NOW)
    assert line_of(doc) == "Updated 24 Dec, 14:00 Dubai: The tanker Shinas had an engine fire. Two crew were hurt."
    old, brief = (r[1] for r in doc["cols"]["briefs"])
    assert [(u["key"], u["kind"]) for u in brief["updates"]] == [("bottomLine", "reversed"), ("keyJudgments.0", "disputed")]
    assert brief["bottomLine"] == TANKER and "updates" not in old        # a brief keeps its words; only the latest is labelled
    assert next(x["t"] for x in facts.published(doc) if x["where"] == "theatre:hormuz") == TANKER
    facts.apply(doc, store(conflict()), NOW)                             # running again does not label the label
    assert line_of(doc).count("Updated") == 1
    facts.apply(doc, store(conflict(at=iso(NOW - timedelta(hours=13)))), NOW)
    assert doc == {**desk(), "cols": {**desk()["cols"], "briefs": [["2026-12-23", {"title": "Old"}], desk()["cols"]["briefs"][1]]}}


def test_a_label_needs_its_quoted_words_to_be_in_the_text_still():
    doc = desk()
    facts.apply(doc, store(conflict(quote="words since tidied away")), NOW)
    assert line_of(doc) == TANKER


def test_a_label_does_not_outlive_the_text_it_was_put_on():
    doc = desk()
    facts.apply(doc, store(conflict()), NOW)
    row_ = doc["cols"]["snapshot"][0][1]["theatres"]["hormuz"]
    row_.update(line="Shipping has resumed.", assessedAt=iso(NOW))       # a new review
    facts.apply(doc, store(conflict()), NOW)
    assert row_ == {"line": "Shipping has resumed.", "assessedAt": iso(NOW)}


def test_a_correction_older_than_the_text_and_a_dispute_are_worded_as_such():
    assert facts.relabelled(TANKER, conflict(changedAt=iso(NOW - timedelta(hours=9)))).startswith("Correction: The tanker")
    assert facts.relabelled("It sank.", conflict(kind="disputed", now="Iran denies it.")) == "It sank. Sources differ on this: Iran denies it."


def test_a_held_report_takes_its_label_with_it():
    doc = desk()
    facts.apply(doc, store(conflict()), NOW, {"https://example.com/1"})
    assert line_of(doc) == TANKER


def test_story_notes_are_compared_and_labelled():
    note = {"summary": TANKER, "at": WRITTEN}
    feed = {"events": [{"key": "k1", "note": dict(note)}, {"key": "k2"}]}
    assert facts.published({}, feed) == [{"where": "story:k1", "key": "summary", "t": TANKER, "at": WRITTEN}]
    facts.mark_notes(feed, store(conflict(where="story:k1", key="summary")), NOW)
    assert feed["events"][0]["note"]["summary"].startswith("Updated 24 Dec")
    for kind, first in (("reversed", "Updated 24 Dec, 14:00 Dubai: The tanker"), ("disputed", "The tanker Shinas was struck")):
        long = {"events": [{"key": "k1", "note": {"summary": TANKER + " " + "More was said about it. " * 16, "at": WRITTEN}}]}
        facts.mark_notes(long, store(conflict(where="story:k1", key="summary", kind=kind)), NOW)
        summary = long["events"][0]["note"]["summary"]
        assert summary.startswith(first) and "engine fire" in summary and len(summary) <= facts.NOTE_CHARS


def test_a_reversal_brings_the_next_review_forward():
    found = store(conflict(where="brief", key="keyJudgments.0"), conflict())
    current = {"generatedAt": WRITTEN, "brief": {"depth": "deep", "date": "2026-12-24"}}
    assert facts.reversed_since(found, "brief", WRITTEN)
    assert not facts.reversed_since(found, "brief", iso(NOW))                                   # written again since
    assert not facts.reversed_since(store(conflict(where="brief", key="sections.0.1")), "brief", WRITTEN)
    late = NOW + timedelta(hours=6)                                                              # 22:00 Dubai
    assert deep.due(current, late, False, reversed_=True) and not deep.due(current, late, False)
    assert not deep.due({**current, "rewrites": facts.MAX_REWRITES}, late, False, reversed_=True)
    snap = {"levelsAssessedAt": WRITTEN, "theatres": {"hormuz": {"assessedAt": WRITTEN}}}
    assert risk.level_interval(snap, found) == timedelta(hours=1) and risk.level_interval(snap, store()) == timedelta(hours=4)
    # A line the last review had no reports to renew does not ask for another review every hour.
    assert risk.level_interval({**snap, "levelsAssessedAt": iso(NOW)}, found) == timedelta(hours=4)


def test_an_old_list_is_not_given_to_the_writers(tmp_path):
    kept, _ = facts.read_facts([fact()], ROWS)
    (tmp_path / "facts.json").write_text(json.dumps(store(rows=kept, hours=6)))
    assert facts.block(facts.load(tmp_path, NOW)) == "" and facts.load(tmp_path)["facts"] == kept
    assert "engine fire" in facts.block({"facts": kept}, {"hormuz"}) and facts.block({"facts": kept}, {"iraq"}) == ""


def test_a_run_lists_facts_and_compares_every_published_text(tmp_path, monkeypatch):
    monkeypatch.setattr(facts, "MIN_FACTS", 1)
    monkeypatch.setattr(facts, "moved", lambda *_: True)
    monkeypatch.setattr(facts.levels, "gather_evidence", lambda *_: {"hormuz": ROWS})
    (tmp_path / "desk.json").write_text(json.dumps(desk()))

    class Model:
        def __init__(self, *replies):
            self.replies, self.prompts = list(replies), []

        def complete(self, prompt, max_tokens, task):
            self.prompts.append(prompt)
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return json.dumps(reply), "m"

    first = Model({"facts": [fact()]}, {"conflicts": []})
    assert facts.run(first, NOW, tmp_path) == "written"
    n = next(line.split()[0] for line in first.prompts[1].split("\n") if line.endswith(TANKER) and line.startswith("L"))
    key = facts.load(tmp_path)["facts"][0]["id"]
    second = Model({"facts": [fact()]}, {"conflicts": [{"line": n, "fact": key, "kind": "reversed", "quote": "struck by a missile"}]},
                   {"answers": [{"n": 1, "answer": "reversed"}]})
    assert facts.run(second, NOW + timedelta(hours=1), tmp_path) == "fresh"
    assert facts.run(second, NOW + timedelta(hours=2), tmp_path) == "written"
    assert len(facts.load(tmp_path)["conflicts"]) == 1
    # When the comparison gets no reply, earlier findings on texts still up are kept.
    facts.run(Model({"facts": [fact()]}, NoReply("slow")), NOW + timedelta(hours=4), tmp_path)
    assert len(facts.load(tmp_path)["conflicts"]) == 1
    with pytest.raises(DraftError, match="usable facts"):
        facts.run(Model({"facts": []}), NOW + timedelta(hours=6), tmp_path)
    assert facts.withdraw_held(tmp_path, {"https://example.com/1"}) and not facts.load(tmp_path)["conflicts"]


class Reader:
    """Answers a second reading with the given faults."""
    def __init__(self, *faults):
        self.faults = list(faults)

    def complete(self, prompt, max_tokens, task):
        if not self.faults:
            raise NoReply("slow")
        return json.dumps({"faults": self.faults}), "m"


def test_a_point_that_fails_the_second_reading_is_corrected_or_dropped():
    point = lambda i, text: {"t": text, "why": "", "section": "Gulf", "sources": [ROWS[i]]}
    points = [point(0, "A missile hit the tanker Shinas."), point(1, "A missile hit the tanker Shinas."), point(2, "Channel X says 40 ships burned.")]
    reader = Reader({"key": "P1", "problem": "It was an engine fire.", "fix": "UKMTO says the tanker Shinas had an engine fire."},
                    {"key": "P2", "problem": "Overtaken.", "fix": "The tanker Shinas had 90 fires."}, {"key": "P9", "problem": "x", "fix": ""})
    assert [p["t"] for p in deep.second_reading(reader, points, store())] == ["UKMTO says the tanker Shinas had an engine fire.", "Channel X says 40 ships burned."]
    assert deep.second_reading(Reader(), points, store()) == points     # an outage does not stop the brief


def test_a_theatre_line_that_fails_the_second_reading_gives_way_to_a_headline():
    result = {"hormuz": {"line": "A missile sank the Shinas."}, "iraq": {"line": "Exports go on."}}
    rows = {"hormuz": ROWS[:2], "iraq": [row(5, "Iraq exports go on")]}
    risk.check_lines(result, rows, Reader({"key": "hormuz", "problem": "It did not sink.", "fix": ""}), store())
    assert result["hormuz"]["line"] == f"UKMTO: {ROWS[0]['title']}" and result["iraq"]["line"] == "Exports go on."


def test_a_profile_names_who_holds_the_office_now():
    refs = [{"title": "Eisenkot sworn in as Israel's prime minister", "note": ""}]
    prof = {"keyActors": [{"name": "Caretaker PM Benjamin Netanyahu", "role": "Head of government"},
                          {"name": "Gadi Eisenkot (Yashar)", "role": "Opposition bloc leader"}, {"name": "Bank of Israel", "role": "Monetary authority"}]}
    risk.rename_actors(prof, {"0": {"name": "Prime Minister Gadi Eisenkot", "role": "Head of government"},
                              "2": {"name": "Governor Amir Yaron", "role": "Central bank"}}, refs)
    assert [a["name"] for a in prof["keyActors"]] == ["Prime Minister Gadi Eisenkot", "Bank of Israel"]
    assert risk.profile_due({"assessedAt": iso(NOW)}, NOW) and not risk.profile_due({"assessedAt": iso(NOW), "method": risk.PROFILE_METHOD}, NOW)


def test_a_one_sentence_text_keeps_the_part_that_may_still_hold():
    text = "Protests block roads in Beirut, while the UN winds down its force."
    assert facts.relabelled(text, conflict(quote="Protests block roads", now="Protests are paused.")).endswith("Protests are paused. Earlier assessment: " + text)


def test_an_older_report_does_not_overturn_a_newer_text_and_a_quote_has_no_prompt_words():
    old = {"id": "f1", "firm": True, "since": iso(NOW), "status": "confirmed", "now": "Paused.", "changedAt": iso(NOW - timedelta(hours=9)), "refs": [ROWS[0]]}
    lines = [{"where": "brief", "key": "watch.0", "t": f"{facts.WATCH} new strikes on Iran soon", "at": WRITTEN}]
    raw = [{"line": "L1", "fact": "f1", "kind": "reversed", "quote": lines[0]["t"]}]
    assert [(c["kind"], c["quote"]) for c in facts.read_conflicts(raw, lines, [old], NOW)] == [("disputed", "new strikes on Iran soon")]
    assert facts.read_conflicts(raw, lines, [{**old, "status": "corrected"}], NOW)[0]["kind"] == "reversed"


def test_a_weak_report_cannot_borrow_the_strength_of_the_one_it_contradicts():
    weak = row(4, "Channel says tanker Shinas was never struck off Fujairah", hours=1, publisher="Channel X", grade="D4", label="partisan")
    kept, _ = facts.read_facts([fact(now="The tanker Shinas was never struck off Fujairah.", refs=[4, 2])], [*ROWS, weak])
    assert kept[0]["status"] == "claimed"
    lines = [x for x in facts.published(desk()) if x["where"] == "theatre:hormuz"]
    found = facts.read_conflicts([{"line": "L1", "fact": kept[0]["id"], "kind": "reversed", "quote": "was struck by a missile"}], lines, kept, NOW)
    assert found[0]["kind"] == "disputed" and found[0]["now"].startswith("Channel X reports:")


def test_labels_do_not_leave_fragments_of_a_sentence():
    text = "The U.S. Navy struck the port of Jask. Gen. Burhan left. Traffic resumed."
    new = facts.relabelled(text, conflict(quote="Navy struck the port", now="It was not struck."))
    assert new.endswith("It was not struck. Gen. Burhan left. Traffic resumed.")
    assert facts.relabelled(text, conflict(kind="detail", now="It was Chabahar.")).startswith(text)


def test_a_fact_the_writer_already_had_does_not_ask_for_another_rewrite():
    assert not facts.reversed_since(store(conflict(since=iso(NOW - timedelta(hours=7)))), "theatre:hormuz", WRITTEN)


def test_a_badly_typed_brief_does_not_stop_the_labels():
    odd = {"title": 3, "keyJudgments": ["A plain judgment.", None], "sections": [{"points": [None, {"t": "Point."}]}, 4], "implications": ["x"], "watch": None}
    assert facts.brief_lines(odd) == [("keyJudgments.0", "A plain judgment."), ("sections.0.1", "Point.")]


def test_relatives_and_institutions_are_not_mistaken_for_an_office_holder():
    refs = [{"title": "Al Thani, al-Sabah, Saud and Gallant named, IRGC says", "note": ""}]
    actors = lambda *names: {"keyActors": [{"name": n, "role": "r"} for n in names]}
    new = lambda name: {"name": name, "role": "Head of government"}
    names = lambda prof: [a["name"] for a in prof["keyActors"]]
    qatar = actors("Emir Tamim bin Hamad Al Thani", "PM Khalid bin Khalifa Al Thani", "QatarEnergy")
    risk.rename_actors(qatar, {"1": new("PM Mohammed bin Abdulrahman Al Thani"), "2": new("PM Mohammed bin Abdulrahman Al Thani")}, refs)
    assert names(qatar) == ["Emir Tamim bin Hamad Al Thani", "PM Mohammed bin Abdulrahman Al Thani", "QatarEnergy"]
    israel = actors("PM Benjamin Netanyahu", "Yoav Gallant", "Defence Minister Israel Katz", "Bank of Israel")
    risk.rename_actors(israel, {"0": new("PM Yoav Gallant"), "2": new("Defence Minister Tamir Saud")}, refs)
    assert names(israel) == ["PM Yoav Gallant", "Defence Minister Tamir Saud", "Bank of Israel"]


def test_a_matter_that_flips_under_the_same_id_is_new_again():
    before = facts.read_facts([fact(status="confirmed", refs=[1])], ROWS, (), NOW - timedelta(hours=30))[0]
    again = facts.read_facts([fact(id=before[0]["id"], status="confirmed", refs=[1])], ROWS, before, NOW)[0]
    assert again[0]["since"] == before[0]["since"]
    flipped = facts.read_facts([fact(id=before[0]["id"], status="confirmed", now="Tanker Shinas was struck by a missile off Fujairah.", refs=[2])], ROWS, [{**before[0], "changedAt": "2026-12-20T00:00:00Z"}], NOW)[0]
    assert flipped[0]["id"] == before[0]["id"] and flipped[0]["since"] == iso(NOW)


def test_a_correction_that_does_not_fit_leaves_the_note_alone():
    text = "The tanker Shinas was struck by a missile off Fujairah. " + "Traffic went on. " * 3
    assert facts.relabelled(text, conflict(kind="detail", now="x" * 300), 320) == text
    kept = facts.relabelled(text, conflict(kind="detail", now="It was off Jask."), 130)
    assert kept.startswith("The tanker Shinas was struck") and kept.endswith("It was off Jask.") and len(kept) <= 130


def test_a_reshuffle_keeps_both_new_office_holders():
    prof = {"keyActors": [{"name": n, "role": "r"} for n in ("PM Omar Alpha", "FM Sami Beta", "Army")]}
    refs = [{"title": "Beta becomes prime minister, Gamma foreign minister", "note": ""}]
    risk.rename_actors(prof, {"0": {"name": "PM Sami Beta", "role": "PM"}, "1": {"name": "FM Ali Gamma", "role": "FM"}}, refs)
    assert [a["name"] for a in prof["keyActors"]] == ["PM Sami Beta", "FM Ali Gamma", "Army"]


def test_an_older_report_against_a_newer_text_is_not_called_a_dispute():
    text = "The port is closed."
    assert facts.relabelled(text, conflict(kind="disputed", earlier=True, now="It reopened.")) == text + " Earlier reports say otherwise: It reopened."


def test_a_second_reader_can_drop_or_soften_a_finding_but_not_sharpen_it():
    found = [conflict(), conflict(kind="detail"), conflict(kind="disputed"), conflict(), conflict()]
    kept = facts.confirmed(found, [{"n": 1, "answer": "detail"}, {"n": 2, "answer": "reversed"}, {"n": 3, "answer": "reversed"},
                                   {"n": 4, "answer": "none"}])
    assert [c["kind"] for c in kept] == ["detail", "disputed"]
    assert facts.confirmed(found, None) == []
    prompt = facts.confirm_prompt(found[:1], {("theatre:hormuz", "line"): TANKER}, [fact(id="f1")])
    assert TANKER in prompt and found[0]["now"] in prompt and "Claimed: reversed" in prompt


def test_the_second_reading_also_sets_the_lines_against_each_other():
    items = [("P1", "Two tankers were hit off Basra on 23 December.", [1]), ("P2", "Three tankers were hit off Basra on 23 December.", [2])]
    prompt = facts.verify_prompt(items, [row(1, "Two tankers hit"), row(2, "Three tankers hit")], {}, None)
    assert items[0][1] in prompt and items[1][1] in prompt and "than a different line here for the same event" in prompt


def test_a_quiet_stretch_makes_no_new_list_but_never_lets_one_run_out(tmp_path, monkeypatch):
    made = NOW - timedelta(hours=2)

    def row(n, severity, title="Tanker hit off Oman", hours=1):
        return {"title": f"{title} {n}", "severity": severity, "publishedAt": facts.iso(NOW - timedelta(hours=hours))}
    assert not facts.moved([row(n, 3) for n in range(20)], made)
    assert not facts.moved([row(n, 5, hours=9) for n in range(20)], made), "reports the last list had already"
    assert facts.moved([row(n, 4) for n in range(facts.GRAVE_REPORTS)], made)
    assert facts.moved([row(n, 3, "Port reopens after truce") for n in range(facts.TURNS)], made)

    assert not facts.moved([{**row(n, 3, "Port reopens"), "story": "one"} for n in range(9)], made), "copies of one story count once"
    amended = {**row(1, 2, "UKMTO #267 · Attack · Gulf of Oman"), "label": "official", "note": "UPDATE 001: UKMTO has confirmed that the tanker was not struck."}
    assert facts.moved([amended], made) and not facts.moved([{**amended, "label": "regional"}], made)

    class Never:
        def complete(self, *_, **__):
            raise AssertionError("no model should be asked")
    monkeypatch.setattr(facts.levels, "gather_evidence", lambda *_: {"hormuz": ROWS})
    monkeypatch.setattr(facts, "moved", lambda *_: False)
    (tmp_path / "facts.json").write_text(json.dumps({**store(rows=[]), "generatedAt": facts.iso(made)}))
    assert facts.run(Never(), NOW, tmp_path) == "nothing much has changed"
    with pytest.raises(AssertionError, match="no model"):
        facts.run(Never(), NOW + timedelta(hours=1, minutes=46), tmp_path)
    # Runs come hourly, so the next one after QUIET_INTERVAL is still inside FRESH.
    assert facts.QUIET_INTERVAL + timedelta(hours=1) < facts.FRESH
