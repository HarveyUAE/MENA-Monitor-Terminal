# The news filter: trial, review and second look

Rules in [fetch_feeds.py](../scripts/fetch_feeds.py) decide which reports reach the wire. They go by words, so they lose some that matter. A one-week trial measures how many. Then a review, which no person has to attend, decides whether two AI readers may bring such reports back.

| When | What happens |
|---|---|
| 30 December 2026 to 6 January 2027 | **The trial.** [filter_shadow.py](../scripts/filter_shadow.py) asks a model about reports that the rules kept and dropped. Nothing on the site reads the answers |
| The first run after it ends, in the night to 7 January in Dubai | **The review.** [filter_review.py](../scripts/filter_review.py) decides by the test below and writes `data/filter-review.json` |
| From then on, only if the review says yes | **The second look.** [settle_filter.py](../scripts/settle_filter.py) asks two readers about dropped reports, about every half hour |

## What belongs on the wire

The owner set this scope on 30 December 2026 and 1 January 2027, and the last line of each list fills it in. Both readers and the examiner get these lists word for word.

Keep:

- Fighting, attacks and explosions in the region, including blasts whose cause is not known yet, such as the Beirut explosions.
- Attacks on commercial ships wherever they happen, such as the bulk carrier hit at Novorossiysk.
- Security agreements that involve the region's states, such as the Qatar and Türkiye plan.
- Disruption and recovery at the Gulf's main industrial and energy sites, such as the restart at Emirates Global Aluminium.
- An economy story from any country that clearly affects the Gulf, energy, shipping or the conflict.
- A new decision, event or official act in the region's politics, security, diplomacy, sanctions, energy, shipping or economy that an analyst would act on.

Leave out:

- Routine economic data from any country, such as a monthly inflation, trade or tourism figure. Türkiye's routine updates are the example given.
- Opinion pieces.
- Reviews of the year, lists, features and profiles, promotion and company publicity, sport, culture, tourism, consumer advice, local services, ordinary crime and accidents, and news with no bearing on the region.

## The second look

It works as in [SETTLING.md](SETTLING.md). The rules come first. `gpt-6-luna` reads what they dropped for its wording (a low score, no place in the title, an excluded subject), and `gpt-6.1-terra` reads, apart, only what the first one rates 0.8 or higher. A report comes back when both want it, and stays out in every other case. The collector adds it on its next run. An answer is kept in `data/story-relevance.json` under a hash of the title.

It only brings reports back. It never takes one off the wire that the rules kept.

## The test that the review applies

The readers answer about every dropped report that the trial flagged or sampled. The examiner of [the weekly accuracy check](ACCURACY-CHECK.md), `gpt-6.2-sol`, then reads what they would bring back, mixed with the closer calls that only the first reader wanted and with the 90 headlines in [news-relevance.json](../tests/fixtures/news-relevance.json) whose answer is known. The second look starts only when all four hold:

1. The examiner is right on at least 80% of the known headlines.
2. It agrees with at least 90% of what the readers would bring back.
3. They would bring back at least 20 reports.
4. At least 3 a day were not on the wire in any form.

Otherwise the rules stay as they are. Either way the owner gets one alert with the result. A review with answers for fewer than 95% of the reports decides nothing, and the next run tries again.

A rehearsal on the first two days of the trial, on 1 January 2027, passed. Of 205 dropped reports the readers would have brought back 50, and the examiner agreed on 48. About 19 a day were not on the wire, among them Kingdom Holding's sale of $2 billion in foreign stakes, a video of the attack on a bulk carrier off Novorossiysk and the security plan of Qatar and Türkiye. The examiner was right on 77 of the 90 known headlines. The review decides again on the whole week.

## What this cannot prove

- No person judged any report. The known headlines were labelled before the scope was set, so a few of their labels differ from it.
- The examiner comes from the same company as the two readers and gets the same instructions, so they tend to agree. An independent AI reviewer of the rehearsal, from another company, wanted about 41 of the 50.
- Once the second look is on, nothing measures it again by itself. The weekly check sees the reports it brings back only when they reach the 50 leading stories.
- The trial asked about 250 dropped reports in a run and judged by headline, so the count a day is the least to expect.
- The rules also keep reports that fall outside the scope. The review does not change that: they rank low, and a wrong removal would cost more.

## The trial

Every four hours it reads the feeds with the collector's own code and notes each verdict of the rules. It judges up to 250 dropped and 150 kept reports it has not seen, in an order set by a hash. Each gets a relevance probability, a kind and a seriousness from 0 to 4. Its questions were written before the scope, so a flag is a report to read and not an error. Reports that other checks remove first (expired, blocked outlets, features) are not covered.

- `flags`: dropped reports rated 0.8 or higher, and kept ones rated 0.2 or lower. A dropped report whose story already seems to be on the wire carries that headline in `wire`.
- `samples`: about one judged report in 40, whatever the verdict.
- `totals`: counts for each rule.

The first run also scored the model on the 90 known headlines: it kept 52 of the 53 wanted ones and 8 of the 37 others.

## Cost and switches

The trial spends at most about $0.25 a UTC day, and nothing once the site has used 75% of `AI_DAILY_USD`. The second look stops at about one cent a day. It starts with the newest reports, and what it doesn't reach stays as the rules decided. Set the repository variable `FILTER_SHADOW_DISABLED` to `true` to stop the trial and its review, and `SETTLING_DISABLED` to stop the second look. To go back to rules alone, set `"on": false` in `data/filter-review.json`. To repeat the review, delete that file.
