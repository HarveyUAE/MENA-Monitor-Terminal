# How doubtful stories are settled

Nobody marks or approves stories on this site. Rules decide what they can, two AI readers settle what the rules leave in doubt, and what stays in doubt is shown the careful way. This page is the method. [`scripts/settled.py`](../scripts/settled.py) applies the answers, [`settle_stories.py`](../scripts/settle_stories.py) and [`settle_severity.py`](../scripts/settle_severity.py) ask for them after every headline run, and [`measure_settling.py`](../scripts/measure_settling.py) repeats the measurements below.

## The same four steps for every question

1. **Rules first.** They are free, always give the same answer, and decide the clear cases alone.
2. **Two readers, apart.** `gpt-6-luna` reads first and `gpt-6.1-terra` second. Each sees only the reports. Neither sees the rules' verdict or the other's answer.
3. **A set default.** Nothing changes unless both agree, except where a middle value exists (severity).
4. **Answers are kept** with the reports they were given for, in `data/story-matches.json` and `data/story-severity.json`, so a story does not change back and forth. Without an answer, a key or any budget left, the rules stand.

## Do two stories report one event?

`same_event.py` scores every two stories. A pair a little below the line is in doubt, and so is a report only just inside its story.

| In doubt | What both readers have to say | Otherwise |
|---|---|---|
| Two stories | The same event. The first reader is asked twice, with the stories in either order, and both times has to find it more likely than not | They stay on separate cards |
| A report inside a story | The first says another event, in either order and not just a reaction to this one, and the second does not say the same event | It stays |

Two stories never join when the rules know them to be apart (another place, outcome or ship notice) or when readers have told any two of their reports apart. Separate cards are the default because a wrong merge misleads more than a repeat.

## How serious is it?

[The severity table](ACCURACY-CHECK.md) says what each level covers. The rules go by words, so talk of a strike can score as a strike. Each reader says which row of the table the story belongs to, and the middle one of the three levels counts. Level 5 needs both readers. A number of dead in the headline outranks a reader's own reading of it. The second reader is asked only when it can change the result. Risk levels keep using the rules' severity of each report.

## Which death toll?

`death_tolls.py` decides, without AI: the newest count of this event from a report that can lead it, held back when a single outlet leaps far ahead of the others. When reports of the same time disagree, the story shows the headline's count first and who reports another.

## What it achieves

Measured on 1 January 2027 on news that was not looked at while the questions were written: four editions of 580 reports for the matches and 97 leading stories for the severities. Two other AI readers, of another company, had marked the right answers from the wording alone.

| | Rules alone | With the readers |
|---|---|---|
| Events spread over several cards | 138 of 266 | 83 |
| Reports outside their event's main card | 252 | 132 |
| Stories holding another event | 28 of 232 | 24 of 240 |
| Leading stories with the right severity | 51 of 97 | 87 |
| Wrongly at severity 5 | 6 | 0 |

It costs about ten cents a day. Each job has a daily limit of its own, 8 and 4 cents, within the site's shared one. The repository variable `SETTLING_DISABLED=true` turns both off. The collector then still applies the answers in the two files, so delete those as well to go back to rules alone.

## What this cannot prove

- No person set the right answers. They come from AI readers of another company, who can share a mistake with these.
- Both readers come from one company. Agreement makes a mistake less likely and does not rule it out.
- The readers see headlines and the start of the text, as a visitor does. They do not check whether a report is true.
- About three events in ten still take more than one card, most often when a headline leaves out the place or the day, or when a report is mainly a reaction.

Before you change a model, a question or a limit, run `python scripts/measure_settling.py --ask` (about 30 cents) and compare. A change chosen by looking at the check days needs a newly marked day.
