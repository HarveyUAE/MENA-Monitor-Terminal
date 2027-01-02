# Early warning review · 2 January 2027

**Decision — do not merge or deploy.** The candidate is an experiment. No new notifications, external model calls, scenario odds or theatre-level changes. The existing campaign detector remains separate. The branch contains a proposed headline-workflow edit. It has not run in production. Do not dispatch the publication workflow on a branch. It checks out and writes main.

## What the experiment tests

The question is whether incoming headlines justify urgent review of further escalation in a theatre. The output is ordinal. It does not identify a specific actor, target, direction or time of attack. A high score is a call to review the underlying evidence. A watch is a weaker signal. Missing evidence remains insufficient. Do not interpret it as safety.

The 11 keys follow the existing broad theatre scopes. The language patterns are limited. English dominates. Other scripts have partial cues only. Geography uses explicit names and then the assigned tag as fallback. A mention can mean origin, exposure or target. References can cross theatres. Each headline can supply readiness, diplomacy, aviation, maritime, decision or deliberation, civil protection, market or local reporting cues. This consumes existing headlines. It adds no direct aviation, satellite or market collectors.

| Horizon | Maximum lookback | Additional condition to reach High |
|---|---:|---|
| 6 hours | 6 h | Recent movement and intent, or the urgent review exception |
| 24 hours | 24 h | Basic preparations rule or the urgent review exception |
| 72 hours | 48 h | Intent or at least three tangible categories |
| 7 days | 96 h | Evidence persists for at least 18 h across UTC days |
| 30–90 days | 168 h | Persistence, intent and two tangible categories |

The last column in the interface is a strategic pressure indicator. Long-horizon outcomes are unresolved. No fitted event probabilities or reliability claims follow from these lookbacks. A feed shorter than a lookback limits the result.

The basic rule requires different qualifying origins with different categories, at least one observable preparation and another preparation or intent. Qualifying reports have a traceable HTTPS URL, A/B and 1–3 grade and no excluded, secondary, shared, state, partisan or opinion status. Group overlap uses source, attribution, evidence family, URL and title. Duplication and agency laundering remain possible. Quoted intent is weaker than official authorization. The urgent review exception allows a fresh lower-quality decision report to trigger High when separate qualifying groups cover deliberation and protective action. This exception makes the January result fragile.

The competing readings are deterministic checks, not independent intelligence analysts. Each cycle exposes the escalation case, indicators of restraint, contradictions, a strict reading excluding weak evidence and a source-removal test. An active flag means related event coverage or a current campaign detector result. It cannot earn advance-warning credit. Different rules share inputs and can fail together.

## Reproduce offline

From the repository root, with Python 3.11 or newer, run the following.

```sh
python -m unittest discover -s tests -p 'test_warning*.py'
python scripts/replay_warnings.py --json
python scripts/replay_cross_theatre.py
python tests/test_warning_history.py
python tests/test_warning_holdout.py
```

The archive is a compressed, field-reduced projection of ten feed snapshots. Each includes a commit and original blob identifier. The digest checks the joined decompressed projections. Public source links and timing assumptions are in the replay scripts and history tests. Replaying the archive calls the scorer directly. It does not emulate page caches, workflow delays, holds applied after the cutoff, notification delivery or every production moderation step. Older snapshots lack some attribution fields. All snapshots had partial coverage.

For local review only, run the following in an isolated checkout to make an experimental snapshot from current approved feed data. It writes a local file under data. The standalone review page reads that file and refreshes every minute. Use a local static server at the repo root and open /warning-review.html. Stale, missing or degraded data should display as unavailable.

```sh
python scripts/early_warning.py
python -m http.server --bind 127.0.0.1 8080
```

The proposed workflow re-evaluates on each headline run. The history retains up to 960 samples, ordered by theatre and window as declared in the snapshot. Digits 0–3 encode insufficient, watch, high and critical. Review the corresponding Git revision to recover the evidence and coverage for a historical point. A feed older than one hour cannot support current readings.

## Independent challenge and results

Frozen scorer SHA-256 `6f3dc417bb465a320469b99c4b40e5e76378b63d806b9cef0c793032c715093e`. Three independent reviewers tested methodology, archival replay and reconstructed cases. They advised against operational use. Thirty-three focused checks passed. These test code behaviour and fixture integrity. They are not 33 successful predictions.

