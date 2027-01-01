# Design system (dashboard pages)

Every page under `/app/` (Draft panel home, Practice, Keepers, Prep board, League,
Scouting, Dynasty trades, Stats, Strategies, Cheat sheet, Rewind, Account, and any new
page) shares one look, defined in `clients/src/site/`:

- `tokens.ts`: colours, type sizes, spacing, radii and the 44 px control height, as CSS
  variables (`--ot-*`) on `:root`. `CHART` holds the chart colours, `POSITION` the
  identity colours for QB/RB/WR/K/DEF and a few tier hues.
- `base.ts`: `SITE_CSS`, the shared pieces built only from those tokens. `DASHBOARD_CSS`
  starts with it, so a page that includes the dashboard's styles gets it for free.
- `PageHeader.tsx`: the header (logo, "OnTheClock / page name", the site menu). The menu
  itself is `SITE_PAGES` in `clients/src/ui/SiteNav.tsx`: five links (League, Draft, Prep, Players, Guide),
  with Prep and Players each a group of pages (How it did, Strategies and Your past draft keep a
  row of links to each other, outside the menu). A new page goes into a group there (or into
  `SITE_FOOTER`). A page of a group passes only `page="..."` to `PageHeader`: the header is
  named by the group and a row of links to the group's pages sits under it (`.ots-pages`).
  Pages keep their own addresses and code.
  A name too long for the row gets a shorter `menu.label` in its `page.json`. Each page under
  Players has "Find a player" (`site/FindPlayer.tsx`) between the row and its title.
  On a phone (720 px and below, or a touch screen under 450 px high) the row gives way to a
  bar fixed to the bottom (`SiteBar`: League, Draft, Prep, Players, Account; Guide moves to
  the footer). It is hidden while a field has the keyboard, is not on a running draft, and
  is 48 px high on a phone held sideways. The League page shows the league's name at the top
  right, which opens the league choice.
- `SiteFooter` (in `SiteNav.tsx`, list `SITE_FOOTER`): Dynasty trades, Account, Privacy, Terms,
  last in every page's frame; hidden when printing. The guide, privacy and terms pages get
  the same menu, bar and footer from the build (below), and
  `tests/e2e/site-frame.e2e.mjs` opens every page and checks menu, footer and header height.

The draft panel (`clients/src/ui/styles.ts`) keeps its own variables on `.otc` because the
extension puts it in a shadow root; the values match the tokens.

## Guide, Privacy and Terms

These three pages are plain HTML that reads without script. The build draws the app's own header
and footer into them (`scripts/site-chrome-plugin.mjs`, from `src/site/chrome.tsx`), and one small
script (`src/site/chrome-main.tsx`) draws them again for the light and dark switch and the Account
dot. `tests/plain-pages.test.ts` checks them; the build (`scripts/static-pages-plugin.mjs`) also
removes their comments and indentation. Words follow [WORDS.md](WORDS.md), which
`tests/one-voice.test.ts` checks on every page.

## Page top

Header, then the section's row of links, then the title and its one line:

```
[logo] Handcuff ........ menu (bar at the bottom on a phone)
Board  Practice  Keepers  Scouting  Sheet      <- Prep, Players and How it did
Keepers                                        <- the one h1, 32 px
For leagues where you keep players.            <- at most one line
```

On an upright phone, for someone who already uses the app (`data-known`, theme-init.js), the
header says where you are beside the mark, not our name: the league's name on the League page
(a button that switches leagues), else the section (`hereOf`). A title that the header or the
row of links already says is then only there to be heard (`saidAbove`). First-time visitors,
the Guide and a computer keep the whole name.

A page hands its title and line to `PageHeader`; only the League page, which sets its title
beside the league's name, draws `PageTitle` itself. Guide, Privacy and Terms copy the same
top in plain HTML, use only sizes from the scale, and have a 12 px side margin on a phone.
`tests/e2e/site-frame.e2e.mjs` checks this.

## Chips and position tags

