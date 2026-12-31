import pytest

from accuracy_check import CHECKS, sample, score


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
    events = [{"eventId": "a", "title": "Low", "score": 1, "severity": 2},
              {"eventId": "b", "title": "=HYPERLINK(1)", "score": 9, "severity": 5, "evidence": {"label": "Single source"},
               "sources": ["Example"]}]
    rows = sample([{"events": events}, {"events": events}])
    assert [row["story"] for row in rows] == ["b", "a"]
    assert rows[0]["title"] == "'=HYPERLINK(1)" and rows[0]["evidence"] == "Single source"
    assert len(sample([{"events": events}], 1)) == 1