| Test | Observed 24-hour result |
|---|---|
| Primary archive | High in one of three positive episodes. Riyadh and Jazan missed. Neither of two Iran controls reached High. Always warning would miss zero and false-alarm twice. Never warning would miss three and false-alarm zero. |
| Additional archive probes | None of five selected events reached High. Hormuz and Levant were Watch. Red Sea, Lebanon and Iraq were insufficient. These include ongoing hostilities, a toll and report times. |
| First reconstructions | April 2024 and June 2025 Iran cases reached High. January 2024 Yemen missed. August control Watch and October abstention. These informed changes. |
| Four additional reconstructions after freezing | Turkey reached High. Libya, Ethiopia and Sudan missed. Sparse paraphrased inputs with assigned dates and grades. No negative windows in this group. |

The ten partial snapshots supply 5,800 item observations, including repetitions. One future observation was excluded. The 21:48:28 UTC commit on 1 January reached High for 6h and 24h, about 11m32s before a 22:00 UTC proxy. The 18:46 UTC reading was Watch after correcting a denial previously interpreted as intent. Removing Ynetnews reduced High to Watch. The 23:51 UTC snapshot recognised related event reports. Do not claim advance notice reached a user. No pre-event High was seen for Iran at 72 hours or seven days. Exact trigger time is unknown.

Corrections cover drills, old or disputed claims, defensive statements, carrier names, exclusions, time zones, duplicated wires, Arabic negation and a launch already reported. The primary archive contains outcome proxies for two unique theatres, with five further theatres in the supplementary archive and the remaining four in reconstructed probes. Do not pool correlated samples or count absence of local reporting as a negative event.

## Before operational use

1. Register specific event families and windows per theatre, separating retaliation, spillover, new campaigns and escalation during continuing conflict. Preserve an immutable first observation for each revision.
2. Improve actor, location, statement scope and language attribution. Test with independent local-language review and additional verified non-headline inputs. Inspect every warning that collapses when a weak source is removed.
3. Accumulate unseen positive and comparable high-tension negative windows. Record observed publication, collection, review and delivery times. Compare with simple baselines and the existing terminal by horizon and theatre. Report missed events, abstentions, false alarms per unit time, and usable warning time. Score calibrated probabilities only after fitting and evaluating on separate periods with sufficient outcomes.
4. Retest against the full repository, publication workflow and a real browser. Verify stale and unavailable states, moderation, mobile views and delivery in isolation. Obtain a fresh independent readiness review before promotion.

## Follow-up after the shadow merge

PR #400 was authorised for shadow use only on 2 January. The original decision above remains the historical recommendation about operational use. This follow-up keeps the live alert rules separate. The original frozen checksum and results refer to the earlier scorer.

Run `python scripts/warning_benchmark.py --details` for a separate six-hour maritime sensitivity test. Fifty UKMTO attack observations are paired with 50 comparison windows from 99 archived feed commits. The 44 Hormuz and six Red Sea observations include overlapping windows. No matching archived notice is an inferred control, not evidence of calm. Six-hour readings ahead of attacks were 47 insufficient and three Watch. Controls were 49 insufficient and one Watch. Neither group reached High. Treat this as failure to discriminate, not successful alert suppression. Metadata indicated 67 partial snapshots, 30 unknown and two fresh. The 243-row cue projection matched all 198 six-hour readings against 12,315 recent rows at development time. Rehydrate if matching patterns expand.

The additional review uses previously collected US embassy security notices, observed travel level changes, UKMTO records and regional GPS coverage. Records are contextual only. No automatic vote, attribution or retrospective credit. Date-only notices have no intraday clock. The first government reading establishes a baseline. Maritime attack records cannot support the precaution hypothesis by themselves. An active moderation hold suppresses the supplement. The review page rejects context for another warning timestamp. The competing explanations are deterministic 24-hour tests across all eleven theatres. Their actor lists define questions for investigation. The historical benchmark scores only the headline engine.

The live snapshot revealed political opposition, historical decisions, alternative proposals and quoted reassurance being treated as fresh developments. The follow-up adds direction tests, explicitly runs the warning tests in CI and exercises the review screen in Chromium with synthetic current, mismatched, stale and hostile samples.

## Forward evidence check · 2 January 2027

