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


def test_the_month_is_the_contract_trading_at_the_quoted_price(monkeypatch):
    now = 1_798_029_464   # 23 Dec 2026
    prices = {"CC=F": 5743, "CCH27.NYB": 5743, "CCK27.NYB": 5812, "CCN27.NYB": 5850}

    def served(symbol, span):
        return chart(symbol, regularMarketPrice=prices[symbol], regularMarketTime=now - 60, shortName="Cocoa May 27") if symbol in prices else None
    monkeypatch.setattr(market_quotes.time, "time", lambda: now)
    monkeypatch.setattr(market_quotes, "fetch_chart", served)
    assert market_quotes.collect("CC")["contract"] == "Mar 2027"      # Yahoo's own label says May
    prices["CC=F"] = 5600
    assert "contract" not in market_quotes.collect("CC")              # no month is better than a wrong one


def test_currency_bars_keep_their_own_day_in_summer(monkeypatch):
    # Yahoo's bar for Wednesday 1 July 2026 starts at 23:00 UTC on 30 June.
    data = {"meta": {"symbol": "EGP=X", "currency": "EGP", "exchangeTimezoneName": "Europe/London"}, "timestamp": [1_782_860_400],
            "indicators": {"quote": [{"close": [50.1]}]}}
    monkeypatch.setattr(market_quotes, "fetch_chart", lambda *_: {"chart": {"result": [data]}})
    assert market_quotes.daily_history("EGP=X", "EGP", 1, date(2026, 7, 8)) == [("2026-07-01", 50.1)]


def test_invalid_quote_cannot_block_recovery_or_replace_a_good_price(monkeypatch):
    monkeypatch.setattr(market_quotes.time, "time", lambda: 100)
    valid = {"symbol": "BZG27.NYM", "contract": "Feb 2027", "at": 99, "price": 72}
    for bad in ({"at": 101}, {"at": True}, {"price": 0}, {"price": float("nan")},
                {"symbol": "CL=F"}, {"contract": "Mar 2027"}, {"contract": 123}):
        invalid = {"BZ": {**valid, **bad}}
        assert merge_quotes(invalid, {"BZ": valid}) == {"BZ": valid}
        assert merge_quotes({"BZ": valid}, invalid) == {"BZ": {**valid, "retained": True}}
        assert merge_quotes(invalid, {"BZ": None}) == {}


def test_malformed_bars_are_isolated_from_good_tick(monkeypatch):
    data = chart("CL=F")
    with pytest.raises(ValueError):
        parse(data, "CL", 99)
    data["chart"]["result"][0]["timestamp"] = [None]
    assert parse(data, "CL", 101)["trend"] == []
    monkeypatch.setattr(market_quotes, "fetch_chart", lambda *_: data)
    with pytest.raises(ValueError):
        market_quotes.daily_history("CL=F", "USD", 1, date(2026, 12, 23))


@pytest.mark.parametrize("currency", [None, "EUR"])
def test_history_requires_currency(monkeypatch, currency):
    monkeypatch.setattr(market_quotes, "fetch_chart", lambda *_: chart("CL=F", currency=currency))
    with pytest.raises(ValueError):
        market_quotes.daily_history("CL=F", "USD", 1, date(2026, 12, 23))


def test_inferred_delivery_month_must_be_unique(monkeypatch):
    now = 1_798_029_464
    prices = {"CC=F": 5743, "CCH27.NYB": 5743, "CCK27.NYB": 5744}
    monkeypatch.setattr(market_quotes.time, "time", lambda: now)
    monkeypatch.setattr(market_quotes, "fetch_chart", lambda s, _: chart(s, regularMarketPrice=prices[s],
                        regularMarketTime=now, shortName="Cocoa May 27") if s in prices else None)
    row = market_quotes.collect("CC")
    assert "contract" not in row and "contractBasis" not in row
    prices["CCK27.NYB"] = 5800
    assert market_quotes.collect("CC")["contractBasis"] == "price-match"


def test_named_history_requires_recent_observation_and_retains_provenance(monkeypatch):
    from datetime import datetime, timedelta, timezone
    import refresh_commodities as commodities

    now = datetime(2026, 12, 23, tzinfo=timezone.utc)
    quote = {"at": now.timestamp(), "price": 90, "symbol": "BZG27.NYM", "contract": "Feb 2027"}
    history = [((now.date() - timedelta(days=i)).isoformat(), 90) for i in range(240, 0, -1)]
    calls = []

    def fetch(symbol, *_):
        calls.append(symbol)
        return history if symbol == "BZ=F" else [(day, 91) for day, _ in history]

    monkeypatch.setattr(commodities, "daily_history", fetch)
    for bad in ({"retained": True}, {"at": now.timestamp() - 5 * 86400}, {"contract": "Bad"},
                {"at": now.timestamp() + 10}, {"symbol": "NG=F"}):
        result = commodities.collect_daily("brent", {}, now, {"BZ": {**quote, **bad}})
        assert calls == ["BZ=F"]
        assert "namedHistory" not in result and result["observations"] == history
        calls.clear()
    result = commodities.collect_daily("brent", {}, now, {"BZ": quote})
    assert result["observations"][-1][1] == 91
    assert result["namedHistory"] == {"symbol": "BZG27.NYM", "contract": "Feb 2027",
                                      "from": history[-10][0], "through": history[-1][0],
                                      "sourceUrl": "https://finance.yahoo.com/quote/BZG27.NYM/"}
    monkeypatch.setattr(commodities, "daily_history", lambda *_: history[:-1])
    kept = commodities.collect_daily("brent", result, now, {})
    assert kept["status"] == "retained" and kept["namedHistory"] == result["namedHistory"]
    assert kept["observations"] == result["observations"]
