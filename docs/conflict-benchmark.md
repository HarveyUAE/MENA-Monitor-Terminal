# Conflict dashboards · 28 December 2026

Compared with MENA Monitor at d4391e5. This is a product comparison using public pages. No external data or scores were imported.

| Reference | Existing capability | Change in this branch | Remaining gap |
| --- | --- | --- | --- |
| [ACLED Middle East](https://acleddata.com/monitor/middle-east-conflict-monitor) maps historical events back to January 2024. | Retained reports, story clustering and map replay. | Compare two adjacent six-hour periods by theatre and inspect linked stories in either period. | A durable, reviewed incident register with occurrence dates, actors, locations, precision and corrections. Publication time cannot substitute for occurrence time. |
| [ACLED Weekly Index](https://acleddata.com/platform/weekly-conflict-index) tracks multiple dimensions of violence. | Desk levels, change log and scenario forecasts. | Reporting counts remain separate from the desk assessment. | Validated incident measures and a historical baseline. Never derive fatalities or escalation from press volume. |
| [CFR tracker](https://www.cfr.org/global-conflict-tracker) filters by type, status and US impact. [Yemen](https://www.cfr.org/global-conflict-tracker/conflict/war-yemen) pairs context and developments. | Theatre profiles, guides, news timelines, risk direction and market channels. | Combine theatre type, direction and regional market channel with the watchlist or severity filters. | Channel membership describes potential exposure. Grading Gulf impact requires a separate documented rubric and review. |

## Reading the comparison

Open Analysis → Theatres → Compare conflict reporting. Each column counts unique story keys with a retained Conflict report published in that window. The collector uses the cluster's assigned origin, excludes off-theatre clusters and reports, and omits unassigned clusters. A story with updates in both periods appears in both. The link opens the whole story, including updates outside the selected period.

Windows end at the successful feed check in UTC, excluding the start and including the end. The comparison hides stale or restricted editions, including editions over an hour old at render time. Source outages, retention limits and reclustering can change the counts. No forecast, alert or risk level uses them.

Run from the repository root with `python scripts/test_conflict_windows.py` and `node scripts/test_conflict_ui.cjs`.