Select any of the 55 cells in warning-review.html. The second reading screens out likely consequences, investigation orders and references to transit support. A change in naval assistance does not establish a route closure. The check retains explicit signals such as an independent pledge of retaliation where recognised. It uses English headline patterns and can miss genuine preparation or reverse the meaning of a complex clause. The remaining groups use the same attribution heuristics as the original. They are not a new corroborating source. Read the original reporting before interpreting a difference. The comparison neither changes the primary reading nor sends notifications. Older snapshots show the check as unavailable.

At revision 643ed3a9e811dff2f5b9c68e6642c8b70afac7cb, the 13:16:24 UTC feed was partially covered. Replaying its 580 headlines at the 13:17:10 UTC warning timestamp changed the Iran six-hour reading from Critical with eight qualifying groups to Watch with two in the secondary calculation. Flight cancellations following strikes and suspension of transit support contributed to the difference. This is a post-event sensitivity test. It provides no evidence of improved prediction. No credit is given for direct delivery to a reader or for unverified translated leads.

Run python scripts/maritime_baseline.py to reproduce the separate, offline recurrence comparator. Its windowAudit uses outcomes only after scoring. The minimum 16 seconds measures time from the frozen cutoff to the first recorded incident, irrespective of an alarm. Nine of 50 attack windows contained an earlier incident than the target. Fourteen overlapped at least one comparison window. Twelve had no recorded attack in the preceding 24 hours and the recurrence rule necessarily fired in none of them. The inconsistent clock for #228 is excluded from this timing audit. A lack of archived records cannot establish calm. The manifest checksum and identity checks protect the pinned replay against accidental changes. They do not authenticate reports or recover missing revisions.

Rollback can restore the previous reader and generator independently. The reader ignores extra fields and the newer reader tolerates an older payload. No history format or collector changed. Reverting the code does not recall copies of previously published snapshots.

## Preparations · 12-hour evidence screen

Open warning-review.html and select any horizon in a theatre row. Preparations describe the previous 12 hours in that theatre. The horizon buttons still show the original assessment. This screen does not vote in the forecast, trigger mail or change the campaign detector.

| Display | Interpretation |
|---|---|
| No match | Insufficient qualifying evidence. Coverage may be incomplete. |
| One action | At least one concrete preparation without a qualifying pair. |
| Action + discussion | A concrete preparation and separate reporting on strike deliberations. The latter does not confirm the former. |
| Distinct actions | Different categories of preparation in the same area from separate reporting groups. |
| Matched reports | A provisional same-action match with two explicit reporting origins, a named actor, matching place terms and matching deployment assets where applicable. Hidden common sourcing remains possible. |

Only eligible dated reports with first observation times and explicit place evidence enter the screen. It excludes corrections, ambiguous multi-area headlines and suspected reactions or non-military explanations. Overlapping sources, origin or family, wire aliases, publisher domains, normalized text and URLs connect reports transitively within the selected area. Google News redirects are not a common publisher. The strongest pair is shown with the effect of removing each displayed reporting group separately. Evidence timestamps reflect the latest available row clock, not the first instant the group could be verified. Missing source metadata and language coverage limit recall. Deterministic matching can miss synonyms and cannot establish independent eyewitnesses.

### Retrospective checks

Run python scripts/replay_preparations.py for 34 selected partial feed commits from 1 January. The compressed projection retains 107 distinct row versions, snapshot membership and original Git blob IDs. To recheck changed extraction logic, supply --feeds with original blobs named by full commit SHA. The first Action + discussion reading at 18:02 UTC depended on Haaretz. At 18:46:35 UTC the pair survived removing either displayed publisher separately. The initial six-hour High in this replay came at 21:16:33 UTC. The 22:00 UTC reference is approximate. This retrospective example informed development and is not a prediction or evidence of live delivery.

Independent reviewers tested the three archived crises, two Iran comparison windows, five other historical targets, seven positive and two negative reconstructions. Only the Iran escalation yielded a paired lead among these crises. Neither matched reports nor distinct actions occurred in this sample. With the original 99 maritime feeds rehydrated for a 12-hour lookback, all 50 attack windows and 50 inferred controls abstained for their target scopes. The outcome window remains six hours. Overlapping observations, inferred controls, few cases, partial coverage and the absence of positive same-action matches prevent a reliability estimate. Synthetic positives across all 11 theatres test behavior only.

Rollback may restore either reader or generator first. Older payloads show an unavailable preparation check. Existing history, release schedules and collectors are unchanged.
