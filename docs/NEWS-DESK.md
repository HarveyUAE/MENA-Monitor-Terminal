# News desk review · 21 December 2026

## What readers can do

**Stories** starts with five ranked developments where available. Use **All** to see lower-severity reporting, or **Wire** to sort by the latest matching report. A story still opens with the full set of evidence, even when only one report matched. The reader separates the lead article’s publication time from the latest report in the cluster. Use the arrows to move between stories and Escape to return to the list.

**Coverage & languages** opens the reporting timeline and a theatre-by-topic table for 6, 24 or 72 hours. The table covers the available wire, independent of the current filters. Each report counts once, under its story’s theatre and its own topic. Some reports have no classified topic. A count measures available coverage. An empty cell cannot establish that nothing happened. Select a time bar or table count to open that slice in Wire. Those links carry fixed start and end times in the URL. The underlying archive keeps rolling. The Published filter instead follows a rolling window.

**Feed health** shows the scheduled check separately from the fast check. A feed can respond normally yet provide no qualifying articles. A publisher may have several feeds. Candidate counts precede duplicate removal and final selection. Check the date, recorded exclusions and source failures before interpreting a coverage gap. Searches in News run locally. **Search 7 days** explicitly sends the keywords to the Worker for a broader headline search.

## Comparing different headlines about one incident

Open **Compare headlines** on the wire, **Compare incident coverage** in the reader, or the links in a map popup. Each story retains its own publisher links, event ID, timeline and evidence. A link never counts as a second newsroom. Selecting a headline leads to its own coverage.

* **Same incident** can share a wire slot and map marker. The collector looks for a shared UKMTO reference, a named or numbered vessel with matching action and place, or a crash with matching city, vehicle types and death toll. Where these selectors apply, Today, Analysis, Markets, alert context, Ask and briefing inputs can use the shared identifier to avoid repeat selections.
* A crash report can omit the vehicles when a more detailed report gives both vehicles and both casualty figures. Each account must describe the same city and crash within 12 hours, report the same double-digit death toll and agree with that detailed account on the vehicles or the injury count. A publisher’s opening sentence may supply the injuries if it explicitly links both figures to the crash. Conflicting details or two plausible crashes block this comparison.
* **Possible match** keeps stories separate. Two vessels hit in Hormuz within hours may describe different attacks. A recent, high title similarity score can extend the comparison window from four to eight hours. The same model can suggest a comparison for talks involving two named people and a place within six hours, or reports of an assassination and blast in one place within an hour. The interface labels these suggestions **AI-assisted**.
* The existing batch covers up to 60 English headlines. Scores expire after two hours and must match both titles. Minimum cosine similarity is 0.90 for Gemini or 0.80 for OpenAI. This comparison makes no new API requests. Missing or malformed scores leave the rules for named incidents and short-window vessel comparisons available.
* Each scheduled edition compares eligible English leads from the last day. A group holds at most five leads and every pair must agree. The collector rejects detected conflicts such as different ship counts, places or actions. It omits links on held or stale editions. Original-language headlines and new Worker-only reports remain outside this pass.

## Reading original reports

**Languages** offers up to four dated reports per feed across twelve Arabic, French, Persian and Turkish feeds. Each headline links to the publisher. The collector checks the publisher host, an explicit geographic reference and a topic match. Place searches lead to English coverage and can surface unrelated developments. The filters can miss local idioms, secondary locations and updates without a geographic reference.

The scheduled snapshot stores these reports in a separate `regional` section of `feed.json`. The section is absent during editorial holds, a failed review check or a stale edition. Original headlines do not feed automatic event matching, evidence counts, alerts or AI prompts. Any translated claim for the English wire still requires the existing review process.

### Distinct attack sites

Reports of attacks in different named cities stay separate even when the rest of the headlines match. For example, a drone strike in Khartoum and one in Omdurman get separate source counts and timelines. Khartoum North and Bahri are treated as the same city. The check uses a limited list of places and looks for an explicit incident location. When a report names multiple sites or only a wider region, the location check makes no decision. Other grouping rules still apply.

