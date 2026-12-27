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

- **Panel:** 8px corners, 1px `--line` border, 12px inset.
- **Panel header:** at least 40px high (44px on touch), 12px inset, 16px semibold sans title.
- **Table header:** 12px semibold sans, uppercase, on one line. Outer cells line up with the panel title.
- **Corners:** 2, 4 or 8px, or fully round. 4px for chips, 8px for panels and controls.
- **Controls:** 44px targets on touch, at least 24px with a mouse (Apple's Mac minimum is 20pt).

- **Section header:** one bar on every page. The section name (24px serif, 20px under 840px) sits first, its tabs start at the same x position, and status or actions sit at the end. Analysis pages add their own 20px title under the bar.
- **Data-set choice:** a labelled segmented control or select. Never a second row of tabs.
- **Table controls:** a control that changes a column sits in the panel header above it, and the note under the table names the current choice.
- **Scale:** a colored table prints its scale, with words and ranges, above the first row.
- **Missing value:** say why it is missing ("Not applicable", "No IMF figure", "Monthly data"). A bare dash needs a note under the table.
- **Explanation:** one line beside the number, the longer method behind a disclosure.

## Density

Compact is the default. On desktop it sets Today's theatres side by side, uses 24px market rows and drops a panel title that only repeats the selected tab. On the other tabs, long lists run in two columns, short panels are paired, and a market instrument takes one line (`compact-pages.css`). On phones, long sections start closed, long lists start short, and any link or menu that points inside one opens it (`phone-folds.js`). Standard and Reading keep the stacked, roomier layout. Compact removes space and repetition, never information: hidden headings stay available to screen readers.

## Today

One lead a screen. Today opens with a single headline (the day's brief, labelled as written by AI), three stories and one large map; then five measures; then the five highest theatre levels beside the scenarios. Everything else sits in one closed section, "More on today", and a link to anything inside it opens it first.

Today's map says one thing. Land is plain and only critical country risk is shaded; the listed stories carry their list number; ship incidents are teal and other reports small grey circles; each strait shows its ships against the usual level. The key is always in view. Only a story with a named town, port or site, or an official position, gets a pin and a number. The full map keeps every layer and colour. Live TV opens from a button on the map: nothing streams until it is pressed, and an open player comes back by itself only on a wide screen that is not saving data.

Country risk uses one five-step scale, `--lv1` to `--lv5`, on the map, its key and the level chips. A first visit shows no unread or alert counts: a count means something the visitor set up or has not seen since last time. Layout: `today-lead.css`.

## Accessibility

- Text contrast 4.5:1, or 3:1 from 18px and for bold text.
- Color never carries meaning alone: print the number, sign or word as well.
- One meaning per color.
- Every function is available at every screen size.
- Respect reduced motion.

## Sources

[Apple HIG](https://developer.apple.com/design/human-interface-guidelines) · [Material 3](https://m3.material.io/foundations/layout/applying-layout) · [Fluent 2](https://fluent2.microsoft.design/layout) · [Carbon](https://www.carbondesignsystem.com/building-blocks/foundations/spacing/overview) · [Atlassian](https://atlassian.design/foundations/spacing) · [Ant Design](https://ant.design/components/grid)
