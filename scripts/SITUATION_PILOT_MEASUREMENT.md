# Situation pilot acceptance measurement

## Priority release timing

Run the observer from an always-on machine with a synchronized UTC clock and direct access to the official endpoints and public GitHub Pages. Use a new local journal for each run. The observer reads public data and appends only to that journal.

```sh
python scripts/measure_situation_pilot.py observe /tmp/situation-pilot.ndjson --every 5
python scripts/measure_situation_pilot.py report /tmp/situation-pilot.ndjson
```

Leave it running for at least seven days and 15 minutes. Use one observer per file. The first successful direct and Pages samples seed the baseline. The output reports baseline source records and any additional Pages records excluded from the new-release cohort. The cohort includes each newly observed in-scope UKMTO incident ID or OFAC action link through day seven. A revision at the same ID remains outside this cohort. The source reads reuse the pilot's own scope and parsing rules. Check representative raw official records against them when reviewing coverage, especially if a source looks unexpectedly quiet. A plausible-looking partial publisher response can escape these checks.

The same local clock times three independent requests. An appearance lies between the start of the last successful request where the record was absent and the completion of the first successful request where it was present. An OFAC action date and a UKMTO notice creation timestamp are recorded as context. Pages' internal `checkedAt` is kept for diagnostics. The metric uses the separately observed request times throughout. It describes the official endpoints and the cache-bypassed public Pages JSON as seen from the observer. Browser caching, candidate selection, rendered eligibility, intermittent appearances between polls and users in other locations remain unverified. The situation archive retains evidence for older links and carries no independent receipt clock.

The 95% target applies to the observed cohort. Use the count within ten minutes and the count classified for the completed-bracket result. The full denominator includes confirmed deadline misses and indeterminate records. `within10mCountBounds` gives the lowest and highest possible pass counts in that denominator. An observed late appearance and absence at a successful Pages check after the latest possible deadline are separate outcomes. A result is unknown if the bounds straddle the target, there are no classified records, or any endpoint lacks a successful baseline and continuous bounded observations through the follow-up. The default seven-minute gap allows normal five-minute sampling and request duration while exposing larger outages. The report includes source-specific counts so a small run or an empty source remains visible.

## Duplicate opening slots

Choose the sample length and observation time up front. At that time open the live Situation page at `#situation/all/7d`, wait for its data to load and copy the first 25 rows using the browser console. Change 25 if a different sample size was chosen. Record the page URL, UTC observation time, sample limit and any coverage warning alongside the CSV.

```js
const quote = value => '"' + String(value).replaceAll('"', '""') + '"';
const rows = [...document.querySelectorAll('#sitList .sit-row')].slice(0, 25);
copy([
  'slot,url,title,group',
  ...rows.map((row, index) => [
    index + 1, row.href, row.querySelector('.sit-row-title').textContent.trim(), ''
  ].map(quote).join(','))
].join('\n'));
```

Save the CSV and inspect the linked evidence before filling every `group` value. Use the same group label for slots covering the same underlying incident, including follow-ups that belong on its timeline. Use a different label for a distinct development. Multiple reports inside one slot occupy one slot. Count repeated slots after the first occurrence in each group. Keep every captured row, including any with the same URL. An unlabeled row makes the sample result unknown.

```sh
python scripts/measure_situation_pilot.py duplicates /tmp/situation-opening.csv
```

The result describes this labeled snapshot. Alongside it, review any rendered AI-assisted copy claim by claim. Check that each factual proposition has a linked source that supports it, and record the proposition, link and verdict. Claim support requires that evidence review.
