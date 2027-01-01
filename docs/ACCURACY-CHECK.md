# Marking 50 stories

MENA Monitor groups news reports into stories by computer. Each story gets a severity from 1 to 5 and a label that says who reported it. Nobody checks these before they appear, so this check asks one careful reader to mark the 50 leading stories right or wrong. You need no knowledge of the site. Allow about two minutes a story.

Each row of the sheet is one story. Read its `title`, then every headline under `reports`, and open `link` if you need more. Type only yes or no in the three empty columns, in every row, and say why in `notes` whenever the answer is no.

## 1. `severity_right`: is the severity right?

Severity is how serious the event is for the region's security, politics and trade if the report is true. It is not about how sure you are that it happened.

| Severity | Word | What it covers |
|---|---|---|
| 1 | Routine | Everyday news with no effect on security, politics or trade |
| 2 | Notable | Words without action: statements, threats, fears, denials, visits and talks. Also business news, comment, and accidents such as a bus crash, however many die |
| 3 | Significant | Sanctions, bans, arrests, kidnappings, protests, votes, interest rate and credit rating decisions, a force majeure, and orders to leave or take shelter. Floods and earthquakes, however many die. Violence that kills fewer than ten |
| 4 | Serious | Violence that kills 10 to 49. An attack on a ship, on an energy site, port, airport, base, embassy or hospital, or on Saudi Arabia, the UAE, Qatar, Kuwait, Bahrain or Oman, even if it was intercepted. Sea mines, a seized ship, an execution, a blockade, a state of emergency, a closed port, airspace or border, a ceasefire violation or a currency devaluation |
| 5 | Critical | War declared, an invasion, a coup, a leader assassinated, the end of a ceasefire, Hormuz closed, or violence that kills 50 or more |

If the table names this kind of event, use that number, and answer no when the site shows another. If two rows fit, or none does, either number is right.

## 2. `label_right`: does the source label fit?

The label is in the `evidence` column. Judge it from `reports`, because `outlets` names 12 at most.

| Label | It should mean |
|---|---|
| Official record | The notice comes from the body responsible, such as the UK maritime office UKMTO or a ministry |
| Corroborated by 5 newsrooms | Five separate newsrooms reported the event, even if their death tolls differ |
| One eligible newsroom, or Single source | One newsroom has it so far |
| Reported by 2 newsrooms, unconfirmed | Two newsrooms carry it, but nobody has confirmed it |
| No independent reporting, or Reported, no independent confirmation | Only copies of one report, or outlets that don't count as independent |
| Attributed to someone, not independently confirmed | That person or body says so, and nobody else has confirmed it, even if many newsrooms quote it |
| Claim, not confirmed, or Unverified claim | It rests on one side's word, or only on state or partisan media |
| Figures not corroborated | The event is reported, but the numbers come from one place |
| Disputed, or Unresolved | Sources contradict each other |
| Corrected notice | The body that issued it has changed it |

The number can be lower than the outlets listed. It leaves out copies of one agency's text, reports that only react to the news, state media such as Anadolu, IRNA, Mehr News and Bahrain News Agency, and partisan media such as Iran International and Middle East Eye. Answer no only if the label claims more than the reports support, or is clearly too cautious.

## 3. `grouping_right`: are the reports about one event?

Answer yes if every report is about the same event. Updates, replies to it, its effect on markets and a rising death toll all belong to that event. Answer no if any report is about another attack, another place or another day, even on the same subject, and say in `notes` which one doesn't belong.

A story with one report is a yes, unless it repeats an earlier row. If one event appears in several rows, judge the first as usual, answer no in every later row and name the first in `notes`.

## The result

The check passes when all 50 stories are marked, at least 45 are right on all three questions, and no story shown at severity 5 has the wrong severity.

For whoever runs the check: [accuracy_check.py](../scripts/accuracy_check.py) makes a sheet and scores one. It reads CSV files, so save an Excel copy as CSV first.
