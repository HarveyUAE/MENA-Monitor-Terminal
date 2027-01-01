# MENA Monitor

> **Beta.** Levels, scores, scenarios and briefs are written automatically and nobody reviews them before they are published. [What to test and how to report](CONTRIBUTING.md).

**Live site:** [harveyuae.github.io/MENA-Monitor-Terminal](https://harveyuae.github.io/MENA-Monitor-Terminal/)

Geopolitical and market risk across 20 MENA economies and 11 active theatres — live headlines, maritime chokepoints, ICD-203 probabilistic scenarios, 20-country risk scorecards, where published views differ, Gulf markets, regulatory wires, and a 4-screen live TV watch wall in one zero-build web application.

## Reading the region

The 60-second briefing on Today separates new developments from dated desk analysis and the next item to watch. Follow topics to personalize it. Under More → Display & Density, choose Compact, Standard or Reading. The color scheme is independent of density.

- **Data quality.** Open Methodology → Data freshness for feed availability, official-source check times and current assessment coverage. A retained source can be out of date even if the overall feed just refreshed. Daily tanker estimates and weekly PortWatch vessel counts have different coverage.
- **Research.** In Deep dives, build an issue dossier from a theatre, topic or both. Export citations from the filtered research library as RIS. Matching a topic does not imply that publications independently confirm one another.
- **Markets.** Compare dated closes or select an event date. The event study reports observed moves, with actual trading dates where available. It cannot establish causation or intraday returns from daily data.
- **Map.** Select a reporting preset and open Event replay under On the map. Replay reveals dated events within the selected time window. It uses currently retained records, so it cannot reconstruct earlier versions of a report or historical risk shading.
- **Forecasts.** The ledger scores only after the UTC resolution date, once the desk supplies a case ID (or `other`) as `resolution.outcome` and a public HTTPS citation as `resolution.evidenceUrl`. Each valid pre-resolution date counts once. The multiclass Brier score sums squared errors across outcomes, then averages across dates. The unallocated “other” outcome has zero forecast probability. Repeated estimates of one event are not independent calibration samples.

Today keeps two theatre panels, country risk, upcoming decisions and followed situations visible. The shipping images are illustrations. Select a risk label for its assessment or Timeline for the combined reports. Iran and Hormuz retain separate risk levels. The Red Sea timeline also includes reports tagged with Yemen’s country code. Each panel reserves space for the latest report from each member theatre before filling any remaining rows by publication time.

Under Analysis → Theatres, open a profile and select News timeline. Switch between combined coverage and a single theatre. Expand a headline for the reader and publisher links. Copy link preserves the scope, for example `#theatres/hormuz/news/region` for combined coverage or `#theatres/hormuz/news` for Hormuz alone.

Today opens with Gulf headlines, the regional map and changes in the last 24 hours. Open a headline to read it in place. Use the arrows to step through the list, follow related reporting and return with Back, or close the reader to resume scanning. Market closes and scenario probabilities sit below the map. Use **60-sec brief** to jump to the desk assessment and watch items. Use the regional map to explore locations, or follow the [situation timeline](https://harveyuae.github.io/MENA-Monitor-Terminal/#situation) by day for Hormuz, the Red Sea and Suez, or Gulf sanctions.

[News desk review and coverage measurements](docs/NEWS-DESK.md)

Open **News → Coverage** to inspect the past 6, 24 or 72 hours. Pick a time bar or a theatre and topic to see its reporting in Wire. **Feed health** shows failures and exclusions. **Pick three to read** (⋯ menu) selects up to three visible leads and links to the reader and publishers. Search locally or choose **Search 7 days** for the Worker archive.

**News** opens a ranked list. Use Storylines to jump within the filtered results. **Stories** (the default) groups reports about the same event into one row with its lead headline, a one-line summary, an evidence label, the publishers involved and a small activity spark. **Wire** sorts events by latest update and bypasses Signal. Both views cluster reports and link to the underlying sources. Related conversations can appear under one headline, with separate evidence labels and reader links. Headlines open the reader, a side panel on desktop and a bottom sheet on phones (swipe down on its header to close), with the story's timeline, the reporting origins, primary records and the originals. Open sources brings original public reports and social posts into the same workspace; these leads do not count toward corroboration or change risk scores.

- **Evidence labels** replace letter grades. A card says "Official record", "Corroborated by 3 newsrooms", "Attributed, not independently confirmed", "Claim, not confirmed", "Partisan or state media only", "Reported by 2 independent newsrooms" or "Single source". The wording comes from the collector's own counts of independent reporting families, never from a publisher score. See [trust](trust/index.html). In the reader, **How counted** separates reports, outlets, reporting families and newsrooms, says what each leaves out and links to the reports behind it.
- **Milestones** mark the steps in a story's timeline: first report, official record, correction, number change, confirmation and update.
- **Cross-tab links.** Cards link to the theatre, scenario, market and country they touch; Today, Markets and Scenarios show the stories that bear on them and open the same reader. Opening a story from another tab and pressing Back returns you where you were.
- **Keyboard.** `j`/`k` move between stories, `Enter` opens the reader, `Esc` closes it, `s` saves, `m` marks the story read and moves on (on News only; everywhere else `m` opens the Map, and `Shift+M` opens the selected story's map), `/` searches, `?` lists every shortcut.
- **Saved searches and alerts.** Save the current filters under a name from the overflow menu ("⋯", beside the story count). A saved search can raise an unread count on the News tab badge (capped at "99+") when new matching stories arrive. Saved searches, read state and saved stories stay in this browser.
- **Saved stories** outlast the wire. Saving keeps a copy of the headlines, publishers, links, times and the publisher's own summary, and refreshes it while the story is on the wire. Afterwards it appears under "No longer on the wire" and still opens in the reader. Assessments are not copied, because they can be corrected later. Up to 500 stories are kept. Clearing the browser's site data removes them, and Safari can do so after seven days of use without a visit to the site.
- **Empty states give a reason.** For example "Signal hides 31 stories of lower severity that match these filters", with a button to show them.

## How it stays fresh

| Layer | What | How often | How |
|---|---|---|---|
| [Open sources](https://harveyuae.github.io/MENA-Monitor-Terminal/#signals) | Original Bluesky posts from eight accounts and four public web feeds. Separate from wire ranking, corroboration and scoring. | Hourly target | [Collector](scripts/refresh_signals.py) matches the account domain and stable ID, excludes replies and reposts, and keeps up to 15 regional items per source for 14 days. Source checks show failed attempts and the last successful check. |
| Listed ships | Ships on the US or UK list that crossed Hormuz, loaded at Fujairah or passed oil at sea in the last 7 days, or are in the area now | Hourly; lists every 6 hours | [`scripts/listed_ships.py`](scripts/listed_ships.py) writes `data/listed-ships.json`. Only an IMO or radio number counts, never a name. Our own matches use the numbers the tracker publishes. It adds some crossings from OpenSanctions (**CC BY-NC 4.0, non-commercial only**); set `USE_TRACKER_MATCHES = False` before any commercial use |
| Internet connectivity | Map layer: countries where fewer than half of the usual networks have answered from outside for three hours | Hourly | [`scripts/connectivity.mjs`](scripts/connectivity.mjs) reads [IODA, Georgia Tech](https://ioda.inetintel.cc.gatech.edu/) and writes `data/connectivity.json`. "Usual" is the median of 28 days and is held while a country is down, for up to 30 days unless the loss is near total. Yemen has too few measured networks. |
| FATF lists | One line on each country page | By hand, after the February, June and October plenaries | `data/fatf.json`. FATF refuses automatic readers, so the staleness check asks for the update. Not part of the risk score. |
| Ways around the straits | Under Markets, Shipping: pipelines and sea routes with capacity, last known flow and its date | By hand, at least every 60 days | `data/bypass-routes.json`, with the sources of each figure. The staleness check asks for the update. |
| A country's past seven days | In each country profile: up to two main stories a day that at least two outlets carried, with their level | Every headline run | `scripts/country_week.py` → `data/country-week.json`, an extract of `data/wire-archive.json` |
| City cameras | Under Live TV: Jerusalem, Mecca and Medina, started by the reader | Every three hours | `CAMERAS` in `scripts/refresh_tv.py` → `data/tv.json`, read through each operator's own channel |
| Shipping activity | IMF PortWatch weekly transit estimates at Hormuz, Bab el-Mandeb and Suez; from hormuz.data-tracking.net (CC BY 4.0), crossings of Hormuz and Bab el-Mandeb, low estimates of oil and gas leaving through Hormuz, dry cargo, and crude loaded at Fujairah with the latest tankers. Theatre levels, chokepoint reviews and scenario odds weigh these as estimates that cannot carry a change alone; the brief shows one key number for comparison | Checked hourly | [Collector](scripts/refresh_portwatch.py) compares the last two complete seven-day periods available across all three routes. It excludes today and labels retained observations. Calls at 11 Gulf, Gulf of Oman and Red Sea ports are shown under Markets, week against week and against an average week of 2025. AIS tracking can undercount traffic. The separate Vortexa series measures tankers per day. |
| Headlines | Public publisher feeds and scoped news searches (Bloomberg, BBC, FT, France 24, Al Jazeera, The National, EnterpriseAM, AGBI, Al-Monitor, Reuters & AP via Google News, shipping & energy wires), filtered to MENA, de-duplicated, clustered and Admiralty-graded | Targets every 15 minutes | The Cloudflare Worker cron dispatches the workflow every 15 minutes; GitHub's own schedule is an hourly fallback (`:07`). The workflow runs [`scripts/fetch_feeds.py`](scripts/fetch_feeds.py) and commits `data/feed.json` |
| Regional and scenario assessments | Regional levels, scenario probabilities and the AI daily brief | Regional levels every four hours; scenario odds daily; deep brief at 05:00 Dubai, written again only when the news overturns it | Written by OpenAI models, with Gemini and then OpenRouter as backup ([order](#ai-drafts)). [`scripts/refresh_risk.py`](scripts/refresh_risk.py) reviews levels and publishes the daily scenario review from [`scripts/scenario_shadow.py`](scripts/scenario_shadow.py); [`scripts/brief_fallback.py`](scripts/brief_fallback.py) makes the newest brief the day's edition. Rules are applied in code before anything is published. |
| Level check (comparison only) | Model-proposed theatre levels with the published rules applied in code | Once a day | [`scripts/theatre_levels.py`](scripts/theatre_levels.py) writes `data/theatre-levels.json`; published levels are unchanged |
| Country risk | 20-country, six-dimension scorecards and country profiles | Scores every five days; profiles every four days | An AI model reviews each dimension against the past week's reports in [`scripts/refresh_risk.py`](scripts/refresh_risk.py); each move needs a dated source and is limited to one point. Profiles are rewritten from cited reports only, and any field whose numbers are not in those reports is cleared. A new scorecard is published when at least 15 of the 20 countries have supported reviews; the others keep their scores. |
| Markets and research | Commodities, calendar and research publications | Four times a day, every six hours and every two hours, respectively | Scheduled collectors. Commodities retain source observation dates. Equity closes, sovereign credit and fiscal projections use dated source releases. |
| Figures kept by rule | The count of attacks on ships near Hormuz (UKMTO notices, 30 days) and its alert rule, the scenario indicators that name a price, and the market ranges of a scenario | Every headline run | [`scripts/live_readings.py`](scripts/live_readings.py), without a model. A range moves only when the price has been outside the range of the most likely case for 10 days, and never toward escalation; each case then keeps its distance from the price. |
| Publisher dates | The real date of each report that arrives through Google News, which dates old articles anew | Every headline run | [`scripts/publisher_dates.py`](scripts/publisher_dates.py) reads it from the article. A serious report that nobody else carries and whose date nobody confirms is not used as evidence. |
| Reported dates | Summits, votes, deadlines and expiries that a report on the wire or the UN Security Council programme names | With the calendar, every six hours | [`scripts/reported_dates.py`](scripts/reported_dates.py) writes `data/calendar-reported.json`. A model picks and names the event; the date, the quoted words and every name in the title must be in the report. Shown as tentative. |
| Backup schedule | Starts the refresh jobs while the Worker does not | Checked on every run GitHub itself schedules | [`backup-schedule.yml`](.github/workflows/backup-schedule.yml), from the Worker's own table |
| Live TV | 12 regional and business broadcasters with live YouTube embeds, plus 3 link-out only (15 in the directory) | Live | On Today, once the card is near the screen, it starts muted on an approved broadcaster stream or a privacy-enhanced YouTube embed. The TV wall is click-to-play with optional direct streams and ownership labels. |

**Methodology → Data freshness** shows the last published dates and expected cadence. Country risk and scenarios show their assessment dates on their own views, and the status strip, scenario card and "Where views differ" flag themselves when their data passes its expected cadence. Scenarios are shown by ICD 203 likelihood word, with the percentage secondary and a marker when a scenario moves into a different band. A recent feed check shows when collection ran, and dated observations show when the underlying data was recorded.

The browser checks the full wire and the edge fast feed in parallel every three minutes while visible. The wire labels the coverage and check time, while each story keeps its publisher timestamp.

**Today** opens directly. **Views** lets you switch workspaces and save a view. Today opens with one headline on the Gulf, a map with a risk level for each country, the scenarios and the main developments, then market prices, what changed, the theatres off the map, new sanctions listings, the daily brief and what is coming up. The mobile Map shortcut jumps to the map on Today. **News → Summaries** controls previews and reviewed updates in the briefing list. The Gulf briefing prioritizes significant developments in the last 36 hours. The change log starts with 24 hours and counts from the latest review after you mark it reviewed. Risk notes show the original snapshot date, automated status and sources. The TV wire follows the selected topic and does not track broadcast content.

The wire focuses on geopolitical developments and material changes to trade, energy, capital flows and economic statecraft. Watch opens on Priority, which favors stronger sourcing and a mix of theatres, and keeps at least one slot each for conflict, diplomacy, energy and chokepoints, markets and humanitarian stories when they qualify. Stories naming a Gulf state rank slightly higher in both the collector and Priority. It shows jurisdiction mentions, source context where available, and links to primary records. Latest remains chronological. Routine financial supervision and compliance coverage is excluded, while sanctions, export controls and consequential market-access changes are retained. Event coverage supports copying a dated evidence note, and Situation links published scenario indicators to explicitly related corridors.

**News → Compare headlines** links differently worded accounts of the same incident. Strong matches can share one map marker. Possible matches remain separate, with reasons and an AI label when the comparison uses existing embeddings. [How the comparisons work](docs/NEWS-DESK.md#comparing-different-headlines-about-one-incident).

**News → Coverage & languages → Languages** shows original Arabic, Persian, French and Turkish headlines from the last 24 hours. Open the publisher or search the English wire by place. These searches may return other events. The originals stay out of English story counts, map markers, alerts and AI briefings. **Feed health** shows [which backups ran](docs/NEWS-DESK.md#when-a-publisher-fails), how many reports reached the wire and how many arrived in this check. Search by the affected publisher to see its outage and the additional feeds together.

The wire and research feed publish English headlines. Direct analysis feeds include ECFR, Stimson Center, World Politics Review, Geopolitical Monitor, Responsible Statecraft, War on the Rocks and The Diplomat. Analysis is identified separately from publisher reporting. The terminal uses English-language reporting for Situation and suppresses untranslated headlines in older snapshots.
The wire collects directly from The Africa Report and MEED’s Algeria and Morocco feeds, and from Sudan Tribune’s English RSS feed. The Sudan Tribune Google News query runs when the direct feed fails. General live-blog recap headings are omitted. Reports are grouped by the event described in their headlines, and publisher quotes are kept distinct from syndication credits.

Open a headline for the event briefing, linked evidence and the original publisher. Primary records appear first, and the reporting timeline identifies shared origins where available. **Quick read** in News opens the reader.


Full coverage opens with a return link to the workspace that led to it. Back navigation restores the reading position and keyboard focus. Charts opened from an event return to the briefing when dismissed. The wire can render while secondary research, analysis and TV snapshots load. Headline, Situation and commodity refresh jobs run in independent queues and retry competing snapshot pushes.

## Atom feed

`feed.xml` lists the material events (a Gulf material label, or severity 4 and up) and the latest daily brief, newest first. The headline workflow rebuilds it with [`scripts/build_atom.py`](scripts/build_atom.py) on every run, so any feed reader can follow the site without opening it.

## Following

Follow the Strait of Hormuz, the Red Sea and Suez, or Gulf sanctions from Today, a matching briefing, or **Watchlist**. Each topic shows its source coverage and the last seven days of developments. **Mark all reviewed** marks activity through the displayed source check. The next visit opens on **Since last review**, where new events and material changes to existing events appear. The **Latest** filter restores the seven-day list.

Use **Save briefing** on a Full coverage page to return to it under **Watchlist → Saved briefings**. Saved entries and topic review times stay in the current browser. Links follow the underlying event archive windows. The separate News bookmark filter remains available from Saved briefings.

## Full coverage and commodity prices

Open **Full coverage** from a News card or reader, or open a development from Watch, Situation or the map. The page puts primary records before the reporting timeline and distinguishes syndicated reporting from additional reporting origins. If a News report matches a Situation record, both links open the same evidence page. Situation briefings also show the current evidence-matched analysis, linked scenarios and relevant market context. A copyable evidence note includes the source URLs and reporting dates.

The scheduled collectors retain seven days of published wire metadata and 30 days of Situation events for shared links. These rolling archives honor the same source holds as the active feeds. A hold (`MENA_HELD_NEWS_URLS`) is also applied to what is already published: the desk sync, the AI insights, brief and event assessments, the automated level check, research rows and the situation shadow record drop or withdraw anything that cites a held URL. Existing Situation deep links redirect to the new briefing pages.

**Analysis** groups scenarios, regional risks and exposure under Outlook. Countries groups risk assessments and country data. Daily brief and Research hold the publications: Research lists our deep dives, the theatre guides and work from other publishers in separate groups. Country risk shows its scale above the scores, and **Chart** plots each country's overall score against its lowest and highest dimension. Country data compares growth, inflation, public debt and the current account from one IMF World Economic Outlook, with the year and vintage in each heading. "Not applicable" and "No IMF figure" replace blank cells. Scenario ranges are conditional estimates. Expand the indicators to check the evidence used at assessment time.

**How to read risk and scenarios.** A briefing event has a severity from 1 to 5. The theatre level assesses the wider conflict on its own five-point scale. Direction is separate: it is what the latest review found, so a level that rose yesterday can read "Unchanging" today. Country scores use weighted dimensions out of 10 and round to the nearest tenth, with ties rounded up. A one-decimal historical assessment cannot establish a small change on its own when the review confirms no inputs changed. “Where views differ” dates each theatre separately and names a scenario only when both the theatre and the case are explicitly mapped. Red Sea estimates carry their stated Iran assumption.

**Markets** opens on one sentence, then the prices that speak for the Gulf beside its stock markets. Each table shows the move since the war, one day, one week and one month side by side, so there is no period to choose. One line each says what Shipping, Fiscal and credit and Calendar hold. Every section's title is its answer, written by rule from the published data (`page-answers.js`). **Commodities** lists every price by group and adds the year to date and one year; **Shipping** has one row a strait, with its status and its ships against a usual week. Select an equity, commodity or indicator to open its chart and customize the period, scale or display. CSV and PNG downloads use the selected observations. Older commodity and calendar links resolve within Markets.

An index daily return requires a dated preceding session. A gap in a sparse chart is never used to infer a one-day move. The collector applies local closing-time floors and known holidays, and shows the source for each verified observation. Dates without a supported comparison show a gap. Keep pre-war anchors separate from rolling history. [Verification notes](docs/market-verification.md) distinguish exchange publications from secondary data.

The Brent futures link opens the delayed contract quote. The separate EIA spot link opens dated history. Indicator charts preserve quoted estimates, lower bounds and ranges and disable calculated returns when those quotes are inexact. Month-only points retain their month in the table and CSV.

Each commodity row names the kind of price it holds. **Futures, delayed** can still change today. **Futures settlement** is the day's official close. **Spot** is the price for delivery now (EIA series via FRED). **Monthly average** comes from the [World Bank Pink Sheet](https://www.worldbank.org/en/research/commodity-markets) and lags the market. Quote times are in Dubai. Daily pre-war returns use the last observed value by 27 February 2026 within a 14-day lookback. Monthly returns use January 2026, the last full pre-war month. Each row displays its observation dates. Missing baselines are shown as gaps. Japan LNG measures landed imports, including estimates for the latest two months.

In **Markets → Fiscal & credit**, the breakevens come from Table 6 of the IMF Regional Economic Outlook and display their projection year and publication vintage. One table sets each against the same dated Brent price as the rest of the site, and says whether the country's oil has a way round Hormuz, because a price above the breakeven only helps a country that can ship. Replace `data/fiscal-breakevens.json` when a newer comparable source can be verified. Keep the fiscal and external breakeven tables distinct when updating the file.

## Key capabilities

- **Command centre**: Market tape with interactive chart cards (rebase, CSV/PNG export), interactive MENA risk map, live alert rules (with local rules + browser notifications), 7-day risk calendar (`.ics` export), chokepoint status ladder, and 60-second BLUF morning read.
- **20-country risk scorecards & deep links**: All 20 MENA economies scored across 6 weighted dimensions (political, security, macro, FX, energy, credit) with bar profiles, country comparisons, PDF one-pagers, and shareable `#country/<ISO2>` URLs.
- **11-theatre context**: Actors, redlines, leverage, dated differences between published views, and desk views across Hormuz, Iran, the Red Sea, Israel and Gaza, the Gulf states with oil and markets, Iraq, Lebanon and Syria, Sudan, Turkey, Libya and the Maghreb, and Egypt with the Nile and the Horn. Retired theatre ids are mapped to the theatre that now covers them in `data/taxonomy.json` (`merged`).
- **Live TV wall**: official YouTube embeds (youtube-nocookie, muted by default) with funding labels, scope-aware channel choice, and opt-in direct streams for three channels.

## Files

- `index.html` — the page and much of its code; feature scripts and styles sit beside it, with no build step
- `data/country-indicators.json` — IMF growth, inflation, debt and current account projections, refreshed by `scripts/refresh_country_indicators.py`
- `data/feed.json` — automated headlines (rolling 72-hour window)
- `data/desk.json` — structured desk assessment, scorecards, scenarios, theatre contexts, profiles, and markets
- `data/tv.json` — YouTube live IDs, embeddability, funding labels and opt-in direct streams (written by `scripts/refresh_tv.py`)
- `mena-geo.json` — map geometry
- `map.js`, `map-data.js`, `map.css` — the live map and its curated reference layers
- `data/layers/cables.geojson` — undersea cables clipped to the region
- `data/layers/gps.json` — rolling six-hour GPS interference estimate (`scripts/gps_scan.py`)
- `scripts/fetch_feeds.py` — RSS headline collector; `scripts/refresh_tv.py` is the TV channel refresher (Python standard library only)
- `scripts/safe_http.py` is the one HTTP path for the collectors: public http(s) hosts only (private, loopback, link-local and multicast addresses are refused, checked when the connection opens and again on every redirect), no proxies, and response sizes capped before and after decompression
- `scripts/sync_desk.py` — timestamp- and coverage-preserving `desk.json` synchroniser

## Standards & disclaimer

Analysis draws exclusively on cited public sources and uses ICD 203 words of estimative probability and Admiralty-style grades. Each grade is set per publisher: it describes the source, and the credibility of each separate report is not assessed. Automated feeds aggregated via Google News are capped at `C3` unless from a recognised wire. Nothing in this terminal constitutes credit ratings or investment advice.

## Licence

Copyright (C) 2026 HarveyUAE. The code is under [AGPL-3.0-only](LICENSE), with no later version. If you run a changed version for others to use, you must offer them its source. Bundled parts keep their own licences: World Monitor and sax ([notice](third_party/worldmonitor/README.md)), MapLibre GL and axe-core (`vendor/`), and the fonts (`fonts/`).

**The licence does not cover the content.** Headlines, summaries, market prices, shipping figures and research in `data/`, `feed.xml` and the site belong to their publishers and providers, and their terms apply to any reuse. Some do not allow commercial use, for example the ship matches from OpenSanctions (CC BY-NC 4.0).

## Automated theatre levels (shadow)

`python scripts/theatre_levels.py` asks the model for a level per theatre, then code applies the published rules: the evidence and breadth rules, the chokepoint floor and the 5-day hold. The result is compared with the published level under **Methodology → Theatre levels**. It does not change any published level. Use `--dry-run` to print without writing and `--force` to ignore the 17-hour interval. The **Shadow theatre levels** workflow runs it with the keys under [AI drafts](#ai-drafts). Published level moves are logged in `data/level-history.json` and listed on the Theatres view.

## Situation monitor pilot

Open **Situation** to follow Hormuz, Red Sea and Suez, and Gulf sanctions. The development list and map share a coverage filter. Each event has a permanent link within the retained window, an evidence drawer, a reporting timeline, and separate publication and assessment times. The source coverage panel distinguishes an empty, successful check from an unavailable source.

The pilot collects direct UKMTO and OFAC records alongside selected English and Arabic feeds. Data is kept by source and URL. Identified syndicated copies are grouped without overwriting the publication time or losing the source links. The existing MENA wire continues to run alongside it.

- `python scripts/event_monitor.py` updates the Pages backup and seven-day comparison in `data/situation.json`, every 15 minutes, in the same run and commit as the headlines.
- `python scripts/situation_service.py` runs the independent collector every five minutes. It serves `/situation.json` and `/health`. Set `MENA_SITUATION_STATE` to persistent storage and `PORT` to the listening port. The Dockerfile bundles the initial fallback and drops privileges before it starts listening.
- The terminal can read the independent service through its `situation-endpoint` meta tag, with the repository snapshot available as a fallback. The scope counts describe the check behind the displayed snapshot.
- AI-assisted assessments in `data/situation-assessments.json` are shown only while their evidence version and citations still match. New or changed records use an attributed source brief until a matching assessment is published.
- The comparison records exact primary-record overlap with the broad wire. Publication dates and notice creation times are retained at their original precision. Use the [pilot measurement guide](scripts/SITUATION_PILOT_MEASUREMENT.md) to measure publisher-availability lag and review duplicate slots separately.

## Live map

Open **Live map** (`#map`, or press **M**). Open it for a full interactive map of the region: dark basemap, layer panel, presets (Developments, Country risk, Conflict, Shipping, Energy, Military, All, Minimal), a 1h–7d time window, and a live event list that flies the map to each story. Press **Ctrl+K** (or **/**) for map commands: presets, layers, time windows, fly to any of about 120 places, or find a live aircraft. The map state is kept in the URL, so a view can be shared: `#map/<window>/<preset or layers>/<lat>,<lon>,<zoom>`.

| Layer | Source | Refresh |
|---|---|---|
| Country risk score | Desk scorecards, weighted 0–10 | With the desk data |
| Maritime incidents | Situation timeline (UKMTO notices and reports) | With the situation snapshot |
| Live wire by tag (Conflict, Shipping, Energy, Sanctions, Diplomacy, Markets) | The MENA wire, located by place names in each headline; theatre-only stories are placed approximately | Every 5 minutes while open |
| Military aircraft | adsb.lol ADS-B (through the Cloudflare Worker, since adsb.lol sends no CORS headers); many military aircraft do not broadcast | Every 5 minutes while open |
| Emergency squawks (7500 hijack, 7600 radio failure, 7700 emergency) | adsb.lol | Every 5 minutes while open |
| GPS interference | `scripts/gps_scan.py` samples adsb.lol in 13 circles across the region and flags 1° squares where at least 5 aircraft were seen and over 2% (yellow) or 10% (red) reported degraded accuracy (NIC below 7 or lost GPS), over a rolling 6 hours. Hidden when older than 12 hours | With the situation refresh |
| Earthquakes M4.5+ | USGS | Live |
| Fires, storms and dust | NASA EONET | Live |
| Chokepoints, energy terminals, pipelines, military bases, nuclear sites | Curated public locations in `map-data.js` (approximate; pipeline routes simplified) | Static |
| Undersea cables | TeleGeography Submarine Cable Map (CC BY-NC-SA 3.0), clipped by `scripts/build_layers.py` | Rebuild occasionally |

Developments maps grouped stories selected from the published wire, alongside maritime notices. Blue outlines and the list flag jurisdictions mentioned in material developments in the last six hours. Country risk uses the dated desk assessment. Country and News filters share the same boundary-aware mention matching. The map can show a static overview with source links if the interactive view is unavailable.

The map uses [MapLibre GL](https://maplibre.org/) and CARTO basemaps (© OpenStreetMap contributors, © CARTO), loaded only when the map is opened.

## Edge worker (optional)

[`worker/`](worker/) is a free Cloudflare Worker that dispatches News and Situation every 15 minutes and dispatches Open sources and PortWatch at 45 minutes past each hour and schedules research, calendar and commodities on their respective cadences alongside the GitHub schedules, answers **Ask AI** on the public site with OpenAI (Gemini as backup), serves flight data without the public relay, and adds two map layers: NASA FIRMS satellite fire detections and Cloudflare Radar internet outages. Keys stay in the Worker's secrets. Set the Worker's address in the `mena-worker` meta tag in `index.html`; until then the site works as before. Setup steps are in [`worker/README.md`](worker/README.md).

### What counts as theatre news

`THEATRES` in `scripts/fetch_feeds.py` files each story by its headline. When two theatres are named equally often, the place where the event happened wins over the capital that commented on it. When an office changes hands, add the new name to `STATE_ANCHOR`, `THEATRES` and `scripts/gazetteer.json`; tests fail if a name that admits a story does not file it, or if `worker/src/index.js` carries different rules.

`off_theatre()` marks stories that say nothing about risk in a theatre: accidents, culture, sport, awards, another country's immigration cases, and stories that name nowhere in the region. A headline in `SECURITY` (an armed event, a commander, a military aircraft) is never marked. Marked stories stay on the wire but are not listed under a theatre and are not evidence for a level. The rule reads headlines only and misses about two in three off-topic stories, so the model that writes a story's note also answers `bearing`, and its answer replaces the rule unless the event is severity 3 or higher.

Each level is read from up to 24 reports: the 16 gravest, at most three a day so that the week is covered, then the newest. `tests/fixtures/story-theatre.json` holds labelled examples and runs against both the collector and the Worker.

## News evidence and theatre guides

Signal shows short attributed updates when a direct feed supplies usable evidence. Everything is the timestamped wire. Excerpts appear only when their source and evidence versions match the wire snapshot. The same approved excerpts supply the event page, Quick read, Today, the market panel, the wire brief and its Atom entry. “Headline only” means the wire has a title but lacks an approved excerpt. The separate Situation and scenario assessments keep their existing evidence rules.

The collector hashes source text and event membership. A new source version supersedes an old excerpt at the same URL. The event's material reading cursor persists across rolling expiry and identical copies. Approved source references are stable IDs. The current snapshot contains the event's evidence manifest and published claims together. A degraded collector keeps the latest safe wire available. Use the published clocks to tell a failed collection from a quiet reporting window.

Guide data lives under `data/guides/`. Keep the index small and in sync with the chapter IDs. The browser fetches each dossier only when opened. Each dated chapter and milestone references a source ID defined in that dossier. A withdrawal in the headline refresh withholds the affected paragraphs and milestones. The authored timeline remains independent of the rolling wire, the AI job and `sync_desk.py`.

To review an updated chapter, check each linked document directly, including period, attribution and legal stage. Record a dated correction when a material assertion changes, and keep the stable guide and chapter IDs. Live update windows attach the linked approved feed evidence and do not rewrite the guide text. Historical chapter review dates are separate from the live wire check.

`python scripts/wire_coverage.py data/feed.json` measures how many ranked events have eligible additive excerpts. Reason counts describe omissions. They do not measure factual accuracy. Run the Python, Node and browser suites before release, then check the next published refresh and open an old event bookmark and a direct guide chapter. To roll back guide rendering, revert the interface commit while retaining the reviewed dossier data and previous URLs. To roll back the claim schema, leave the reader on the headline fallback until the corresponding publisher is restored.

## AI drafts

The site uses as little AI as it can. Code collects, sorts and ranks the news, two AI readers settle the matches, severities and source labels its rules leave in doubt ([how](docs/SETTLING.md)), publishers' own words say what happened, and code checks every AI text before it is shown. Two tiers of model do the rest:

| Tier | Work | Order tried |
|---|---|---|
| Routine: small, frequent jobs | One line on why each of the 12 leading stories matters; the insight cards; event assessments; comparing published texts with the fact list; second readings, which go to another company than the writer when one answers | OpenAI: `gpt-6-luna`; then OpenRouter: `openai/gpt-6-luna`, `anthropic/claude-haiku-5.5`; then Gemini: `gemini-3.5-flash-lite`, `gemini-flash-latest` |
| Strong: a few long judgments | The daily brief, theatre levels, country scores and profiles, chokepoints, scenario odds, the list of facts | OpenAI: `gpt-6.1-terra`, and `gpt-6.2-sol` for scenario odds, the brief's overview and the second reading of a level about to rise; then Gemini: `gemini-helium`, `gemini-flash-latest`; then OpenRouter: `anthropic/claude-sonnet-5.6`, `openai/gpt-6.1-sol` |

Any one key is enough, and a provider without a key is skipped. A finding that a published text is wrong is confirmed by another company's model when both are available. A story's line is written again when its lead, summary, severity, a correction or an official report changes, or after six hours, and comes down after nine. The design follows World Monitor's: rules first, a cheap model for bounded jobs, one shared text for all readers.

**Daily limit.** When the day's estimated spending on all accounts reaches `AI_DAILY_USD` (UTC day), new AI work waits until midnight UTC. The small jobs may use three quarters of it. The news, its order and the publishers' summaries do not depend on AI and go on.

[`scripts/deep_brief.py`](scripts/deep_brief.py) writes the **deep daily brief** (`daily-brief.yml`). It drafts one section per call from that region's reports and their text, returns a line that fails a check to the model once, then makes one call for the bottom line, judgments and implications. Reported fact and analysis stay in separate fields, and key numbers come from the desk's market and shipping data. Set `DEEP_GEMINI_MODELS` to change the order of the Gemini backup. If there is none by about 08:00 Dubai, the short brief below replaces it.

[`scripts/ai_drafts.py`](scripts/ai_drafts.py) drafts the **daily brief** and the Situation assessments ("What changed / Why it matters / What to watch"). The old headline-only workflow remains available during transition for independent Situation assessments and older snapshots. On evidence-versioned snapshots, the public wire brief and market updates consume only approved source excerpts. Earlier briefs stay in the archive. The workflow [`ai-drafts.yml`](.github/workflows/ai-drafts.yml) runs hourly, and writes a new brief every 6 hours. Only public headlines and notices are sent to the model. API keys stay in repository secrets and never reach the browser.

**Cost.** GPT-6.1 Terra is asked for on OpenAI's Flex tier first, at half price, then at the standard rate. Every Gemini call asks first for the [Flex tier](https://ai.google.dev/gemini-api/docs/flex-inference): the same model and reasoning effort at half the price. If that is busy after three tries, or slow, the same model is asked at the standard rate. Each call logs its tier and tokens. Set `AI_FLEX=off` to turn Flex off. Dashboard insights run every two hours, the fact list every two to four hours depending on the news, the scenario odds and level check once a day.

| Setting | Where | Default |
|---|---|---|
| `GEMINI_API_KEY` | Repository secret | Google AI Studio key: the backup for all work |
| `GEMINI_MODELS` | Repository variable, optional | `gemini-helium,gemini-flash-latest,gemini-3.5-flash-lite`, tried in order for strong work (the last only when no other provider's key is set, or none of them answers) |
| `GEMINI_ROUTINE_MODELS` | Repository variable, optional | `gemini-3.5-flash-lite,gemini-flash-latest` |
| `OPENAI_API_KEY` | Repository secret, optional | All work first |
| `OPENAI_ROUTINE_MODELS`, `OPENAI_ANALYSIS_MODELS`, `OPENAI_JUDGMENT_MODELS` | Repository variables, optional | `gpt-6-luna`; `gpt-6.1-terra`; `gpt-6.2-sol,gpt-6.1-terra` |
| `OPENROUTER_API_KEY` | Repository secret, optional | Routine work, and the backup for strong work |
| `AI_ROUTINE_MODELS`, `AI_STRONG_MODELS` | Repository variables, optional | The OpenRouter models in the table above |
| `AI_PROVIDERS` | Repository variable, optional | Unset: each tier has its own order. `gemini,openrouter` would fix it for both (`openai` is the third name) |
| `AI_DAILY_USD` | Repository variable, optional | `3` in the workflows; `0` turns the limit off |
| `AI_MAX_EVENTS`, `AI_BRIEF_HOURS` | Environment | 8 events per run; a new brief every 6 hours |

The tier and how hard the model thinks depend on the work, set in one table, `TASKS` in `scripts/ai_drafts.py`:

| Kind of work | Reasoning effort |
|---|---|
| Story lines, Situation assessments | `low` |
| Insight cards, second readings, published texts against the fact list | `medium` |
| Brief sections, the fact list, theatre levels and their second reading, country scores and profiles, theatre context, chokepoints, scenario text | `high` |
| The brief's overview and judgments, scenario odds | `high` on OpenAI; `xhigh` on Gemini Helium |

Each job's log has one line per call with the model, effort, time and tokens.

**Token log.** `data/ai-usage/<script>.json` adds up calls and tokens by day, kind of work, model and tier for 35 days. `python scripts/ai_usage.py` prints the last week. Embedding calls, calls that got no reply, and jobs that fail before they publish are not in it.

### Theatre reviews by news, not by the clock (silent)

[`scripts/ai_modes.py`](scripts/ai_modes.py) works out, without a model, which theatres have new evidence, and logs to `data/ai-modes.json` the reviews that rule would have run: five slots a day with a night gap, only the theatres with news, and an urgent review for a reversal or a burst of grave events. It steers nothing. `python scripts/ai_modes.py report` compares it with the reviews that ran. Over 18 to 24 December, a war week, it would have made 38 calls in place of 46 and missed one level move, so it is not worth switching to on that evidence alone.

### What changed around Hormuz (shadow)

[`scripts/hormuz_memory.py`](scripts/hormuz_memory.py) keeps `data/hormuz-memory.json`, a sourced history of real changes, without a model. It runs with the headlines. Repeats and rewordings are counted and not listed, a correction keeps what was said before, and opposite reports on the same exports point at each other. **Nothing on the site and no prompt reads it yet.** Holds withdraw entries that cite the held report.

`python scripts/hormuz_replay.py --since ... --until ...` runs it over past snapshots and scores it against [`hormuz_labels.json`](scripts/fixtures/hormuz_labels.json). To go live it should run for two weeks with no missed material development. Then a trial can use it to decide which reviews need to run again, measured against the token log.

`data/hormuz-exposure.json` holds what each Gulf exporter sends through the strait and its bypass, from the IEA. It is edited by hand and must not follow the news. Ask the Desk reads it and the list of facts when a question is asked.

### One list of facts for every text

Each text on the site is written on its own, from its own reports and at its own time, so two of them can disagree about the same event. [`scripts/facts.py`](scripts/facts.py) keeps them in step. Every hour, before the other drafts, it writes `data/facts.json`:

- **facts**: up to 24 things that ended, were reversed, corrected or are disputed. Each cites its reports, and a fact with a number or name its reports lack is refused. One weak source can only make a claim, never a confirmed fact.
- **conflicts**: statements in the latest brief, the theatre lines, the scenario summaries and the lead stories' notes that no longer fit, with the exact words quoted.

What happens with them:

| Where | What |
|---|---|
| Every writer | Is given the list, and told not to contradict it |
| New theatre lines and brief points | Are read a second time against their reports and the list before they go up |
| "Why it matters" lines on stories | Within 15 minutes the line comes down; the publisher's summary stays |
| Theatre lines, scenario summaries | Within 15 minutes show "Updated" or "Correction" with the current fact first, in place of the overtaken sentence, or "Sources differ" when the point is not settled. The original is kept in `asWritten` and comes back if the finding is withdrawn |
| The daily brief | Keeps its words. A box lists what changed since it was written, and the statement itself is marked. Exports carry the same list |
| A reversed lead, judgment or theatre line | Is also written again on the next run, up to three times a day for the brief, until 23:00 Dubai |

A list older than five hours is not given to the writers, and one older than twelve hours labels nothing. The list is only as good as the reports collected: a change no source on the wire has reported is not found.

Every draft is checked before it is written. Each brief point and the "what" line of an assessment must cite a real source, or it is dropped; its "why" and "watch" lines may stand without one. A percentage is allowed only if it matches a desk scenario probability or appears in a cited report. A line that gives a mine as the cause of a ship attack must name who says so, because that cause is disputed. Text length is capped. The page re-checks each assessment's evidence version, and ignores AI briefs older than 48 hours.


### Editorial evidence review

The scheduled headlines refresh accepts explicit desk records in `data/evidence-reviews.json`. Each record binds to the exact article content and publication day, and an explicitly reviewed lead headline, has a bounded live review window, and has separately identified citations. A group key change may follow the same lead and source. A new lead about a different development needs its own review. A same-day feed timestamp refresh can retain the approved wording. Changes to article content, attribution, stage or publication date require rechecking. A reviewed claim can describe a reported allegation or disputed scope without upgrading it to an established fact. Use distinct sources for the observations being compared. A source hold withholds the derived claim from the current wire and refreshed archives. The event page and brief link to the supporting sources directly.

Use `python scripts/claim_review_packet.py data/feed.json --retrieve` to prepare work for the highest-ranked missing stories and pull registered structured evidence. The registered U.S. House roll-call adapter records the chamber vote, time, totals and content hash. It does not infer enactment or implementation. Other publisher pages remain link-only unless the available source and reuse permissions support more. The feed collects no full articles. With a configured provider, `--model-review` runs up to five proposals through separately prompted source checks and leaves every result awaiting a desk decision. Its output is for editorial work outside the public data directory.

### Alerts by email for the owner

The alert rules on the site run only in an open page. After each headlines run, `scripts/owner_alerts.py` compares the published data with the last run and adds a comment to the issue "MENA Monitor alerts", which is assigned to the repository's owner, so GitHub emails it. It reports a theatre or country level that rises to 4 or 5, a strait whose status changes and a shared alert rule that is crossed. Close the issue to stop the emails and reopen it to start them again; renaming or deleting it starts a new one. Readers' addresses are neither asked for nor stored.

### Weekly accuracy check

Nobody reviews the stories before or after they are published. Each week `scripts/self_check.py` has an AI model that settles nothing on the site mark the 50 leading stories: is the severity right, does the source label fit, and are the reports about one event? Cases with a known answer are mixed in, and when the model misses too many of them the check doesn't count. The result goes to `data/accuracy.json` and the method page. A poor one raises the owner's alert, and when the two AI readers that settle doubtful stories do worse than the rules, the rules decide alone again. It costs about 15 cents a check. To stop it, set the repository variable `SELF_CHECK_DISABLED` to `true` and delete `data/accuracy.json`. [The weekly accuracy check](docs/ACCURACY-CHECK.md) has the questions, the results so far and the limits.

## Calling ChatGPT or Claude from GitHub

[`ai-handoff.yml`](.github/workflows/ai-handoff.yml) lets ChatGPT and Claude work together on issues and pull requests here. The rules are in [`scripts/ai_handoff.mjs`](scripts/ai_handoff.mjs).

| What happens | Who answers |
|---|---|
| A comment has a line starting `/chatgpt` or `/claude`, then a question | That AI |
| A comment has a line starting `/both` | ChatGPT, then Claude, who reads ChatGPT's answer first |

Nothing else starts an answer: not a new pull request, and not a new commit. Each answer is paid for and is not part of `AI_DAILY_USD`, so at most ten are given in a day.

Only the repository owner's comments count, and only branches in this repository. Comments by anyone else are never shown to the models. Both AIs can only read files: they cannot run code, push, merge or approve. An automatic reply cannot call the next AI, so there is no loop.

| Secret | For |
|---|---|
| `OPENAI_API_KEY` | ChatGPT. Billed by OpenAI per use, apart from a ChatGPT subscription |
| `CLAUDE_CODE_OAUTH_TOKEN` | Claude, on a Claude subscription. Made with `claude setup-token` |
| `ANTHROPIC_API_KEY` | Claude, billed per use. Used only without the token above |

An AI with no secret is skipped, and a comment that calls it gets a reply saying so. The repository variable `HANDOFF_CHATGPT_MODEL` sets ChatGPT's model (`gpt-6.1-terra` by default).

### Checking news coverage

The [News comparison workflow](.github/workflows/news-comparison.yml) audits the wire every six hours. The **Development coverage** job summary contains the review queue. It never changes the ranker or publishes a reference as evidence.

Run `python scripts/development_coverage.py --local` from a recent checkout with at least 37 hours of feed history to see candidate titles and publisher URLs. CI omits those fields. Match a reference by publisher, publication time and the first 16 hexadecimal characters of SHA-256 of its canonical URL. Publisher feeds rotate, so later captures may differ. Moderation holds suspend this audit.

- **Publisher dependence** measures the latest fresh edition once. Remove each publisher from the eligible coverage of a ranked claim, then recompute independent families with all retained substitutes. Repeat separately by reporting origin. [How to read the source audit](docs/NEWS-DESK.md#measuring-source-dependence-and-delivery).
- **Delivery** compares the publication clock with first observation of an exact article version. Priority timings refer to current supporting reports only. Feed outages, missing history, import backlogs and retitles require separate investigation.
- **Outside sample** uses seven English feeds outside the scheduled collector. Look for regional security, civilian, transport, economic and political terms in the last 18 hours. Several publishers can cover one event. A headline can also reach the wire indirectly. Counts describe the sampled headlines and cannot establish regional recall.
- **Direct controls** check selected production feeds for the same article URL. A changed headline, a feed outage, a known format exclusion and a period before monitoring began have separate labels. If the source was available, inspect the article against collection filters, publisher limits and the overall wire cap.
- **Review** starts with no-match and review-candidate rows. Check the underlying sources for the same action, actors, time and location. Distinguish a later correction or a change in geographic scope. Search up to 18 hours before the reference for earlier reporting in the available editions. A similar headline gets no timing credit. Check the archived editions before calling a story missed. For wire-only reports check whether another headline led the same event.
- **Timing** uses the first fresh edition with identical wording, recorded at collection time. Negative minutes mean matching wording appeared earlier. This does not measure the time of the incident, availability on a publisher feed or browser delivery. Allow 45 minutes and two fresh checks. Gaps longer than 45 minutes, missing history and stale editions limit conclusions. The highest observed stage tracks the exact headline from wire to ranked lead to the matching Top Developments snapshot. Severity and relevance still determine placement.
- **Official records** compare the latest seven days of numbered UKMTO notices across two collection paths. Reissues replace earlier versions. A missing latest record after 45 minutes raises a workflow warning. The separate NGA check searches current wire text for vessel names in recent threat warnings. Investigate unmatched names manually, as UKMTO can describe a ship without naming it.
