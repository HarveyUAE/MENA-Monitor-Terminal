# Design specification

One rule set for every page and component. `tests/design_spec.test.mjs` fails the build when a stylesheet leaves it.
Tokens live in `reading.css`. Shared parts (panels, panel headers, table headers) live in `design-system.css`, loaded last.

## Where each rule comes from

| Decision | Chosen source | What was set aside, and why |
| --- | --- | --- |
| Usability, accessibility, hierarchy | Apple HIG | Primary reference. It wins any conflict. |
| Spacing scale | Atlassian | Fluent adds 10, 28, 36, 52 and 56px; Carbon has no 6 or 20px. Mixing them brings back near-duplicates such as 8 and 10px. |
| Grid | 12 columns (Fluent) | Already in use. Ant's 24 and Carbon's 16 columns give no extra benefit here and would mean rebuilding every page. |
| Screen-size steps | Material 3: 600, 840, 1200, 1600 | Ant and Carbon use different steps. One extra step at 1024px comes from Fluent (see below). |
| Token discipline | Carbon | Tokens do not change with screen size. A layout may move to another step on the scale. |

## Spacing

`0 2 4 6 8 12 16 20 24 32 40 48 64 80` px. Nothing else for padding, margin or gap.

| Token | px | Use |
| --- | --- | --- |
| `--sp-025`, `--sp-1`, `--sp-075` | 2, 4, 6 | Inside chips, table cells, icon and label |
| `--sp-2` | 8 | Inside controls, between related items |
| `--sp-3` | 12 | Panel inset, gap between panels |
| `--sp-4`, `--sp-5` | 16, 24 | Groups inside a panel |
| `--sp-6` to `--sp-10` | 32, 40, 48, 64, 80 | Page sections |

20px is also allowed. A `-1px` margin is allowed only to overlap two borders.

## Grid and screen sizes

12 columns. These are the only widths at which a layout may change:

| Name | Width | Layout |
| --- | --- | --- |
| Compact | under 600px | One column, bottom navigation |
| Medium | 600 to 839px | One column |
| Expanded | 840 to 1199px | Two panes; the dense three-pane Today and one-row navigation start at 1024px |
| Large | 1200px and up | Full desktop layout |
| Extra large | 1600px and up | Wider reading areas only |

One small-phone step at 375px and below tightens labels. Scripts that ask about width use the same steps.

## Type

Families: IBM Plex Sans for the interface, IBM Plex Mono for figures and times, Source Serif 4 for headlines.