Amber is only for actions and the chosen tab. A choice among a few filters is `<div class="ot-chips">`
with `aria-pressed` buttons; the chosen chip is white (`site/base.ts`). A player's position is
`<span class="ot-pos" data-pos="QB">`, the draft panel's tinted tag, with the colors in
`site/tokens.ts` (`POSITION`). Pages define neither: `tests/position-tags.test.ts` fails if one
does. Only the recommended player's large button on Practice is amber; the "Draft" buttons in
the player rows are plain.

## Injury tag and player rows

The order is always name, position, club, injury tag, so the tag has one place: the end of the
position and club, never beside the name. His injury status is always the one pill (`.op-injury`): 12 px, weight 600, a soft pill with a red tint
(`--ot-bad` on `--ot-bad-bg`) for Out, IR, PUP, Doubtful and Suspended, and a neutral grey one
(`--ot-text-2` on `--ot-raised`) for Questionable. Never in brackets, never as red running text.
In the draft panel it is a button that opens the explanation (`ui/InjuryTag.tsx`); on every other
page it stands still (`StatusTag` in `ui/StatusTag.tsx`), and `PlayerMeta` (`ui/PlayerMeta.tsx`) draws the whole
line. What he scores if he plays goes on the grey line under it: "4.6 pts, 7.2 if he plays"
(`league/counted.tsx`).

A move (a lineup change, a spot to fix, a pickup, a defense) is built by `league/move-row.tsx` and
drawn by `MoveRow` on every tab that lists it: the points with their sign, under them the win
chance or the weeks, then grey tags ("Bid $15", "Check waivers"; a tap shows the whole sentence),
then the clock and "Before Sun 12:00 PM". A tag that every row of a list would carry is one line
above the list instead.

## Folds

A fold is `<details>` with a `<summary>`. A fold that is a card is `<details class="ots-card">`:
closed, it drops the card's padding and is one 48 px tap row (the shared rule in `site/base.ts`;
pages add no margin of their own). Open, it looks like any card. A fold inside a card stays a
plain `<details>`. `tests/e2e/closed-folds.e2e.mjs` measures it on Keepers.

## League page buttons

`clients/src/league/tabs.ts` says where each League tab lives: `MAIN_TABS` are the buttons
(This week, Lineup, Waivers, Trades), and everything else is in a `MORE_GROUPS` group with a one-line
description of the question it answers. "More" is a list in the page (`MoreList.tsx`), not a
pop-up; a page opened from it keeps "More" marked and shows "‹ More" to go back. Tab ids never
change (alert links use them). A new tab goes in one of the groups with its description;
`tests/league-more.test.tsx` fails if a tab is not reachable in two taps.

"This week" (`ThisWeek.tsx`, wording in `this-week.ts`) opens first. It adds no advice: it orders
and words what the Lineup and Waivers answers already say (holes, changes, at most 3 pickups,
the defense to stream), leaves out a pickup that would drop a player a lineup change starts,
and each row opens the tab it came from.

Amber is for the one next action: the link to ESPN or Sleeper is the page's only amber button
(`data-kind="primary"`). Gains are green with a plus sign (`ot-up`); plain projections and counts
use the text color. The build leaves comments out of `styles.ts` and `base.ts`
(`scripts/css-comments-plugin.mjs`), so they cost nothing on a phone.

`MatchupCard.tsx` is the matchup at the top of This week (and, in a later change, Lineup): your
team and the opponent with projected points, a bar for the chance to win (green for what the
lineup changes add) and the sentence under it. It shows only what is known: no opponent, no
odds, a guillotine league or a knocked-out team each leave out what they lack. A job row is one
button: a position tag (`ot-pos`), what to do in bold, the rest small, and the points on the
right with how long they hold ("this week", "next weeks"). "How sure are we?" is one fold: its
closed line (`howSureShort`) and its open sentences (`howSureText`) come from the same case.