### Leadership reports

Reports about attacks on leaders of Hamas, Hezbollah and Kataib Hezbollah stay separate when the wording directly connects a leader to one of these groups. A shared spokesperson or an unnamed commander cannot join two identified targets. Reports of targeting alone or deaths of bystanders can appear as related coverage without corroborating a leader’s death. This check covers specific English wording. It cannot distinguish every individual in one organization or resolve ambiguous affiliations.

## When a publisher fails

The scheduled collector checks direct feeds first. A request failure, an empty feed, unusable dates, expired reports or a feed with no valid current article links can activate a backup in the same check. The backup continues during publisher backoff and returns to standby when the direct feed works again. An editorial filter alone never triggers it.

**Publisher searches.** Sudan Tribune, Arab News, Arabian Business, Morocco World News, The North Africa Post, Enab Baladi, +972 Magazine, News of Bahrain, Offshore Energy and The New Arab have dedicated Google News searches. Each match requires the publisher name, its declared HTTPS domain and a Google News article URL.

**Additional direct feeds.** These four publisher feeds work even during a Google News outage. Each has its own retry schedule.

| When coverage fails | Additional reporting |
| --- | --- |
| Sudan Tribune or Radio Dabanga | Radio Tamazuj, Anadolu Agency’s Africa desk and Africanews for Sudan |
| Morocco World News, Echorouk, African Manager or Libya Herald | Africanews for the affected country. A North Africa Post outage activates all four countries. |
| Splash247, Seatrade Maritime News or Offshore Energy | Africanews for shipping at regional waterways |
| Khaleej Times UAE, business or world section | Only the failed sections from the publisher’s general feed, after the usual retry for truncated XML |

Each direct backup can contribute up to four reports to an edition. The collector gives priority to the newest qualifying report for each active area, then fills remaining slots by publication time. Normal holds, publisher limits, duplicate checks and story selection still apply. Reports retain their publisher and rating. A related report may cover a different event and does not by itself confirm a missing account.

In **News → Coverage & languages → Feed health**, search for **backup**, an affected publisher or an area. The original failure stays visible. Candidates passed the initial filters. **On wire** counts reports from that route in the published edition, including retained reports. **New this check** counts first arrivals among them. A dedicated search gets no credit for the same URL supplied by a general search. Older editions without route tracking show combined Google News counts. Partial, stale and curated editions withhold placement counts.

## Measuring source dependence and delivery

The [News comparison workflow](../.github/workflows/news-comparison.yml) runs every six hours. Read the **Development coverage** job summary for the latest edition. Run `python scripts/development_coverage.py --local` with at least 37 hours of Git history for the underlying links and headlines. Moderation holds suspend the audit. Keep local review text out of CI.

### Which sources matter to this edition?

The unit is a ranked claim in one edition. Only current evidence members with matching source IDs, versions and event IDs qualify. The audit verifies the original independent count and keeps official, disputed or withheld, unverified and out-of-scope cases separate. A ranked claim can be attributed to a speaker. Independent articles about the statement do not verify the underlying allegation.

- **Publisher** groups a publisher’s direct and Google News routes. **Origin** uses recorded agency credits and newsroom families. The two tables answer different questions and should never be added together.
- **Present** counts claims with at least one eligible report from that source. **Reduced** counts claims where the independent count falls after removing all that source’s reports and running the production copy checks again. A retained copy can replace the original representative. If removing a copy changes comparison order and increases the count, the JSON records that separately.
- **Sole** means removal leaves no eligible newsroom. **Below two** means a claim with two or more drops below two. Neither determines the reader’s evidence label. The exercise holds the claim and membership fixed. It cannot establish who broke a story or what the ranking would have been after an outage.
- **Priority** counts reductions on claims at severity 3 or higher, or on Top Developments with a matching edition, event ID and title. Investigate high dependence alongside the outlet’s health and coverage area. A regional publisher with few reports can be the only source for an important development.

### How long did delivery take?

