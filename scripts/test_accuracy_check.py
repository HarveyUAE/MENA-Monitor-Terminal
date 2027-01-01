import pytest

from accuracy_check import CHECKS, read, sample, score


def marked(n=50, **changes):
    return [{"story": str(i), "severity": "4", **dict.fromkeys(CHECKS, "yes"), **changes} for i in range(n)]


def test_ninety_per_cent_of_fifty_stories_passes():
    rows = marked()
    for row in rows[:5]:
        row["label_right"] = "No"
    assert score(rows)["passed"] and score(rows)["shareRight"] == 0.9
    rows[5]["grouping_right"] = "no"
    assert not score(rows)["passed"]


def test_one_wrong_severity_5_fails():
    rows = marked()
    rows[0].update(severity="5", severity_right="no")
    result = score(rows)
    assert result["right"] == 49 and result["wrongAtSeverity5"] == ["0"] and not result["passed"]
    rows[0].update(severity_right="yes", label_right="no")
    assert score(rows)["passed"]


def test_unmarked_stories_do_not_count_and_half_marked_ones_are_refused():
    assert not score(marked(49) + [{"story": "x", "severity": "3"}])["passed"]
    assert not score([])["passed"]
    with pytest.raises(ValueError, match="all three"):
        score(marked(1, label_right=""))
    with pytest.raises(ValueError, match="repeated"):
        score(marked(1) + marked(1))


def test_sample_takes_leading_stories_once_and_disarms_formulas():
    events = [{"eventId": "a", "key": "a", "title": "Low", "score": 1, "severity": 2},
              {"eventId": "b", "key": "k", "title": "=HYPERLINK(1)", "score": 9, "severity": 5, "evidence": {"label": "Single source"},
               "sources": ["Example"]}]
    items = [{"eventKey": "k", "source": "Example", "title": f"Tanker hit {n}"} for n in range(24)] + [
        {"eventKey": "k", "source": "=Other", "title": "Ship struck"}, {"eventKey": "other", "source": "Example", "title": "Elsewhere"}]
    rows = sample([{"events": events, "items": items}, {"events": events}])
    assert [row["story"] for row in rows] == ["b", "a"]
    assert rows[0]["title"] == "'=HYPERLINK(1)" and rows[0]["evidence"] == "Single source"
    reports = rows[0]["reports"].split("\n")
    assert len(reports) == 25 and reports[0] == "Example: Tanker hit 0" and reports[-1] == "'=Other: Ship struck" and rows[1]["reports"] == ""
    assert len(sample([{"events": events}], 1)) == 1


@pytest.mark.parametrize("mark,encoding", [(",", "utf-8-sig"), (";", "cp1252"), ("\t", "utf-8")])
def test_a_sheet_saved_by_a_spreadsheet_is_read(tmp_path, mark, encoding):
    lines = [mark.join(["story", "severity", *CHECKS, "notes"]), mark.join(["a", "5.0", "no", "yes", "yes", "it\u2019s"]), mark * 5]
    path = tmp_path / "check.csv"
    path.write_bytes("\r\n".join(lines).encode(encoding))
    rows = read(path)
    assert len(rows) == 1 and rows[0]["notes"] == "it\u2019s" and score(rows)["wrongAtSeverity5"] == ["a"]


def test_a_missing_severity_is_refused(tmp_path):
    with pytest.raises(ValueError, match="severity"):
        score(marked(1, severity=""))
    path = tmp_path / "check.csv"
    path.write_text(",".join(["story", *CHECKS]) + "\n")
    with pytest.raises(ValueError, match="Missing columns: severity"):
        read(path)
