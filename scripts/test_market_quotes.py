from datetime import date

import pytest

import market_quotes
from market_quotes import candidates, merge_quotes, parse, splice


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


def chart(symbol, **meta):
    return {"chart": {"result": [{"meta": {"symbol": symbol, "currency": "USD", "regularMarketPrice": 90,
                                           "regularMarketTime": 100, **meta}, "timestamp": [100],
                                  "indicators": {"quote": [{"close": [90]}]}}]}}


def test_named_contract_is_the_month_still_trading():
    assert candidates("BZ", date(2026, 12, 23)) == [("BZG27.NYM", "Feb 2027"), ("BZH27.NYM", "Mar 2027")]
    assert candidates("NG", date(2026, 12, 23))[0] == ("NGF27.NYM", "Jan 2027")
    assert candidates("BZ", date(2026, 11, 2))[0] == ("BZF27.NYM", "Jan 2027")
    assert candidates("GC", date(2026, 12, 23)) == []


def test_named_contract_wins_until_it_stops_printing(monkeypatch):
    now = 1_798_029_464   # 23 Dec 2026
    stamps = {"BZG27.NYM": now - 600, "BZH27.NYM": now - 60, "BZ=F": now - 60}
    monkeypatch.setattr(market_quotes.time, "time", lambda: now)
    monkeypatch.setattr(market_quotes, "fetch_chart", lambda s, span: chart(s, regularMarketTime=stamps[s]))
    assert market_quotes.collect("BZ")["contract"] == "Feb 2027"
    stamps["BZG27.NYM"] = now - 86400
    assert market_quotes.collect("BZ")["contract"] == "Mar 2027"


def test_units_and_currency():
    row = parse(chart("KC=F", currency="USX", regularMarketPrice=284.9, shortName="Coffee May 27"), "KC", 101)
    assert (row["price"], row["contract"]) == (6.281, "May 2027")
    with pytest.raises(ValueError):
        parse(chart("TTF=F"), "TTF", 101)   # quoted in dollars, expected in euros


def test_expired_month_is_replaced_in_recent_history():
    old = [(f"2026-01-{d:02d}", 100.0) for d in range(1, 32)] * 7
    assert splice(old + [("2026-12-22", 2852.75)], [("2026-12-21", 2777.75), ("2026-12-22", 2737.75)])[-1][1] == 2737.75
    assert splice(old + [("2026-12-22", 93.9)], [("2026-12-22", 93.9)])[-1][1] == 93.9