Article timing covers versions first observed in the last 18 hours. Start with the published timestamp and stop at the first successful edition containing the canonical URL and exact title. A later reappearance is not a new delivery. Direct and Google News figures describe different mixes of articles. Feed availability, editorial selection, syndication, polling and publisher clocks can all contribute to a delay.

The priority table uses the earliest publication and earliest observation across **surviving eligible reports for each current claim**. It requires valid timing for every one of them and preserves ties. An earlier report could have fallen off the wire. This measure cannot establish elapsed time since the incident or time to the reader’s screen.

Exclude changed publication clocks, retitled URLs, earlier recorded arrivals, missing baselines, gaps over 45 minutes and reports predating direct or backup monitoring. The tail statistic is the nearest-rank 90th percentile, shown for ten or more observations. Review `sources.arrivals.late` for articles over 45 minutes and `sources.dependence.details` for the corresponding claim-level measurements and removal counts. No placement, credibility or ranking rule consumes these results.

### What might be missing?

Keep the outside sample separate from direct feed controls. Open a reference and check the wire, archive, article and any earlier account for the same action, time, actors, location, quantities and attribution. A detail buried in an article may be a discovery problem. A publisher’s recap may describe an earlier incident. Classify those separately from possible gaps. Article medians use exact URL and wording with usable timing. Signed detail minutes can also describe earlier wording alone. Do not pool overlapping runs. To track an article version across runs use the publisher and the version token, computed from canonical URL, newline and exact title.

## Findings and measurements

