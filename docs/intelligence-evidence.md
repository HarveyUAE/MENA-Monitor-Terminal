# Intelligence evidence and rollout

## What changes on deployment

- Earlier briefs keep their source lists. The reader labels these as related reporting, removes stray point annotations and qualifies recognizable Red Sea odds with the published Iran assumption. A label cannot establish that an earlier model used that assumption. Treat legacy estimates as historical until the next bound review.
- A dated scenario update must match the published resolution rules, parent criteria, precedence and prior probabilities. Regenerate any pending review created with an older schema. Never bypass the check to publish an old proposal. New reviews feed case-specific source lists and direction labels. Observed alone means that the direction is unknown.
- Check both the Daily brief and Today after the next brief run. Inspect the grouped points and citations behind each judgment, source buttons on watch items and questions, and both automated checks. A pass means the verifier explicitly found no faults. It cannot guarantee accuracy. A flagged item can have been corrected or dropped.
- Country reviews carry forward the last known source separately from any uncited hold. A source link measures coverage. It does not guarantee that all clauses are supported. A fresh review of the same evidence does not move its publication date.
- Existing scenario and country rules pause for missing or outdated assessments using the shared freshness thresholds. The separate six-hour queue shows up to three eligible serious claims in feed order. It excludes official, partisan-only and corroborated items. It does not send notifications. Review the original reports before taking action.

## Forecast evaluation

For Iran and Red Sea escalation outcomes, record the first UTC day the cited evidence established the threshold in resolution.knownOn. Scoring excludes that day and all later entries, even when they precede the deadline. Only score after the resolution date and a sourced adjudication. A dependent question also requires the specified parent outcome at the same deadline. If that outcome fails, exclude the question from scoring. Compare the first retained estimate with the last estimates available as of 30 and seven days before resolution. An absent checkpoint means no estimate was available by that date. Do not combine revisions of one question as independent outcomes.

Do not rewrite the running questions. Before opening another cycle define measurable damage thresholds, make cases exhaustive or allocate explicit probability to Other, and decide whether to publish an unconditional forecast alongside conditional stress tests. The current Other rule retains zero implied prior mass. Evaluate calibration only after collecting distinct resolved questions.

## Regression checks

Run the Python tests from the repository root with pytest, then the Node tests with node --test tests/*.test.mjs. Serve the root on localhost and run tests/intelligence_outcomes_smoke.mjs with the server URL. The browser test replaces desk data in memory and uses mock notifications. It needs Playwright and Chromium. No external AI request is needed.
