# What public text may claim

One table of what Handcuff may say about itself in public: the Stats page, the
Strategies page, the guide, the store listing, the README and the front page. It
exists so a stranger can trust the words and so nobody promises what our own tests did
not show.

**The rule.** Public text uses the *May be said* column only, extended by the rulings and
marketing wording below (each of which gives its comparison and its small print). A number on a public page
needs a row here, with the doc that holds its test. If a test changes a row (the January
test of the 2026 leagues, or a new measurement), change this table first, then the
pages.

| Part | May be said | May not be said | Where it is tested |
| --- | --- | --- | --- |
| Lineups | "On past Sleeper leagues, checking before every kickoff gained about 0.7 points a week over managers who check often; about 0.5 with ESPN's lineup spots" | that it wins leagues; that the gain holds without checking before each kickoff | [LINEUP.md](LINEUP.md#how-sure-the-page-says-it-is), [ALERTS.md](ALERTS.md#the-reminder) |
| Lineups, tournament field | "On the lineups really set in the Scott Fish Bowl, an invitation tournament of 2,640 teams over 2019 and 2020, the same rule scored about 1.9 points a week more than the teams that never left a dead starter in another week (range +0.9 to +2.7, about 1% of a team's score), in both seasons. Lineups only, if checked before each kickoff." | the number for all teams of the tournament (it is mostly teams that left a dead starter, and not a fair comparison); that it "beats the experts", sharp managers or fantasy writers; that it wins leagues or tournaments; any number without "if checked before each kickoff"; that it is a new season of evidence | [LINEUP.md](LINEUP.md#tournament-field-2019-and-2020) |
| Draft | "Compared with real managers on past Sleeper drafts", all seasons together, with the range for any season | that it beats sharp drafters; any single season as the headline | [SCOREBOARD.md](SCOREBOARD.md), [BACKTEST.md](BACKTEST.md) |
| Who lasts | how often its percentages came true | any claim about winning | [SCOREBOARD.md](SCOREBOARD.md#pick-prediction-who-the-other-managers-take) |
| Waivers, trades | "Suggestions. Not shown to beat active managers" | any gain | [WAIVERS.md](WAIVERS.md), [TRADES.md](TRADES.md) |

The Lineups figure was corrected on 26 Dec 2026, from about 0.9 to about 0.7 (and from "about
half that" to about 0.5 for ESPN's lineup spots). The old group of "managers who check
often" was only screened in weeks 1 to 11. Later in the season it still held teams that had
stopped setting lineups, and beating those inflated the number. The new figure counts a
team's week only if it started no player known to be out in any other week of the regular
season. The tournament-field row is on no public page and is not cleared as an ad line.

## Marketing wording (owner's decision, 24 Dec 2026)

Marketing may say what the app is *for* and show our past results as results, never as
what users got and never as a promise. In ads, the front page and the store a number
keeps only a few plain words saying what it was, and a "How we tested" link where a link
is possible (the Stats page, section `#how-we-tested`). The complete small print is
below and on that Stats section.

Allowed short forms (the words about trades and pickups stay: the lead shrinks once
managers make real moves):

* "Built to help you win your league" (also "...your fantasy league", "...your fantasy
  football league") and the question "Will it win me my league?". A purpose, not a result.
* "More trips to the playoffs: 63% with Handcuff's picks, 53% with the manager's own" +
  "In replays of 1,200 real drafts, before any trades or pickups". Source: [SCOREBOARD.md](SCOREBOARD.md) head
  to head (63.2% v 51.9% in 2025, 63.2% v 53.9% in 2026, 600 drafts each).
* "69% more championships" + "In replays of 1,200 real drafts, before any trades or
  pickups", with the plain rates (14.3% v 8.5%) right beside or under it and the "How we
  tested" link. Pooled from SCOREBOARD.md head to head: 16.6% v 8.2% (2025) and 12.0% v 8.7%
  (2026), 600 drafts each, both ranges above zero; (14.3 / 8.45) - 1 = 69%. The code computes
  it in one place (`headToHead` in `clients/src/stats/pooled.ts`) and the Stats page shows
  the same number. Not allowed: "twice as many titles", either season alone in an ad,
  "69% better chance for you", or any wording as what users got.
* "Our picks outscored the manager's own in nearly two out of three drafts" + "in replays
  of 3,000 real Sleeper drafts". Source: SCOREBOARD.md advice edge (67% and 62%, 1,500
  each).
* "About 0.7 more points a week from your lineup" + "On past Sleeper leagues, checking before every kickoff".
  Source: [LINEUP.md](LINEUP.md#how-sure-the-page-says-it-is).

Complete small print (kept here and on the Stats page, not in the ad line): 2025 and 2026,
first 13 weeks; one team in each draft, scored on real results; same draft spot, no trades
or waiver claims for either side; the real managers are of any skill and the advice is
not shown against the most active managers; the lineup gain needs a check before every
kickoff and is about 0.5 points a week with ESPN's lineup spots. Both seasons' title numbers
are on the Stats page, with the notes that 2025 did most of it, that 2026 was scored on 13
weeks (weeks 11 to 13 as the playoffs), that titles swing with one hot player, and the
version tested. (On the Stats page, Caleb had the two statements about any skill and the
most active managers removed on 28 December 2026.) Before anything is published, the playoff and title numbers are rerun on
the current version and the text is changed or dropped to match.

Not to be said: a single season's title number, "twice as many titles", that it beats sharp or active managers, any waiver or trade gain, a result worded
as what users got, "proven to win", "guaranteed", "beats the experts", or any other "win
your league". The phrase test allows only the two wordings in the first bullet.

## Number bank rulings (24 Dec 2026)

The marketing number bank (in the project files folder, marketing-numbers, NUMBERS.md) proposes 17
numbers. Rulings, in its numbering. "Rerun" means the draft replay is rerun on the
current version first (issue #1173 adds the whole-draft planner to it) and the text is
changed or dropped to match; nothing in a rerun row is published before then.

| # | Ruling |
| --- | --- |
| 1, 2, 3, 4 | Allowed after the rerun, with the plain rates beside them. Top-three finishes (#2) leads if titles shrink. |
| 5 | Allowed: "About 3 more points a week than managers' own lineups", with "on past Sleeper leagues, checking before every kickoff". It compares with managers of every skill, so the Stats page gives the small print (7,207 teams, 14 extreme-scoring leagues left out) and the 0.7 against managers who check often. Never put 3 next to "managers who check often". |
| 6, 7 | Allowed, for the model live from 24 Dec 20:03Z (models-cloud-decay02, from its own run report): the real next pick was among our five likeliest 59.5% of the time, against 40.8% for the five best-ranked players left by average draft position, over 177,535 picks in 1,000 real 2026 Sleeper redraft drafts it had never seen. Odds that come true: said 25 / 35 / 45 / 55 / 65 / 75 / 85%, happened 25-26 / 36 / 45-46 / 57 / 66 / 76 / 86%. Never pair 59.5% with "a third" or the old 55% v 39%. When a newer model goes live, 6, 7 and 15 change together, and this row is the one place that holds their figures. |
| 8, 9, 10 | Allowed with their small print. #9 and #10 say "in replays of past Sleeper leagues". |
| 11 | Not in ads. The Sunday look compares our advice with itself and sits next to waivers; the Stats page may carry it with the line that active managers still did better than our waiver advice. |
| 12 | Allowed after the rerun, in a superflex post only, saying it is the superflex drafts (521 of 3,000), a slice picked because it did best. |
| 13 | Not allowed: tested on Sleeper managers while the bids exist only in ESPN leagues, and real managers who bid this way did not win more. |
| 14 | Allowed with its small print (survival odds that came true). |
| 15 | Allowed: "built from more than 30,000 real drafts" (29,905 for the draft-position averages plus 3,000 to fit and calibrate the model, about 32,900 in all; the old model's 45,000 no longer applies) or "we collected nearly 100,000 real drafts to build and test it". Never "trained on" 98,473, 99,430 or 100,000 drafts. |
| 16, 17 | Held: auctions until the new bids are replayed, trades until the January test. |

## League types (24 Dec 2026)

From the league-types check (project files, quota-1224, league-types.md; made-up leagues
only). Safe today: "Works with superflex, tight end premium, custom lineups and unusual
scoring in your live draft"; "Snake and auction drafts, with budgets from $1 to $1,000";
"Reads your own league's scoring for lineups and waivers".

Held back until the issues are merged, in the store text, the front page, the guide and
ads: "built for dynasty and keeper leagues" (#1289), "playoff odds for every ESPN league"
(#1288), cheat sheets and tiers "for your exact league" (#1290, #1291), and best ball
(#1227). Never claim support for defensive players. The playoff-odds line in the store text
says "Sleeper leagues" until #1288 is merged. `public-claims.test.ts` bans the first three
phrasings.

## Three promises on the front page

Not results, so they need no test numbers, but each must stay true. A change that breaks
one changes the front page (`clients/src/dashboard/front/FrontPage.tsx`) and this table in
the same pull request.

| The page says | Kept by |
| --- | --- |
| "Free. No ads, no betting offers, no card." | Nothing in the app shows an ad or an offer or asks for payment details. The privacy page says nothing is used for advertising or given to advertisers; the terms say it is free of charge and not a betting service. |
| "If the connection drops, it reconnects by itself." | The page's channel (`clients/src/core/channel.ts`) and the extension's panel (`clients/src/extension/overlay.tsx`) keep trying through an outage, for at least 30 minutes, and then offer a button. The page doesn't mention going on by hand: `byHandOffer` in `clients/src/core/view.ts` leaves out auctions and drafts with keepers, so that is explained in the guide. |
| "A phone alert before kickoff, only when something needs a change. One switch covers up to ten leagues." | "Alert me for all my leagues" (`backend/src/ontheclock/alerts_push/all_leagues.py`), Sleeper and ESPN together, at most `MAX_LEAGUES` in `alerts_push/store.py`. So never say "every league". When alerts are sent: [ALERTS.md](ALERTS.md). |
| "No account needed. Your browser asks Sleeper, not us." ("See your own league first") | The box and its card (`clients/src/dashboard/front/Peek.tsx`, `peek-card.tsx`, `peek-read.ts`) ask only Sleeper's public API, from the visitor's browser; no request goes to our server (`clients/tests/peek.test.tsx` checks it). The card states the league's own numbers: place, record, the record against every team each week, points left on the bench by Sleeper's count, this week's score, and every team's schedule luck (head-to-head wins less the wins its scoring earned against the whole league, the same sum for each team). A shared link carries the username and league after the `#`, never sent to a server. It may not say what Handcuff would have scored, won or saved. Its last lines say what Handcuff is for, in the words of the cards below it. |

## Numbers on public pages

| Number | Where | Row |
| --- | --- | --- |
| Draft points per 17 weeks, on average over all seasons, with its range | Stats page headline, computed over every season in `scoreboard.json` | Draft |
| Teams better off, first place, playoff shares | Stats page tiles (titles show as a tile with the plain rates, never as the headline number) | Draft |
| Pick-prediction hit rates | Stats page | Who lasts |
| About 0.7 points a week, about 0.5 under ESPN's lineup spots | guide section 8, How sure line | Lineups |
| Trade analyzer named the winner 60% of the time | guide section 9 | Waivers, trades (no gain claimed) |
| "69% more championships" and its rates (14.3% v 8.5%) | Stats page hero tile, short forms in ads | Draft (marketing wording) |
| Highlight cards: computer picks called within five, auction price error, Sleeper picks at once | Stats page | Who lasts (the first), plain measurements (the other two; no claim of winning) |
| Advice speed (slowest turn, budget) | Stats page | Plain measurement of our own server; no claim about results |
| Guillotine chance to survive: the answer and the table (the server's own formula) | Guillotine calculator page | Plain measurement; a poor projection gives a poor answer, said on the page |
| Guillotine chances checked on 290 real 2025 leagues (docs/LINEUP.md, five groups) | Guillotine calculator page | Plain measurement; no claim about winning |
| Strategy verdicts and their points | Strategies page | Draft (compared with the advice, two seasons, "clearly" defined on the page) |

## Handcuffs page

`/app/handcuffs/`. The costs are against the pick our own advice made, not against an average
manager, and they are about drafting: never "don't own him".

| May be said | Where it is tested |
| --- | --- |
| "Usually not in the draft": taking the backup in the last six rounds cost 13.2 points a season (range 9.6 to 17.0) in 2025 and 4.6 (1.6 to 7.6) in 2026, 13 weeks; over these drafts, not season luck | [STRATEGIES.md](STRATEGIES.md), Draft handcuff |
| Picking him up late, a different question from drafting him: for top 4 seeds with a weak bench in weeks 11 to 14 of 2022 to 2025 Sleeper leagues, your own handcuff did about the same as your worst healthy bench player and worse than the best free agent; a backup who really takes over is worth more but is hard to know beforehand. Never "handcuffs are worthless", never a gain from guessing who takes over | the late-season handcuff test of 25 Dec 2026 (second look at the same leagues: tested, not proven) |
| 303 team seasons, 2015 to 2024, Week 1 starter by the depth chart: 68% missed at least one week, 30% four or more, 15% eight or more, 3.1 weeks on average | `backend/src/ontheclock/handcuffs/study.py` |
| With the starter out the backup scored 8.5 PPR points a week (5.6 when the starter played; the starter 13.6); 12 or more in 29% of those weeks, 20 or more in 10%, no touches in 23% | the same |
| 2022 Seattle: Rashaad Penny missed 11 weeks and Kenneth Walker scored 12 or more in 8 of them | the same |

## Stats page headline

The first line is the joint result over **all** seasons in
`backend/src/ontheclock/showcase/scoreboard.json`: the seat-weighted mean of the
seasons, scaled to 17 weeks (a 13-week season counts 13/17 of one), with the range printed as
large as the number. It is the range of the AVERAGE: one season alone can fall outside it,
even below zero, and the page says so (+79 [+11, +147] per 17 weeks, agreeing with the
scoreboard's +78 [+10, +146]). A single good season is never the headline; each season
shows below it as a smaller tile.
`clients/src/stats/pooled.ts` does the arithmetic.

## Words that never appear

`clients/tests/public-claims.test.ts` fails when public text (guide, privacy, terms and
the other pages, the store listing, the README, the scoreboard and strategies data)
contains: "guaranteed", "beats the experts", "win your league", "proven to win", except
the two wordings in Marketing wording. This file is the only place the phrases may be written.

## Guillotine bids in the guide (ruling 13 and the guide)

The guide may say: the bid rule exists for ESPN Knockout leagues with FAAB money; on made-up
leagues it won more titles than the usual moves; on replays of real 2025 Sleeper Chopped
leagues it won more titles than the early bids those managers really made; real managers
who bid this way did not win more; it is not shown to beat active managers. Ads and the
front page do not use guillotine titles (ruling 13).
