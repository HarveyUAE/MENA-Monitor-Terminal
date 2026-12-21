from market_quotes import merge_quotes, parse


def test_retention_and_recovery():
    old = {"at": 100, "price": 74, "change": None}
    for update in (None, {"at": 99, "price": 72}):
        saved = merge_quotes({"BZ": old}, {"BZ": update, "CL": None})
        assert saved == {"BZ": {**old, "retained": True}}
        assert merge_quotes(saved, {"BZ": old}) == {"BZ": old}
        assert "retained" not in old


def test_missing_change_is_unknown():
    data = {"meta": {"symbol": "BZ=F", "currency": "USD", "regularMarketPrice": 74,
                     "regularMarketTime": 100}, "timestamp": [100],
            "indicators": {"quote": [{"close": [74]}]}}
    quote = parse({"chart": {"result": [data]}}, "BZ", 101)
    assert quote["change"] is None
    assert quote["at"] == 100
    assert quote["checkedAt"] == "1970-01-01T00:01:41+00:00"