The starting point was [299686f](https://github.com/HarveyUAE/MENA-Monitor-Terminal/tree/299686f), with the full feed checked at 18:30:49 UTC. The scheduled replay combined those published reports with the XML of 11 newly sampled feeds. Existing sources were not all refetched. It used cached publisher links and disabled fresh article retrieval and AI generation. This is a one-edition comparison. Live performance may vary.

| Measure | Published snapshot | Local replay |
|---|---:|---:|
| Configured scheduled feeds | 113 | 124 |
| Retained reports | 580 | 576 |
| Direct publisher names | 57 | 65 |
| All publisher names, Google relay suffix removed | 91 | 97 |
| Maghreb reports | 6 | 12 |
| Events carrying evidence and impact | 60 | 160 |
| Reports with event IDs | 203 | 334 |
| Theatres represented by indexed events | 9 | 15 |
| Indexed events with primary records | 0 | 20 |

The replay introduced 26 URLs. Boundaries between Jeddah and Jazan strikes, and between Saudi and Yemeni port targets, now prevent two observed false joins. Court proceedings over a historical blast no longer trigger a fresh military alert. Road casualties are distinguished from attacks.

The [deployed Worker](https://mena-desk.mena-terminal.workers.dev/health) reported revision 86f18b47, matching [deployment 50851097145](https://github.com/HarveyUAE/MENA-Monitor-Terminal/actions/runs/50851097145). Its 18:42 UTC edition reported 28 direct sources, two quiet and two failed, with 248 headlines. Arab News and The New Arab returned 403 in the sample. The separate Worker replay used the same publisher responses for both selectors. Publisher names rose from 37 to 47 in the 250-row edition. Searchable URLs in the edition rose from 250 to 541. The Worker list grows from 32 feeds to 39. Direct and scheduled catalogs overlap.

The repository declares one Worker with a shared NewsWire Durable Object. The three-minute cron and 15-minute headline dispatch were operating. Public checks cannot show private account-wide inventory, cost or logs. Separate aircraft endpoints returned 502 and the optional fire and internet-outage layers were unconfigured during the check. These are outside News ingestion.

## Comparison and remaining gaps

* The [fixed publisher replay](https://github.com/HarveyUAE/MENA-Monitor-Terminal/actions/runs/50841545925) reached 13 panel feeds. Seven of the 20 selected URLs appeared in the published MENA feed. A three-run comparison should track both URL overlap and human-checked event matches. A different publisher may cover the same event.
* [World Monitor](https://www.worldmonitor.app/docs/data-sources/news-and-feed-aggregation.md) separates direct collection, digest caching and unverified leads. Its [regional catalog](https://raw.githubusercontent.com/koala73/worldmonitor/main/scripts/shared/news-catalog.json) includes Arabic, French, Turkish and Persian feeds. The terminal retains its English publication rule. A future translation pilot should keep original text, source link, timestamp and language together, measure errors with bilingual review, and exclude translations from independent corroboration.
* [GDELT](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/) links volume changes to supporting reporting and separates source geography from subject geography. The new heatmap uses event location, with no claim about publisher nationality. [Ground News](https://ground.news/blindspot) highlights uneven coverage. The reader compares attributed headlines and reporting origins without assigning political labels.
* The target of eight approved updates in the ten leading stories was retired on 1 January 2027. It was met in 24 of 672 readings on 14–20 December and in none on 25–31 December: the last desk review was on 19 December, and the site publishes without human review. [The weekly accuracy check](ACCURACY-CHECK.md) replaces it, with an AI examiner marking 50 leading stories.

## From publisher to downstream use

**Who leads.** A story leads Today for twelve hours after its last step (see **Key events**; `newFactAt` in the feed). Condemnations and repeats do not renew it. Then the first serious story with something new takes the top, a Gulf one before others, and the old leader stays right below it. The new leader needs two independent newsrooms and at least 80% of the old leader's ranking score. A claim, one side's account, a round-up or a drone that was stopped without harm does not take the top (`freshLead` in `events.js`). If there is none, the leader stays. A story that is not confirmed (a claim, one side's account, a single newsroom) gives up the top at any time, but only to a confirmed story with something new and at least 80% of its score. It then sits right below, still marked as unconfirmed.

**Key events.** `scripts/key_events.py` reads a story's headlines in time order and marks those that add a step no earlier one had: a first or higher toll, another incident, blame by a new accuser, a denial, an interception, envoys sent and their arrival, talks, an agreement, a truce, an alert, an evacuation call, a closure and a reopening, sanctions, a vote, an arrest, an execution. These add none: a repeat, a condemnation, a round-up, analysis, something that "could" happen or did not, what a headline only mentions as background ("… amid protests"), and a report about another place. "Another attack" needs a headline that calls it an attack; otherwise the label is "Another incident". The same phrase ("two more tankers") within six hours is one step, and so is a warning, an alert or blame retold with nearly the same content (`retold`), unless another side now gives it. A headline that gives a total ("since August", "this week", "since dawn", "over past day") never supplies a number, so a story about the day's toll can miss a rise worded that way; a toll "over weekend" or "in less than 24 hours" does count. A figure must count people killed, hurt or missing, not an age, a date or "no one", and must be above the last one. "Commander, 3 Iranians killed" gives no figure, because the number leaves someone out. The reader opens a story of more than five reports on this list, each step named above its headline, with **All** beside it. **First report** is the first one about this event, which may not be the oldest in the group. A story with no steps shows its key reports as before. A label says what a headline reported; it is automatic, can be wrong and confirms nothing.

**Ranking.** The feed scores severity, source grade, materiality and Gulf exposure alongside freshness and independent reporting. The score halves every 24 hours from the last substantive step. A repeat can add corroboration without resetting that clock. When every item is a feature, analysis, roundup or other skipped report, the score carries another 12 hours of age. A missed step can therefore push a story down until the next detected development.

The second independent origin adds 25% of the base score. Three, four and five or more origins add 33%, 37% and 40% respectively. Unconfirmed accounts receive 85% of the resulting score. The ranking weights are editorial choices. They do not change the evidence label or represent probabilities. For conflict outside the Gulf and Hormuz theatres, a GCC country must appear in the lead report’s tags or in two independent accounts carrying its claim to confer direct exposure. Other country tags remain searchable.

Today and News lead slots use a rolling 36-hour window from the last development. Legacy events without a development timestamp use their latest report. Today requires severity 3 or above, or 2 when at least three newsrooms report it and it is no accident. Older reporting stays available in the News groups and chronological wire.

When three or more lead slots cover one theatre, the desk checks the next page for a serious confirmed development from a theatre with fewer than two slots. It must have two independent origins, a step within 12 hours, at least the displaced story’s severity and 85% of its score. The first two slots, confirmed and official stories, severity 5 and the first two hours of an emerging story are protected. This is a preference, not a quota.

`tests/fixtures/key-events-benchmark.json` holds 169 stories (1,298 reports) labelled by hand, 117 of them by an independent reviewer. It shows when a change makes the detector worse (a step shown as the first report is left out of the count). It does not show how well it does on new stories, because every label was used to correct it. New stories are much harder. On 52 that the reviewer labelled before the run, the version before the last corrections found 9 of 25 steps; of its 24 marks, 9 were right, 6 could go either way and 9 were wrong, mostly the same news in other words.

**Which reports make one story.** `scripts/same_event.py` scores every two reports of an edition on their wording: how much of each headline the other also tells, in its headline or first lines, how many hours lie between them, and whether they name another place, figure, price move or speaker. Two stories join on their closest pair of reports (80%) and on all their pairs together (20%), and never when the reports are far apart on average. So one report that resembles two events no longer chains them, as it did when a report joined on its best match alone. Ship notices, tracked votes and the collector's own conflicts (`conflict`, `compatible_incidents`) still keep stories apart. No AI is asked.

`tests/fixtures/same-event-benchmark.json.gz` holds nine editions of 580 reports, grouped by AI readers that did not see the site's grouping. Five set the weights. On the other four the change took the reports filed with another event from 51 to 38, the stories that held one from 34 of 215 to 28 of 232, and the events on more than one card from 167 to 138 of 266. About half of the events that several outlets reported still sit on more than one card, mostly a reaction or a later angle beside the main story. `python scripts/fit_same_event.py` repeats the count, and `--fit` refits the weights. Once someone has looked at a day's mistakes, it can no longer show how a change does on new stories: label another day.

**Death tolls.** `scripts/death_tolls.py` gives the headline to a later report of the same event that counts more dead, if it comes from an outlet at least as reliable as the headline's or from two outlets, one of them independent. An outlet stands behind the last number it gave. The toll goes down only when no outlet stands behind the old number any more and two outlets, or one that says it corrects, give less. A later high count does not take the headline once more outlets have given a much lower one after it. A toll that more than triples at once needs two independent newsrooms that give about as many or more. When the headline or another report with its number names an attack, a count half as high again must come with a report that names an attack or a death toll, since "Israel kills 31 in Gaza" may be the whole day. A round-up, an analysis, an answer to the attack or a "second strike" never brings a new toll. A count twenty times another, totals for a period, "another 12 killed", a count "across" a territory under a headline about one attack, and a number for part of the dead are not this event's toll. Reports with the replaced toll still stand behind the event, and the new number needs its own two newsrooms, or the card says **Figures unconfirmed**. When reports of the same hours disagree, the open story names the counts and who gives them, the headline's first.

In 90 archived editions of 17 December to 1 January, an AI judge found an outdated toll in 14 of 104 stories with differing counts before this rule and in 7 of 95 after it. Most of the seven rest on one later report from a less reliable outlet.

**One headline, one event.** A story groups reports that belong together: the strike, the condemnations of it, its later toll. `scripts/claims.py` asks what each report does with the headline's own claim. It *carries* the claim, *reacts* to it, or is *related* (another place, another toll unless the report says the death toll rose, an interception under a headline about a strike, a denial or the opposite: "not mines" under "hit mines", "reopens" under "closes"). The collector stores the last two as `claimRole` on the report. All reports stay in the story, and these rules follow from the role:

- **The evidence label counts only reports that carry the claim**, and the ranking uses the same number. Ten governments condemning an attack do not confirm who did it, and an official condemnation does not make a militia's claim an official record. The card says "9 of 34 outlets report this". When a filter hides the lead, or a reader opens a condemnation from inside the story, the label and the note are left out, because they are about the event's headline. The timeline marks a second newsroom only on a report that carries it.
- **The headline is one that others share.** A headline whose claim no other newsroom reports gives way to one that at least three do (`shared_claim`).
- **The summary has to fit the headline.** Text about another place, toll or event, or from a condemnation, is not shown under it, even from the same page. Text that restates the headline comes before text that adds background. With neither, the card has no summary.
- **The line of context is never about the reports.** It is a figure from this site's own data that fits the story's theatre, countries and headline.

The rules read wording, so they make mistakes. `tests/fixtures/claims-benchmark.json` holds hand-labelled pairs from the site's own stories: 150 from the author of the rules, partly used to tune them, and 110 that a second reader drew and labelled first. On both, about 85% of the reports that carry a claim are found. Of the reports counted, about 79% carry it in full, 18% in part and 3% not at all. Both sets have since been used to correct the rules. On 110 unseen pairs that the second reader drew afterwards, 93% of the carriers were found and 11% of the counted reports did not carry the claim, so read a count as close, not exact. A miss lowers a count or leaves a summary out, so the page says the other outlets "react to it, cover another part of the story or could not be matched". `scripts/test_claims.py` fails when agreement drops.

**One side only.** A country's past seven days also shows one serious event a day that at least two state or partisan outlets carried and no other outlet did, marked "State or partisan sources only".

1. The Worker reads a fast subset. The scheduled job runs the more complete collection, applies holds, publication windows, language and relevance rules, then prefers direct publisher links over duplicate distribution. Feed diagnostics retain exclusions and latest publication times where available.
2. The collector groups incident reports and computes severity and reporting origins. Two AI readers settle the matches, severities and source labels that its rules leave in doubt, as [How doubtful stories are settled](SETTLING.md) describes. It keeps the original top 60 ranking slots, then reserves evidence capacity for quieter theatres, topics, primary sources and multi-report clusters up to 160. Single-source stories can remain on Wire below the Signal threshold.
3. A ranked story gets one line of context when a figure or threshold from this site's data fits it: a port's calls against a usual week, a state's share of exports through Hormuz, what a scenario needs to come true. Rules in `scripts/story_context.py` choose it, the source is named beside it, and counts older than ten days are not used. No model is asked. At most three stories carry the same line, and News does not repeat one among its leading stories.
4. The reader shows source evidence, related developments and links to the corresponding markets, countries or scenarios. Shared entities represent associations. They do not prove causality. **Pick three to read** (in the ⋯ menu) sends at most five visible leads to the existing API when selection is needed. It accepts only valid row IDs and falls back to list order. Displayed headlines and excerpts come from the source rows.
5. The Worker retains eligible headline history for seven days independently of the 250-row display cap. Older missing editions are not backfilled. Held and stale snapshots cannot seed new search entries. Live health, the next published feed and the benchmark workflow must be checked after release.

## Release checks

The existing main-branch workflows deploy the Worker, verify the revision, and publish the next snapshots. No new infrastructure or keys are required. Check the next two editions for fresh timestamps, direct and contributing feed counts, per-feed errors, search results and lines of context. Compare the next scheduled panel runs with the same publisher set. Keep differences in source mix separate from any change in independent corroboration.

## One story and its reports

When readers see five copies of a headline, the map should show one story. Its popup offers **Compare 5 reports**, with links to each publisher and the coverage for that report. The map first uses the durable event ID and keeps the older keys for deep links. Separate events with matching lead headlines can share a pin when the location agrees and publication times fall within 24 hours. The comparison ignores case, common punctuation and a trailing credit matching the publisher. A different action, figure or place can still produce a separate pin. Paraphrases without a shared event ID may remain separate.

News and Live TV group matching leads with access to the separate records. Today, the market panels and Analysis select distinct stories before filling their lists. Analysis gives priority to reporting tied to the selected scenario indicator. These display rules leave original evidence and source counts intact.

The keyword watchlist counts distinct stories in the last 24 hours. **Distinct stories matching** lets a reader set a threshold on developments. **Wire items matching** measures report volume and retains the meaning of previously saved rules. Breached market, country, scenario and chokepoint alerts can show related reporting. The measured value alone determines the breach.

Ask picks the best matching original in each story and preserves its date. The daily brief checks the same publisher links across Situation and the wire, then removes repeated headlines before assigning citation numbers. A story's prominence or the number of copies never establishes independent corroboration.

## Following a story across editions

An event can change its lead, gain reports or fall below the ranked list. The engine compares source membership across successive wire editions before assigning IDs. When a group splits, just one child can retain the ID. The child with the surviving exact lead takes precedence. Otherwise the engine looks for a majority, with a fallback to the original root for legacy records without a lead. When groups merge, only a dominant parent can pass on its identity. An ambiguous merge starts fresh. Once all supporting reports have left the wire, the engine cannot guarantee continuity.

The reader and the feed check for incompatible outcomes and locations. A blockade, a commander’s death and the resumption of flights can all concern the same airport while requiring separate evidence. Numbered UKMTO notices stay separate from press stories. An explicitly attributed projectile report can point to a possible notice when the details identify one candidate within the last day. Two plausible notices leave the link unresolved. A possible link contributes no confirmation or extra source to the assessment.

The timeline distinguishes reporting milestones from material changes. Amended official notices retain their publication time. A detected revision records when the engine observed it. Replaying the same evidence should leave the material revision unchanged. A cached article used for a summary must still belong to the story and match the source version. If a publisher reuses a URL for another story, a detached saved copy opens from local storage and has its own controls. Its link only works where the copy is stored.

## Changes since a story was read

Reading a live story records its edition timestamp beside the hashed event ID in this browser. Marking stories read in bulk also sets that baseline. The News card shows **Updated** and the story returns to **Unread** when a supported change was observed after the baseline. Opening it shows **Since you read this story** with the collector's detection time, current headline and publisher link. Report times remain in the timeline. The reader acknowledges the edition after rendering those details. Older read entries have no timestamp and keep their read state until the next explicit read.

The collector compares successive editions of the same event. It can record a reported development, revised figure, correction, first direct official source, independent corroboration, or change to a reviewed assessment. Corroboration needs a transition to confirmed evidence and a new independent reporting family. A changed figure and corroboration can come from the same publication. A revised count at one URL can also qualify when the surrounding headline is unchanged. That case shows only the current figure. These are reports about an event. A publisher's claim alone does not establish that it happened.

Routine edits, repeated coverage, reactions, related stories and ranking movements do not by themselves reopen a story. The event carries at most eight changes, with pointers to current sources. The reader suppresses comparisons on stale, curated-only and saved historical copies. When the supporting report disappears, the comparison can disappear too. The last 24 change fingerprints help prevent duplicate notifications if a report returns. This is a recent comparison for continuing stories, not a permanent correction archive.

## Which reporting counts

Open **How counted** on a story to inspect the links behind its assessment. The reader separates article count, publishers, families across the whole story and eligible newsrooms covering the headline. One representative report is linked for each counted newsroom. A wire credit such as **Reuters via Al-Monitor** identifies the origin and the host. The link opens the host. An official record has its own evidence category and need not have any independent newsroom coverage.

The collector first separates reactions and incompatible claims. A report about a strike on a power station cannot corroborate the interception of a drone. A different number of affected ships can still be a development in the story. It cannot verify the earlier count. The collector excludes related reports from headline summaries and separates reports citing other coverage, ineligible sources and shared material from the newsroom count. Headline figures for deaths, injuries and missing people are checked separately before an incident receives a corroborated label.

For eligible articles, the collector resolves explicit wire credits, groups publisher aliases and compares the available text. It compares headlines when a full excerpt is unavailable, checks matching excerpts under different titles, and avoids counting a host again for carrying copies of two other outlets. The same checks inform ranking, the corroboration timeline, changes since reading and the evidence breadth checks for theatre levels. The risk model still permits a single highly graded report in specified circumstances.

The count estimates editorial independence from the published material available to the terminal. It cannot establish whether anonymous sources are different people, identify every uncredited rewrite or verify the reported event. An attributed statement can have several reporting families while still depending on one account. Repeating that account does not earn a corroboration boost in ranking.
