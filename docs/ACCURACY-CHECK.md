# Marking 50 stories

MENA Monitor groups news reports into stories by computer. Each story gets a severity from 1 to 5 and a label that says who reported it. Nobody checks these before they appear, so this check asks one careful reader to mark the 50 leading stories right or wrong. You need no knowledge of the site. Allow about two minutes a story.

Each row of the sheet is one story. Read its `title`, then the headlines under `reports`, and open `link` if you need more. Type only yes or no in the three columns below, in every row, and say why in `notes` whenever the answer is no.

## 1. `severity_right`: is the severity right?

Severity is about how serious the event is for the region's security, politics and trade if the report is true. It is not about how sure you are that it happened.

| Severity | Word | What it covers |
|---|---|---|
| 1 | Routine | Everyday news with no effect on security, politics or trade |
| 2 | Notable | Statements, threats, denials, visits and talks with no action yet, business news, comment, and accidents such as a bus crash, however many die |
| 3 | Significant | Sanctions, bans, arrests, protests, votes, interest rate and credit rating decisions, floods and earthquakes, and violence with few or no deaths |
| 4 | Serious | Violence that kills ten or more. An attack on a ship, on a Gulf state, or on an energy site, port, airport, base, embassy or hospital. Sea mines, a seized ship, an execution, a blockade, a state of emergency, a closed port, airspace or border, a broken ceasefire or a currency devaluation |
| 5 | Critical | War declared, an invasion, a coup, an assassination, a ceasefire that collapses, Hormuz closed, or violence that kills 50 or more |

Answer yes if you would give the same number, or if you hesitate between two numbers and the site shows one of them. Answer no if it should clearly be higher or lower. A claim by one side that names no casualties is often shown at 3, so count 3 as right there.

## 2. `label_right`: does the source label fit?

The label is in the `evidence` column and the outlets are in `outlets`.

| Label | It should mean |
|---|---|
| Official record | The notice comes from the body responsible, such as the UK maritime office UKMTO or a ministry |
| Corroborated by 5 newsrooms | Five separate newsrooms reported the headline itself |
| One eligible newsroom, Single source | One newsroom has it so far |
| Reported by 2 newsrooms, unconfirmed | Two newsrooms carry it, but nobody has confirmed it |
| No independent reporting | Only copies of one report, or outlets that don't count as independent |
| Attributed to someone, not independently confirmed | That person or body says so, and nobody else has confirmed it |
| Claim, not confirmed, or Unverified claim | It rests on one side's word, or on state or partisan media |
| Disputed, Unresolved | Sources contradict each other |
| Corrected notice | The body that issued it has changed it |

The number can be lower than the outlets listed. State and partisan media, copies of one agency's text, and reports that only react to the news are not counted. Answer no only if the label claims more than the reports support, or is clearly too cautious.

## 3. `grouping_right`: are the reports about one event?

Answer yes if every report describes the same event, including later updates to it. A story with one report is always a yes. Answer no if any report is about another attack, another place or another day, even on the same subject, and say in `notes` which one doesn't belong. If one event appears twice in the sheet as two stories, answer no in the second row and name the first.

## When you're done

Save the sheet and send it back. The check passes when all 50 stories are marked, at least 45 are right on all three questions, and no story shown at severity 5 has the wrong severity.

[The commands](../scripts/accuracy_check.py) that make a sheet and score one read CSV files, so save an Excel copy as CSV before you score it.