Under the jobs on a phone, "Your starters" shows the lineup as it is set: one face a starter, an
amber ring on each one to take out, a dashed circle for an empty slot, and one line ("9 set, best
lineup 128.1", or "3 playing, 2 done, 4 to come" once games start). A face opens the player view
and the rest of the card opens Lineup, which has the full table. From
900 px wide, the jobs sit left and "Your starters" (`Starters.tsx`) on the right, both as tall
as the taller one.

The Lineup tab opens with `MatchupCard` (its heading is the card's title), then Do now, Changes
to make, the amber button inside that group, the "How sure are we?" fold (`Sure.tsx`), Best lineup,
Close calls, the riskier-pick card and the notes. The page is one list in this order, so the
keyboard order is the order read. From 900 px wide a grid puts Best lineup in a second column
(`grid-row: 1 / -1`, with `margin-bottom` instead of a row gap so empty rows add nothing) and
the rest in the first. On Waivers the news alerts stay on top, full width; below them the moves
are on the left and the defense to stream and trending players on the right, so the page's order
and the order seen agree. Rows in these cards are lines between rows, not boxes in a box; a
news alert is a row like the others, two to a line from 1200 px wide.

Under 900 px (`useShort()`) This week and Lineup say things once and in fewer lines. This week
draws each move with `BriefRow.tsx`, and "Your starters" waits for the first kickoff while there
are lineup moves to make. Lineup has the small `MatchupCard`, one "Do now" card for the spots to
fix, the changes and the auto-subs with one amber button, then Best lineup, and "Other options"
with the close calls and the riskier or safer pick as closed lines. Phone alerts is one closed line
once it is on for the league. The order of the moves is the same at every width.

Lineup, Waivers and This week each end their list with a link to the league's team page on
ESPN or Sleeper (`GoLink.tsx`, address in `platform-link.ts`, from the league id only). The pages
for adding players could not be confirmed from a public source, so both links use the team page.

## Rules for a new page or tab

- Start with `<div class="ots-frame"><PageHeader page="..." title="..." />`, then cards, and end the
  frame with `<SiteFooter />`.
- A page that needs an access key shows `site/KeyForm.tsx`: one form, one wording.
- A page that is nothing without an account draws only `site/SignInGate.tsx` when signed out: its title, then one card (our drawing, a heading, one sentence, sign-in, the key folded under it). Pages that work without an account keep their own form where it is needed.
- No hex colours in a page's styles: use `var(--ot-...)`. `tests/site-tokens.test.ts`
  fails on a `--ot-` name that isn't defined.
- Pieces to reuse before writing new CSS:

| Need                               | Use                                                                        |
| ---------------------------------- | -------------------------------------------------------------------------- |
| A box of content                   | `<section class="ots-card">` with an `h2`                                  |
| Short explainer under a heading    | `<p class="ots-meaning">`                                                  |
| Small uppercase label              | `.ots-kicker`                                                              |
| The one main action                | `<button class="ot-btn" data-kind="primary">`                              |
| Any other action                   | `<button class="ot-btn">` (bare buttons in a card look the same)           |
| 2-4 short choices (Sleeper / ESPN) | `<div class="ot-seg" role="group">` with `aria-pressed` buttons            |
| Sections of a page                 | `<div class="ot-tabbar" role="group">` with `aria-pressed` buttons         |
| A tag on a team or player          | `<span class="ot-badge" data-tone="accent                                  | good | bad">` |
| A signed number                    | `.ot-up` / `.ot-down` / `.ot-flat`                                         |
| Inputs, selects, tables, details   | plain elements: they are styled already                                    |
| A position or tier colour          | `var(--ot-pos-qb)` ... `var(--ot-pos-def)`, with `var(--ot-bg)` ink on top |

- Bars either side of zero are `DivergingBars` and line charts use `chartkit`, both in
  `clients/src/league/`; they take their colours from the tokens (see below).
- Charts: two series are `--ot-series-1` (amber: the advice, or you) and `--ot-series-2`
  (blue: the real managers, or everyone else). Gains and losses are `--ot-gain` and
  `--ot-loss`, on either side of a zero line and always with a signed number beside the
  bar (never colour alone). Axis text `--ot-chart-label`, grid `--ot-grid`.
- Sizes, corners and shared pieces: see the visual standard below. `tests/shared-pieces.test.ts`
  fails on a page rule that restyles a shared class, a fixed `font-size` or a fixed `border-radius`.

## Before you ship a screen

These are faults that a look at a page standing still does not find. The browser checks in
`clients/tests/e2e/` fail on most of them; add the new page to `screens.mjs` so they open it.

- **Keep the keyboard's place.** A button that goes away once it has worked sends focus to what
  replaced it (`site/AgainButton.tsx` has the pieces). Never leave it on the page's body.
  (`focus-sweep.e2e.mjs`)
- **Say when it is ready, once.** A screen reader hears a line that was on the page before the
  words arrived (`role="status"`), or an alert. A line that appears already filled is often
  skipped. (`announce.e2e.mjs`)
- **No text only in a tooltip.** A phone and a keyboard never see it.
- **3 to 1** against what is behind for field borders, focus rings and any shape that carries
  meaning; 4.5 to 1 for words.
- **24 px targets** at least, 40 px high for a thumb in the panel.
- **The chosen one looks chosen in a contrast theme:** a shadow or a soft fill is dropped there,
  so give it an outline or `Highlight`. (`every-screen.e2e.mjs`)

## Seeing what a change moved

Run `npm run compare:looks -- origin/main` (in `clients/`) before a pull request that touches a
shared style, and look at every page you didn't mean to change. It builds `origin/main` and your
working tree, photographs every page of both with the same made-up answers (phone and laptop,
light and dark), and writes `index.html` with only the pages that differ, the most changed first
(`--out <folder>` picks where; `--only Waivers` picks pages; a second ref compares two commits).
It takes a few minutes and is not a check: a wanted change is a difference too. A page one of the
versions can't show is listed as "could not open".

## During the season

From 15 August to the end of the fantasy playoffs (week 17), no page, tab or button moves,
changes its name or goes away. People use the app every week then, and things that move
are among the strongest complaints about other fantasy apps (#1361).

Allowed in those months: mending a fault (also when the mend has to move a button, one
that is covered on a phone for example), wording inside a page, and new things that move
nothing. A pull request that has to break the rule says why in its description. Outside
those months a move is fine, with a line in What's new saying where the thing went
(a file in `clients/src/site/whats-new/`).

## The visual standard

- **Space:** steps of 4 px. 16 px at the page's edge on a phone, 12 between cards, 24 before a new
  heading, 16 inside a card. Rows with a picture are 60 px, others 48. Anything tappable is at
  least 44 px high.
- **Type:** page title 32 and card heading 20 in the headline font; body 15; small 13; tags 12;
  key numbers 24, the one key figure 40; digits in columns the same width. Nothing a person must
  read is under 13 px. Use `var(--ot-text-*)`, never a number.
- **Cards:** the fill shows the edge, no border (a warning's red edge is the exception, because it
  carries meaning). No card inside a card. Rows are split by one thin line. Corners: 14 px cards,
  10 px controls, 6 px tags; round only for pictures and filter chips. A page never restyles a
  shared class; a real need becomes a named variant in `site/base.ts` (`data-plain`, `data-tone`).
- **Pictures:** a player always has a picture or team logo at the start of the row, 40 px in lists
  28 in dense tables and 64 where one player leads a page, from the shared component
  (`ui/PlayerPic.tsx`). His club's color stands only behind a real photo. Without one the disc is
  neutral (`--ot-raised`, a 1 px line in `--ot-line`) with his letters in `--ot-text-2`, and the
  club's small logo stays; a defense is its club's logo.
- **Team discs:** a fantasy team has its lettered disc in the same three sizes
  (`site/TeamDisc.tsx`), so a full-color disc with letters is always a team. `teamLetters` is the
  one function that makes them: "Sunday Scaries" is SS, the default "Team 10" is 10.
- **Tapping a player** opens his player view, the same everywhere: a sheet on a phone, a panel
  down the right edge of a laptop (`clients/src/player/`). A row draws `Tap` where it drew `Pic`, and gets the class
  `ot-taps`; inside a button or a label keep `Pic`. The view is its own script, fetched at the first tap.
- **Order of a page:** title, at most one line of text, then the thing the page is for within the
  first 300 px on a phone. Explanations go in a fold at the end.
- **Loading:** grey shapes of what is coming, never a lone sentence. Where the person's own part goes
  above the page's, wait a moment for both (`ui/hold.ts`), so nothing moves down under a finger. **Nothing to show:** a small
  drawing, one heading, one sentence, one button.
- **Icons:** one line-drawn set, 20 to 24 px, always with a word beside or under it. No emoji.
- **Amber:** the one next action, the chosen tab and your own numbers. Nothing else.
- **Motion:** 120 to 200 ms, only on what the person touched or what just arrived; none when the
  device asks for less motion.

**Text grows with the phone.** Every `--ot-text-*` is a number of `--ot-u`, which is 1 px at
the default text size and follows the iPhone's text size setting or the browser's font size,
up to twice (`site/tokens.ts`). So never write a text size in px, rem or a `font:` shorthand
with a number: write `var(--ot-text-*)` or `calc(N * var(--ot-u))` (tests check it). Let
boxes with text grow (`min-height`, not `height`), let rows wrap, and put a wide table in its
own scroll box. `tests/e2e/large-text.e2e.mjs` opens each page at twice the size. Don't set a
font size on `html`: it would undo the setting.

## When something doesn't load

One shared piece, `clients/src/site/Problem.tsx`; no page draws its own.

- **Block** (`Problem`): a whole page or card failed. Icon, "We couldn't load this week", one
  sentence of ours, one "Try again" (amber only when it is the page's one action), and the status
  ("Error 500") in small grey for a report.

  ![The error block](images/problem-block.png)

- **Row** (`ProblemRow`): one part of a card failed while the rest shows: "Waiver moves didn't
  load." and a "Try again" link. Never two blocks in one card.

The server's own text is shown only where it wrote a refusal for people (4xx, or a 503 that
says something like "your account was kept"), and never for 500, 502 or 504 (`readableDetail`
in `site/problem-words.ts`).

## Icons

One line set: drawings copied from [Lucide](https://lucide.dev) (`lucide-static` 1.96.0, ISC license, text in `docs/LUCIDE-LICENSE.txt`), inline in `clients/src/site/Icon.tsx` (24 px grid, 2 px line, `currentColor`, `aria-hidden`). Add a drawing by copying its paths from that version; a test fails when one is used nowhere. Always beside a word, except close and back (those keep an `aria-label`).

## Small print

Between a heading and the first row or control there is at most one sentence. A note about one
row is a tag on that row (three words at most; the whole sentence is its accessible name). Every
other explanation, source, caveat and "how sure" line of a tab or card goes in its one closed fold,
`site/About.tsx` ("About these numbers", with the age of the numbers in its label). Notes are grey,
never amber. A warning that changes what someone should do (locked players, old data, no answer
from ESPN) stays in view. `tests/e2e/small-print.e2e.mjs` counts the words on the League tabs.

## Text sizes: sentences and labels

Two sizes carry nearly all text, and which one a line gets depends on what it is (#1831):

- **A sentence someone reads** is `--ot-text-base` (15): a reason, an explanation, what a move
  gains, an empty or waiting state's text, a notice, a form hint, what a fold says once open.
- **A label or a figure's caption** is `--ot-text-sm` (13): column heads, the position and club
  under a name, "projected 130.4", tags, a fold's summary, timestamps, the footer. Tab and menu
  labels are 13 on a phone and 15 on a laptop (`site/wide.ts`).

A player's name is never a label: it is larger or heavier than the line under it. Nothing is
below 12. The live draft panel keeps its own sizes, set for a glance. `tests/text-size.test.ts`
holds the rule for the shared classes, and `tests/e2e/text-size.e2e.mjs` checks that under 45% of
the characters on This week, Lineup, Waivers and the trade ideas are 13 px or smaller.

## A new page

A page beside League is a folder of `clients/src/dashboard/` with an `index.html` and a
`page.json`. That file is all the build, the menu, site search, the server and the phone and
accessibility checks need (`clients/scripts/pages.mjs` checks it). Ten lines:

```json
{
  "label": "Bye weeks",
  "report": "Bye weeks",
  "menu": { "section": "Prep", "order": 65 },
  "footer": null,
  "search": {
    "order": 65,
    "icon": "clock",
    "words": "off week",
    "where": "Prep"
  },
  "everything": {
    "group": "NFL",
    "line": "When is my player off?",
    "added": "2027-03-01"
  },
  "description": "Every NFL team's bye week, for planning your fantasy football roster."
}
```

- `label`, `report` (its name in a problem report), `menu`, `footer`, `search` and
  `everything` are always there; `null` means not there. Each `order` is that page's alone.
- `description` is what a link preview says, under 160 characters.
- `sharePicture` (`share-<page>.png`) is the page's own picture under a shared link, drawn by
  `npm run share:images`. Without one the link shows `share.png`.
- `listed` (`{ "order": 100 }`) lets search engines list it. Leave it out unless that is meant.
- `early` is what the page asks the server for first, exactly as its code asks
  (`["/api/v1/ages?scoring=ppr"]`; in a league `"{league}/transactions{user}"`): at most four.
  A small script asks for it while the page's code is on its way, which shows the page about a
  quarter of a second sooner on a slow phone. The page passes `fetchEarly` (`core/early.ts`)
  to its app as `fetch`, so that it takes the answer over. `tests/e2e/early-answers.e2e.mjs`
  fails for an address the page doesn't ask for, or asks for again.
- `checks` (`{ "phone": false }`) leaves it out of a walk. Leave it out: every page is walked.

- `everything` puts it on Everything (/app/all/): its group, the question it answers, and the
  day it was added (marked New for two weeks). A page under More says these in its own file.
- `related` (up to three addresses under /app/): the "See also" links at its foot, the pages
  that answer the next question someone has there.
- `more` (`{ "order": 40, "when": ["season", "january"] }`) also gives it a tile under More of
  the League page, at those times of year (`timeOf` in `league/kickoff.ts`: `season`,
  `january`, `off`, `august`). For a page someone in a league looks for there.
- How people ask for a page in their own words ("who is hurt") goes in `site/search-also.ts`;
  `tests/search-words.test.ts` holds the everyday questions to the page they should find.
- A question about players ("Gibbs or Bijan?") is read by `site/ask.ts` (fixed patterns, no AI)
  and answered over the results by `site/answers.ts`, from the same route and in the same
  words as the page that shows it. A new kind of question is a reader in the first, an answer
  in the second and a row in `tests/ask-question.test.ts`; never a sum of its own.

## A new League page

A page under More on the League page is three new files and no line in a shared one:

- `clients/src/league/pages/<name>.json`, everything said about it (`clients/scripts/pages.mjs`
  checks it). Every field is in every file; `null` means none:
  - `id` (in its address, never changed), `label`, `needsOpponents`.
  - `group` (`"now"`, `"race"`, `"back"`), `order` (its place in the More list, its alone),
    `about` and `icon`: its row under More.
  - `section`: the group of More's tiles it stands in (`league/more-layout.ts`).
  - `search`: `order`, `icon`, `words`, and `group` and `line` for Everything.
  - `linked` (an address or site search may open it), `on` (whose list has the row: `"all"`,
    `"not-yahoo"` or `"sleeper"`).
  - `related`, the one field that may be left out: the "See also" links at its foot, two or
    three of them: other League pages by id (or a tab: `lineup`, `waivers`, `trade`), and
    pages outside by address. A League page opens in place, and is left out in a league that
    doesn't have it.
  - `what` (after "We couldn't load "), `before` (what it will show before week 1).
  - `early` (may be left out): what it asks the server for first, as for a page above.
- `clients/src/league/pages/<name>.ts`: `css`, and `load` to fetch the page's code.
- `clients/src/league/help/<id>.json`: its help.

A page that shows only for some leagues also says so in `league/tabs.ts`, and in
`clients/tests/season/pages.ts` where the short season must not expect its row.