| Token | px | Use |
| --- | --- | --- |
| `--fs-xs` | 11 | Smallest label (Apple's iPhone minimum) |
| `--fs-sm` | 12 | Source, time, notes, table headers |
| `--fs-md` | 14 | Body, rows, buttons |
| `--fs-lg` | 16 | Panel titles |
| `--fs-xl` | 20 | Page titles |
| `--fs-2xl` | 24 | Lead headline, large figures |
| `--fs-3xl` | 32 | Page hero only |

Weights 400, 500, 600. Line heights 1.2 (headings), 1.35 (rows), 1.55 (reading). Fluid headline sizes must start and end on the scale.

14px body is a deliberate choice for a dense desktop dashboard: Apple's default is 13pt on Mac and 17pt on iPhone.

## Components

- **Panel:** 4px corners, 1px `--line` border, 12px inset.
- **Panel header:** 32px high (44px on touch), 12px inset, 14px semibold sans title.
- **Table header:** 12px sans, sentence case. Outer cells line up with the panel title.
- **Corners:** 2, 4 or 8px, or fully round. 4px for chips and panels, 8px for controls.
- **Controls:** 44px targets on touch, at least 24px with a mouse (Apple's Mac minimum is 20pt).

- **Section header:** one bar on every page. The section name (24px serif, 20px under 840px) sits first, its tabs start at the same x position, and status or actions sit at the end. Analysis pages add their own 20px title under the bar.
- **Data-set choice:** a labelled segmented control or select. Never a second row of tabs.
- **Choice of groups:** when a reader must pick a group before seeing its data, show every group with one lead reading (Market prices on Today), not a closed menu.
- **Before the war:** one baseline everywhere, the last reading on or before 27 Feb 2026. Show the price itself beside the latest one, then the change.
- **Strait status:** Open, Conditional, Restricted or Closed on every page. A headline says "open with conditions" for Conditional.
- **Table controls:** a control that changes a column sits in the panel header above it, and the note under the table names the current choice.
- **Scale:** a colored table prints its scale, with words and ranges, above the first row.
- **Missing value:** say why it is missing ("Not applicable", "No IMF figure", "Monthly data"). A bare dash needs a note under the table.
- **Explanation:** one line beside the number, the longer method behind a disclosure.

## Density

Compact is the default. On desktop it uses 24px market rows and drops a panel title that only repeats the selected tab. On the other tabs, long lists run in two columns, short panels are paired, and a market instrument takes one line (`compact-pages.css`). On phones, long sections start closed, long lists start short, and any link or menu that points inside one opens it (`phone-folds.js`). Standard and Reading keep the stacked, roomier layout. Compact removes space and repetition, never information: hidden headings stay available to screen readers.

## Today

Today answers one question in under a minute: what is the situation across the Gulf and its chokepoints? One headline, written by rule from published data, states the straits and the attacks. Below it: one map, a risk level for nine countries, the scenarios, and the latest developments. Under them, open panels in pairs add what the first screen does not show (`today-more.js`): market prices, what changed, the theatres off the map, new sanctions listings, the daily brief, what is coming up, and the situations a reader follows. A panel that would repeat something above it does not belong there. On a phone each is one row with its key figure, opened by a tap; What changed starts open.

**What changed** shows values, from and to ("53% → 55%", "level 2 → 3"), and leaves reports and official notices to the news list, the attack count and its own full log. When one case of a scenario set has moved enough to list, every case that moved is listed with it, with the date compared.

**Direct links.** `#overview/next`, `/elsewhere`, `/sanctions`, `/brief` and `/changes` lead to a panel and open it on a phone; `#overview/live-tv` opens the player.

**Show little, hold much.** The first screen carries one number a country and one status a strait. Detail comes with pointing (a card with the facts and the latest news) and with selecting (the map moves in and the side column shows the whole picture). On a phone, tapping selects.

**Panels under the map.** Four side by side on a desktop, two by two on a tablet, one row to swipe on a phone: Getting through (the straits, and the oil that moved between them), Who it reaches (one tab a strait), Ports against a usual week, What it costs. Each number has a mark beside it; the source, date and exact counts come with pointing, focus or, on a phone, the country's detail. A row opens its country or strait. Lines answer to the pointer, a finger or the arrow keys. A bar's colour is its share of the reference named beside it: under a third, under two thirds, more. Both price lines share one scale, the change since the war began. Opening one strait turns "Who it reaches" to the other, so nothing is listed twice. `data/bab-exposure.json` is edited by hand; everything else is live.

**The story card says each thing once.** Headline, then one line for the outlet and time and one for seriousness and evidence. Then what happened, a line of context, the reports when there is more than one, and what it affects. A section with nothing to add is left out, never shown empty. The outlet, theatre and headline are not repeated lower down. Links to other views share one closed list, Explore and follow; AI inputs, edits to sources and counts sit in How this was assessed. A section menu appears only above three reports. A next date shows only if it is about the story. In a theatre, Strategic analysis comes after the theatre's own assessment and opens with what confirmed reports support; questions without evidence wait in one closed list, and no odds are shown before enough days are counted.

**Arrange panels.** The headline, the map, the risk levels, the main developments and What could happen next never move: they are the answer. Below them the reader orders and hides panels from one list (`today-arrange.js`), by button and keyboard, never by dragging or resizing. The order is applied before the panels are drawn, kept in this browser (`menaTodayLayout.v1`), and an order that cannot be read is no order. The foot of the page names what is hidden, and a link to a hidden panel shows it for that visit. A new panel takes its usual place and is marked New: add it to the list in `index.html` and its name in `today-arrange.js`.

**Type on Today.** Panel titles 14px semibold, body and names 14px, labels and notes 12px, tags 11px, scores 20px. Interface face throughout, figures that line up, 1.4 lines for sentences.

**The map is a real place.** Terrain, sea depth and night lights come from satellite and elevation data (`scripts/map-pictures`), under thin lines. Colour is kept for risk, attacks and the state of the straits. Four lenses (Conflict, Shipping, Energy and cables, Military) show one subject at a time, each with its own key; a new layer joins a lens or replaces something, never the default view. Names that would overlap are left to the card. A mark on the map has a published position or a named town; an approximate route or area says so. A headline puts a town on the map only when it reports something hit or intercepted there. What lies beyond the top edge is named at the edge. The page holds the room for each part and shows a small copy of the map picture first (`map/region-*-s.webp`), so nothing moves while the data arrives; files used only in a card or a detail are fetched when the reader first points at something.

**One risk scale.** 1 calm to 5 active conflict, on the map, in the theatre list and in alerts, from one review. Countries are rated one by one (`snapshot.states`; Iran and Iraq are theatres), and a theatre of several countries takes the highest level among them, in code (`roll_up`). The 1 to 10 country profile covers slower strengths and weaknesses; it is never shown as a second risk level on Today. "The worst case most likely to reach it" is the bad outcome with the highest probability among the scenario sets that country is exposed to (`EXPOSED` in `situation-now.js`).

**The News page has one idea: the last 48 hours.** Each theatre is a line, each story a mark on it at the time of its last new fact: larger and warmer when more serious, filled when confirmed. The line is also the filter. With no room for a line each (a phone, or the reader open beside the list), the theatres become one row of names over a single line. Everything else is quiet: a story is a headline and one line saying how serious, how sure, who reports it and where. Numbers, chips, boxes and sparklines stay out; they are one step away, in the story. `news-list.css` holds the whole page.

**A line of context adds a fact, or is not there.** Under a leading story, one figure or threshold its own reports do not give, from this site's data, with its source (`scripts/story_context.py`). Rules choose it and no model writes it. A summary that only says the headline again is left out.

**Map is not a tab.** Today opens on a map, and the full one is under More, on Timeline and on any story with a place.

**News** carries how far to trust it, its type and its seriousness. Live TV opens from a button on the map: nothing streams until it is pressed. Risk uses one five-step scale, `--lv1` to `--lv5`. A first visit shows no unread or alert counts. Motion is short, starts on a choice, and stops within five seconds. Files: `situation-now.js`, `situation-map.js`, `today-lead.css`.

## Analysis pages

**The page title is the answer.** One sentence, written by rule from published data (`page-answers.js`), with its date and "Automated, no human review" under it. The tab already names the page. When the data is missing or too old, the title falls back to the page's name.

**Order:** the answer, the figures behind it, the short reasons, then closed panels for method, assumptions and history. A change on a scenario is measured from the same day here and on Today (`MenaAnswers.since`).

**Every period side by side.** A price table shows the move since the war with a bar, then one day, one week and one month (`menaMarketTable` in `commodities.js`). A period that no row can show is left out. A phone keeps the latest price, the move since the war and one month. A page that opens on several tables gives each question one panel, and links to the sections with one line that is that section's own title.

**Scenarios** use green, amber and red for good, in-between and bad outcomes, as on Today, always beside the name and number. **Theatres** show the level, five steps, the daily levels since the scale last changed, and why a level is held. Styles: `analysis-pages.css`. A page joins the pattern with the class `an-view` on its section.

**Every tab follows it.** News, the full map, Markets, Live TV, My monitor (watchlist, saved briefings, alerts), Ask AI and Methodology open the same way: the section bar, one sentence that says what is there now, a line on what it covers, then the panel that answers it. A page with nothing to report says what it is for. Raw data status, such as "Evaluation paused", stays behind "About this reading"; the row says why in plain words. The main action on a page is an outline button, not a solid block of colour. On a phone a wire row is the headline with its age, then the source, its confirmation and the star on one line.

## Accessibility

- Text contrast 4.5:1, or 3:1 from 18px and for bold text.
- Color never carries meaning alone: print the number, sign or word as well.
- One meaning per color.
- Every function is available at every screen size.
- Respect reduced motion.

## Sources

[Apple HIG](https://developer.apple.com/design/human-interface-guidelines) · [Material 3](https://m3.material.io/foundations/layout/applying-layout) · [Fluent 2](https://fluent2.microsoft.design/layout) · [Carbon](https://www.carbondesignsystem.com/building-blocks/foundations/spacing/overview) · [Atlassian](https://atlassian.design/foundations/spacing) · [Ant Design](https://ant.design/components/grid)
