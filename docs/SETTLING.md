# How doubtful stories are settled

Nobody marks or approves stories on this site. Rules do what they can, two AI readers settle what the rules leave in doubt, and what stays in doubt is shown the careful way. This page is the method. [`scripts/settled.py`](../scripts/settled.py) applies the answers, [`settle_stories.py`](../scripts/settle_stories.py), [`settle_severity.py`](../scripts/settle_severity.py) and [`settle_sources.py`](../scripts/settle_sources.py) ask for them after a headline run, about every half hour, and [`measure_settling.py`](../scripts/measure_settling.py) repeats the measurements below.

## The four steps

1. **Rules first.** They are free and always give the same answer. Most matches are clear and never reach a reader.
2. **Two readers, apart.** `gpt-6-luna` reads first. `gpt-6.1-terra` reads second, and only where its answer can change something. Each sees only the reports: not the rules' verdict, and not the other's answer.
3. **A set default.** Two stories join only when both readers say so, and only both can change which reports count for a label. For severity, the middle one of three levels counts.
4. **Answers are kept** with the reports they were given for, in `data/story-matches.json`, `data/story-severity.json` and `data/story-sources.json`, so a story does not change back and forth. Without an answer, a key or any budget left, the rules stand.

## Do two stories report one event?

`same_event.py` scores every two stories. A pair a little below the line is in doubt, and so is a report only just inside its story.

| In doubt | What it takes | Otherwise |
|---|---|---|
| Two stories | Both readers say the same event. The first is asked twice, with the stories in either order, and both times has to find it more likely than not | They stay on separate cards |
| A report inside a story | The first reader says another event, in either order and not just a reaction to this one, and the second does not say the same event | It stays |

Separate cards are the default because a wrong merge misleads more than a repeat. Two stories also stay apart when the rules know them to be (another place, outcome or ship notice), or when the first reader finds any two of their reports very unlikely to tell one event.

## How serious is it?

[The severity table](ACCURACY-CHECK.md) says what each level covers. The rules go by words, so talk of a strike can score as a strike. Each reader says which row of the table a ranked story belongs to, and the middle one of the three levels counts. A story stays at level 5 only when both readers put it there. Risk levels keep using the rules' severity of each report. The reports of such a story carry the settled level as `storySeverity`, for the pages that list a story without an event.

Words that three newsrooms report, such as a threat of new strikes, stay in the news at severity 2. They rank below the attacks.

## How many newsrooms report it?

The source label counts the newsrooms that report the headline's own news, in two steps. A headline that gives somebody's word keeps a label that says whose it is, and ranks as one source. When at least five newsrooms also report the event on their own account, it ranks by them, under the same label. A story that sources contest always ranks as one source.

1. **Which reports tell that news?** A story also holds reactions, consequences and neighbouring news. The rules compare the words of two headlines, so "Britain evacuates embassy staff" did not count for "UK withdraws diplomats", and a search for sailors did count for "Two more crew members missing". Explosions heard in a city do not confirm a headline that says who struck it. Where a report does not plainly repeat the headline, the first reader is asked, and where it disagrees with the rules, the second. Only both of them together can overrule the rules, and never to count a report that denies the headline. At most ten reports of a story are asked about: with more, it is well supported either way.
2. **Which of these are one text?** Rules decide, without AI. An agency's report counts once, whoever carries it: under the same words, under the agency's headline with a word or two changed or cut, or when the text says "told AFP". Another name, number, outcome or speaker in the headline makes it another report. Of equal copies, the best graded stands for the text.

## Which death toll?

`death_tolls.py` decides, without AI: the newest count of this event from a report that can lead it, held back when a single outlet leaps far ahead of the others. When reports of the same time disagree, the story shows the headline's count first and who reports another.

## What it achieves

Measured on 1 January 2027 on four editions of 580 reports for the matches and 76 leading stories for the severities, none of them looked at while the questions were written. About a fifth of the reports in those editions also stand in one that was. Two AI readers of another company had marked the right answers from the wording alone.

| | Rules alone | With the readers |
|---|---|---|
| Events spread over several cards, of 266 with two or more reports | 138 | 83 |
| Reports outside their event's main card | 252 | 132 |
| Stories holding another event | 28 of 232 | 24 of 240 |
| Reports in the wrong story | 38 | 36 |
| Leading stories with the right severity, of 76 | 39 | 69 |
| Wrongly at severity 5 | 6 | 0 |

On the five editions that were looked at, reports in the wrong story went from 37 to 47 while events on several cards fell from 156 to 111 of 326. So the gain is in fewer repeats, not in fewer wrong merges.

For the source labels, 200 leading stories of 21, 24, 27 and 29 December, which the change had not seen. The examiner of the [weekly check](ACCURACY-CHECK.md) marked the labels before and after without being told which was which:

| | Before | After |
|---|---|---|
| Labels that fit | 176 | 184 |
| Too strong | 16 | 10 |
| Too cautious | 8 | 6 |
| Right on everything | 105 | 112 |

Every label that fitted before still did, and one of the 200 places went to another story. Among all 640 stories of those days, 27 labels changed. An AI reader of another company, also not told which was which, preferred the new one 21 times and the old one 5 times. No story changed its reports, and three moved by one level of severity, one of them a leading story. A label that is still wrong is mostly a count that is too high.

## What it costs

About 12 cents a day, and with the weekly check at most 15. Each job has a limit of its own: 5 cents for the matches, 5 for the severities, 2 for the source labels and 1 for [the filter's second look](FILTER-TRIAL.md). Much of the price is the fixed text of each call, so a job collects its questions for half an hour. A story that the rules put at level 5, and a source question about one of the ten leading stories, do not wait for that. A quarter of the money is there at midnight UTC and the rest comes evenly over the day, except that those urgent questions may use what is left of it. Replaying two full days showed that the severities would otherwise run out of money by the afternoon. On a busy day up to a third of the match questions, the least likely ones, are not asked at all. The repository variable `SETTLING_DISABLED=true` stops the questions. The collector still applies the answers in the three files, so delete those as well to go back to rules alone.

## What this cannot prove

- No person set the right answers. They come from AI readers of another company, who can share a mistake with these.
- Both readers come from one company. Agreement makes a mistake less likely and does not rule it out.
- The readers see headlines and the start of the text, as a visitor does. They do not check whether a report is true.
- None of the 76 stories was clearly at level 5, so the test says little about a level 5 that is missed.
- About three events in ten still take more than one card, most often when a headline leaves out the place or the day, or when a report is mainly a reaction.
- Some copies still count as a second newsroom: an agency's story rewritten without naming it, and headlines that differ in a name or a number.
- When A matches B and B matches C, all three share a card, even if the readers were unsure about A and C.

Before you change a model, a question or a limit, run `python scripts/measure_settling.py --ask` (about 30 cents) and compare. It repeats the first table, not the one for the source labels. A change chosen by looking at the check days needs newly marked ones.
