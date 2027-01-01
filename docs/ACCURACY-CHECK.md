# Marking 50 stories

MENA Monitor groups news reports into stories by computer. Each story gets a severity from 1 to 5 and a label that says who reported it. Nobody checks these before they appear, so this check asks one careful reader to mark the 50 leading stories right or wrong. You need no knowledge of the site. Allow about two minutes a story.

For each story, read the headline, the reports grouped under it and, if you need more, one or two of the articles. Then answer yes or no to three questions. Answer all three, and add a few words in `notes` whenever the answer is no.

## 1. Is the severity right?

Severity is about how serious the event is if the report is true. It is not about how sure you are that it happened.

| Severity | Word | What it covers |
|---|---|---|
| 1 | Routine | Everyday news with no effect on security, politics or trade |
| 2 | Notable | Statements, threats, denials, visits and talks with no action yet, and comment pieces |
| 3 | Significant | Sanctions, arrests, protests, votes, interest rate decisions, and violence with few or no deaths |
| 4 | Serious | Ten or more deaths, an attack on a ship, on Gulf territory or on an energy site, a closed port, airspace or border, a broken ceasefire, or a currency devaluation |
| 5 | Critical | War declared, an invasion, a coup, a leader assassinated, a ceasefire that collapses, Hormuz closed, or 50 or more deaths |

Answer yes if you would give the same number, or if you hesitate between two numbers and the site shows one of them. Answer no if it should clearly be higher or lower. One side's claim that names no casualties is shown at 3 at most, so count 3 as right there.

## 2. Does the source label fit?

| Label | It should mean |
|---|---|
| Official record | The notice comes from the body responsible, such as the UK maritime office UKMTO or a ministry |
| Corroborated by, for example, 3 newsrooms | That many separate newsrooms reported it. Copies of one agency's text count once |
| One eligible newsroom, or Single source | One newsroom has it so far |
| Attributed to someone, not independently confirmed | That person or body says so, and nobody else has confirmed it |
| Claim, not confirmed, or Unverified claim | It rests on one side's word, or on state or partisan media |

Answer no if the label claims more than the reports show, or less.

## 3. Are the grouped reports about one event?

Answer yes if every report describes the same event, including later updates to it. Answer no if any report is about another attack, another place or another day, even on the same subject. Write in `notes` which one doesn't belong.

## When you're done

Send the sheet back as it is. The check passes when all 50 stories are marked, at least 45 are right on all three questions, and no story shown at severity 5 has the wrong severity.

To make a new sheet, or to score one, see [the commands](../scripts/accuracy_check.py).
