# News filter trial

For one week, [filter_shadow.py](../scripts/filter_shadow.py) asks OpenAI's [Decisions API](https://developers.openai.com/api/docs/guides/decisions) (GPT-6 Luna) about reports that the relevance rules in [fetch_feeds.py](../scripts/fetch_feeds.py) kept and dropped. It answers two questions: do the rules lose stories that matter, and do they let noise through? The feed, ranking, risk scores and pages never read the results.

## How it runs

- Every four hours it reads the feeds with the collector's own code, and notes each verdict of the relevance rules. Reports that other checks remove first (expired, blocked outlets, features) are not covered.
- It judges up to 250 dropped and 150 kept reports it has not seen, in an order set by a hash. Only the public headline, outlet and short summary are sent.
- Each report gets a relevance probability, a kind and a seriousness from 0 to 4.
- The first run also scores the model on the 90 labelled headlines in [news-relevance.json](../tests/fixtures/news-relevance.json). The rules were tuned on those, so their own score there proves nothing. If the model keeps fewer than 90% of the wanted headlines, or more than half of the unwanted ones, the trial holds there and judges no live reports. An incomplete check is repeated on the next run. To test again after changing the questions or the model, delete `data/filter-shadow.json`.
- It stops seven days after the model passes that check, and on 10 January 2027 at the latest.

## Limits

It spends at most about $0.25 a UTC day, and nothing once the site has used 75% of `AI_DAILY_USD`. Expected cost is well below that. Set the repository variable `FILTER_SHADOW_DISABLED` to `true` to stop it. Held stories are removed from `data/filter-shadow.json` by the job itself, so delete that file when you stop the job. Spending is in [filter_shadow.json](../data/ai-usage) with the other jobs.

## Reading the results

Open a run's summary in Actions, or `data/filter-shadow.json` for everything stored.

- `flags`: dropped reports the model rates 0.8 or higher, and kept ones it rates 0.2 or lower. A dropped report whose story already seems to be on the wire is counted as `covered` and carries that headline in `wire`. The match is by shared words, so check it before you dismiss the row.
- `samples`: about one judged report in 40, whatever the verdict. Label these by hand to estimate how often the rules and the model are each wrong. Kept and dropped reports are sampled at different rates, so work out each group on its own. The flags alone cannot show that.
- `totals`: counts for each rule. A disagreement is a report to read, not a proven error.

Change the live filter only if a person's reading of the flags and samples shows a clear gain.
