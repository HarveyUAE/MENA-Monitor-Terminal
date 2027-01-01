# The weekly accuracy check

MENA Monitor groups news reports into stories by computer. Each story gets a severity from 1 to 5 and a label that says who reported it. No person checks them. Once a week an AI examiner marks the 50 leading stories instead, and [`scripts/self_check.py`](../scripts/self_check.py) publishes the result in `data/accuracy.json` and on the method page.

The examiner, `gpt-6.2-sol`, settles nothing on the site. It reads up to 12 headlines of each story, the opening text of the first report and the source label, and is not told the severity that the site shows. Ship notices from UKMTO are left out: each is one record in its issuer's words. It answers the three questions below, and then looks for stories that tell one event twice.

## Who checks the examiner

Almost half of what it reads are cases with a known answer, mixed in without a word about them, and other ones each week:

| Planted | How many | What it has to do |
|---|---|---|
| A report moved into another event's story | up to 7 | Name that report |
| A story left whole | 7 | Name no report |
| One report labelled "Corroborated by 5 newsrooms" | 7 | Call the label too strong |
| One report labelled "One eligible newsroom" | 7 | Find that the label fits |
| A story listed again under another headline | 10 | Find the repeat |
| The same story where it is listed first | 10 | Not call it a repeat |
| A story with a known severity, two of them at level 5 | 11 | Give that severity and no other |

It has to get 80% of them right, and more than half of each kind, so one that approves or objects to everything fails. When it does not, or leaves a question open, the check does not count and runs again the next day. The known answers come from AI readers of another company, as in [SETTLING.md](SETTLING.md).

## 1. Is the severity right?

Severity is how serious the event is for the region's security, politics and trade if the report is true. It is not about how sure you are that it happened.

| Severity | Word | What it covers |
|---|---|---|
| 1 | Routine | Everyday news with no effect on security, politics or trade |
| 2 | Notable | Words without action: statements, threats, fears, denials, visits and talks. Also business news, comment, and accidents such as a bus crash, however many die |
| 3 | Significant | Sanctions, bans, arrests, kidnappings, protests, votes, interest rate and credit rating decisions, a force majeure, and orders to leave or take shelter. Floods and earthquakes, however many die. Violence that kills fewer than ten |
| 4 | Serious | Violence that kills 10 to 49. An attack on a ship, on an energy site, port, airport, base, embassy or hospital, or on Saudi Arabia, the UAE, Qatar, Kuwait, Bahrain or Oman, even if it was intercepted. Sea mines, a seized ship, an execution, a blockade, a state of emergency, a closed port, airspace or border, a ceasefire violation or a currency devaluation |
| 5 | Critical | War declared, an invasion, a coup, a leader assassinated, the end of a ceasefire, Hormuz closed, or violence that kills 50 or more |

If the table names this kind of event, use that number, and answer no when the site shows another. If two rows fit, or none does, either number is right.

## 2. Does the source label fit?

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

The number can be lower than the outlets listed. It leaves out copies of one agency's text, reports that only react to the news, state media such as Anadolu, IRNA, Mehr News and Bahrain News Agency, and partisan media such as Iran International and Middle East Eye. The label is wrong only when it claims more than the reports support, or is clearly too cautious.

## 3. Are the reports about one event?

Every report should be about the same event. Updates, replies to it, its effect on markets and a rising death toll all belong to that event. Another attack, another place or another day does not, even on the same subject.

A story that tells the same event as an earlier one on the list is marked as repeated, and the first of them is judged as usual.

## The result

A story is right when nothing is wrong with its severity, its label or its grouping. The target is 45 of 50, with no story wrongly at severity 5. The site is well short of it.

Before the first weekly check, the same examiner marked four editions of 28 December to 1 January twice: as the rules alone make them, and with the two AI readers that settle doubtful stories. Of 200 stories:

| | Rules alone | With the readers |
|---|---|---|
| Right on everything | 76 | 110 |
| Severity right | 121 | 171 |
| Source label fits | 168 | 154 |
| Grouping right, and not a repeat | 149 | 165 |
| Wrongly at severity 5 | 11 | 0 |

In these readings it gave the right answer in 313 of 327 cases with a known one. A second reading of the same stories with the readers, under the stricter test above, found 117 right and got 212 of 234 known cases. It wanted four stories raised to level 5.

The source label got worse. A story that takes in more reports names more newsrooms, and some of those only carry the same agency's text or the same official's words. On 2 January the label learned to [count such reports once](SETTLING.md#how-many-newsrooms-report-it), and on 200 other stories the labels that fit went from 176 to 184. Some of what the examiner rejects is its own mistake. What else it finds wrong is mostly one report of a neighbouring event inside a larger story, and a second card for an event told in other words.

## What follows from it

No one has to read the result for something to happen.

- **The owner's alert** opens for a day when fewer than 20 stories are right or the examiner disagrees with a severity 5. A severity 5 that the readers have lowered since the last edition doesn't count while their severities are in use, because the next edition corrects it. The alert opens too when no check has counted for nine days, and stays until one does.
- **Severity goes back to the rules** while the two readers that correct it are right less often than the rules, and returns when they are not.
- **Grouping goes back to the rules** when more than a third of the stories that the readers joined hold a wrong report of theirs. One check has only about eight joined stories, so the last four count together. The readers get another try once the bad checks are older than that.

## What this cannot prove

- The examiner reads headlines. It cannot tell whether a report is true, or whether the site missed a story.
- It is a model too, from the same company as the two readers, though not the same one. The planted cases show how often it is wrong, not why.
- It marks 50 stories of one moment in the week. Two readings of one edition differed on 4 to 11 stories, so a small change means nothing.
- A label counts as wrong when several newsrooms only repeat one statement, which headlines do not always show.
