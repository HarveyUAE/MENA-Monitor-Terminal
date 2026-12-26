"""An absent second reading must never look like an explicit all-clear."""
from unittest.mock import Mock

import pytest

import facts


def check(reply):
    model = Mock()
    if isinstance(reply, Exception):
        model.complete.side_effect = reply
    else:
        model.complete.return_value = (reply, "reviewer")
    status = {"state": "passed"}
    faults = facts.verify(model, [("P1", "A ship arrived.", [1])],
                          [{"publisher": "Port", "title": "Ship arrives"}], {}, status=status)
    return status, faults


@pytest.mark.parametrize("reply", [
    facts.DraftError("model unavailable"), "unparseable", "{}", '{"faults":null}',
    '{"faults":{}}', '{"faults":[{"key":"P2"}]}', '{"faults":[{"key":["P1"]}]}',
])
def test_unavailable_is_distinct_from_pass(reply):
    assert check(reply) == ({"state": "unavailable"}, {})


def test_verification_distinguishes_skipped_passed_and_issues():
    status = {}
    assert facts.verify(None, [], [], {}, status=status) == {}
    assert status == {"state": "skipped"}
    assert check('{"faults":[]}') == ({"state": "passed"}, {})
    assert check('{"faults":[null,{"key":"P1","problem":"Wrong port","fix":"Corrected"}]}') == (
        {"state": "issues"}, {"P1": ("Wrong port", "Corrected")})
