# Exchange checks, 21 December 2026

* [Boursa Kuwait](https://www.boursakuwait.com.kw/en/securities/trading/market-holidays/) closed 25–26 February for National and Liberation Days. The [24 February bulletin](https://www.boursakuwait.com.kw/data-api/client-services?RT=3533&L=E&TD=20260224) confirms Premier (BKP) 9,155.77 and All Share (BKA) 8,572.31. The [2 March bulletin](https://www.boursakuwait.com.kw/data-api/client-services?RT=3533&L=E&TD=20260302) names 24 February as both indices’ prior session. These are the reference prices for the last session before the pre-war cutoff. [31 December 2025](https://www.boursakuwait.com.kw/data-api/client-services?RT=3533&L=E&TD=20251231) closed at 9,498.31 and 8,907.60 respectively. [21 December 2026](https://www.boursakuwait.com.kw/data-api/client-services?RT=3533&L=E&TD=20261221) closed at 9,065.04 (+0.14%) and 8,615.25 (+0.15%).
* [ADX](https://www.adx.ae/) showed Market Closed on 21 December at 15:41 Abu Dhabi time. FADGI closed at **10,164.67**, up 4.66 (+0.046%) from 10,160.01. The last chart point was 10:55:15 UTC. The 10:34 local observation of 10,169.09 was intraday. ADX requires authorization for its direct feed.
* The [Saudi Exchange](https://www.saudiexchange.sa/) denied access and [EGX](https://www.egx.com.eg/en/homepage.aspx) failed to connect. Recalculation from saved Mubasher daily candles for 17 → 20 December gives [TASI](https://www.mubasher.info/markets/TDWL/) 9,831.03 → 9,957.83 (+1.29%) and [EGX30](https://www.mubasher.info/markets/EGX/) 50,029.36 → 50,302.88 (+0.55%). These are secondary checks using the original audit captures. No independent official confirmation for either.
* TradingHours’ 2026 calendars give regular local sessions for [ADX](https://www.tradinghours.com/markets/adx) Mon–Fri 10:00–14:45, [Saudi](https://www.tradinghours.com/markets/tadawul) Sun–Thu 10:00–15:00, [EGX](https://www.tradinghours.com/markets/egx) Sun–Thu 10:00–14:15 and [Kuwait](https://www.tradinghours.com/markets/xkuw) Sun–Thu 09:00–13:00, with Ramadan hours 10:10–13:20 on 24 February. These secondary schedules exclude subsequent closing phases. Wait for the final published close. Apply Cairo daylight saving time.

## Pre-war baselines, checked 28 December 2026

The war began on 28 February 2026. Each index uses its last close before that day. The figures live in `market-observations.js` (`preWar`); the desk's own `preWarAnchor` must match, or the baseline shows as missing.

| Index | Close | Session | Source | Second source |
| --- | --- | --- | --- | --- |
| TASI | 10,709.04 | 26 Feb | [Arab News](https://www.arabnews.com/finance/closing-bell-saudi-main-index-closes-in-red-at-10709-2634540) | [World Federation of Exchanges](https://focus.world-exchanges.org/issue/may-2026/market-statistics) |
| DFM | 6,503.50 | 27 Feb | [Dubai Financial Market](https://www.dfm.ae/the-exchange/statistics-reports/historical-data/dfmgi) | World Federation of Exchanges |
| ADX | 10,453.88 | 27 Feb | World Federation of Exchanges | [Kamco Invest](https://menafn.com/updates/research_center/Kuwait/Daily/kamco03-01-----2026------E.pdf) |
| Qatar | 11,055.18 | 26 Feb | [Wasata](https://www.wasata.qa/wp-content/uploads/2026/03/QSE-Daily-Market-Update-26-February-2026.pdf) | Kamco Invest, in the desk's own record |
| EGX30 | 49,212.83 | 26 Feb | [The Egyptian Exchange](https://www.egx.com.eg/get_pdf.aspx?ID=54278&Lang=ENG) | World Federation of Exchanges |
| MSX 30 | 7,393.37 | 26 Feb | Wasata | [Saba](https://www.saba.ye/en/news3654729.htm) |
| Bahrain | 2,060.72 | 26 Feb | [Bahrain Bourse](https://bahrainbourse.com/en/Publications/Bulletins/Monthly%20Bulletin/February%202026.pdf) | World Federation of Exchanges |
| Kuwait Premier, All-Share | 9,155.77, 8,572.31 | 24 Feb | Boursa Kuwait bulletin, above | |

Commodities, rates and currencies use the last reading on or before 27 February; monthly series use January 2026.

## Release checks

1. Compare the session date and close with the published bulletin where available. Record source and retrieval time separately. A delayed quote received while the exchange is trading may be an intraday price.
2. Check that the previous close belongs to the preceding trading session. When the source omits it, leave the return unavailable. A historical chart can have gaps and is insufficient evidence on its own.
3. Compare Today, Markets, the country profile, the chart and the CSV for the same instrument and date. Confirm that a new close cannot inherit an older session’s change.
4. For secondary data, check revision timing and prices against the dated observations above. Yahoo’s 20 December EGX30 value of 50,302.90 differs from Mubasher by 0.02 points. Both give the same return at two decimal places.
5. The collector uses conservative local publication times and a limited list of known closures. A holiday missing from that list can suppress a daily comparison. Check the venue calendar before extending it.
