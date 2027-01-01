# The 2026 league test: waivers and trades

Waiver and trade advice has been tested on real leagues of one season, 2025, and that season
is used up. The 2026 leagues are the only clean second season before the 2027 draft. This is
the plan for them (issue #247), merged before any of them is crawled: five questions, a pass
line for each, one run.

## What one season can and can't show

Measured on 2025 first, because it decides everything else here. 300 tune leagues, 575 teams
with a usable season, replayed with the helper of 22 December 2026 (commit 8779a57). Every 2025
number in this plan is from that commit; the freeze (step 3) replaces them.

**More leagues don't help.** The same few hundred players decide every league of a season.
The spread (one standard deviation) of a waiver difference is the same with 600 leagues as
with 4,000:

| Difference, points a week (active managers) | 2025 | Spread, 600 leagues | 1,000 | 4,000 | If only leagues varied (1,000) |
|---|---|---|---|---|---|
| Helper minus no moves | +5.4 | 1.98 | 1.93 | 1.92 | 0.23 |
| Helper minus the real manager | -4.5 | 3.49 | 3.42 | 3.43 | 0.23 |
| Second look before Sunday | +1.0 | 0.52 | 0.51 | 0.48 | 0.06 |

**A sealed part is not an independent check.** Two parts of one season share about 99% of
their error on waivers and about 90% on trades. The two halves of these leagues gave -4.5 and
-4.4 for helper minus real manager, though the range on either is about 7 points each way.
Two things follow:

- Anyone who computes one of the answers below on the open 2026 leagues has seen the sealed
  answer too. So sealing leagues is not enough: before the run, **nobody compares anything on
  2026 leagues, open or sealed**. Nor does anybody look at a lineup, claim or trade of any
  2026 league before step 5, so that a late change to this plan can't be an informed one.
- 2025's last held-out waiver run would repeat the tune part's number, not check it. It is
  not worth waiting for: no decision should hang on it (this answers the question left open
  in issue #506).

## The split

By a hash of the league, in `backend/src/ontheclock/sealed.py`, set before the crawl:

| Part | Share | Use before the run | After the run |
|---|---|---|---|
| Open (the tune part) | 30% | Data checks only (step 5) | Anything |
| Sealed | 70% | Nothing | Read once by the run, then like any used season |

The parts of 2025 and 2026 have nothing to do with each other. A league that plays on gets a
new Sleeper id, so a 2025 tune league may well be sealed in 2026.

`read_seasons` leaves sealed 2026 leagues out and logs how many, so every backtest and script
that uses it is covered. `open_seal=True` reads them: for the one run, and for a copy that
must stay whole (`sleeper forget`). A script that unzips the crawl itself gets round this;
don't write one.

## What isn't clean

| Already seen | What it touches |
|---|---|
| The form estimate's weights were chosen on weekly results of 2025 and 2026 (to week 13) together | Every question. So the verdicts use weights fitted on 2025 only (below) |
| Made-up leagues on 2026 results (to week 13) were used for the claim floor (#506) and for whom to drop (PR 546) | Question 1 a little: it tests the helper with the floor #506 picks |
| Trade ideas were scored on 2026 rosters as drafted: +1.7 points a week | Question 2 is partly a repeat. New are the real mid-season rosters |
| The author (Claude Opus 5.6, knowledge to October 2026) may know the first weeks | The questions, not the replays, which use no model |

Never seen: any 2026 league's lineups, claims or trades, and results from week 14 on (one of
our own ESPN leagues apart). The chance-to-play model was fitted on 2020 to 2024.

**Every verdict uses the form weights fitted on 2025 only.** They were found on 15 December 2026
for the cross-check in docs/WAIVERS.md, and are fixed here:

| Position | Games the projection counts for | Weight per week of age | Real points' share | Projection times |
|---|---|---|---|---|
| QB | 1.5 | 0.8 | 0.25 | 1.1 |
| RB | 1.5 | 0.75 | 0 | 1.2 |
| WR | 3 | 0.85 | 0.75 | 1.0 |
| TE | 4 | 0.95 | 0 | 1.2 |

The run repeats all five questions with the weights the page uses and prints them beside the
verdicts. They can't turn a fail into a pass. If a question passes on the 2025-only weights and
misses its line on the page's own, it counts as passed and the page changes to the 2025-only
weights. Any other setting fitted on 2026 results by the freeze is handled the same way: its
version without 2026 decides, and if there is none, the setting is off in the run.

So a pass means "it held in a second season" for the weights as well. The shape of the estimate
was still chosen with 2026 in view, so it is not a blind test of that.

## Questions

In order of what a wrong answer costs in a redraft league. "Smallest effect" is what the run
would show four times in five, at 95%. "Chance to pass" assumes 2026 is like 2025, which
flatters it a little. All of it is as of 8779a57 and with the page's own weights; the freeze
writes the same columns for the version tested. The pass lines don't move with them.

| | Question | 2025 | Spread | Smallest effect | Chance to pass |
|---|---|---|---|---|---|
| 1 | Do the helper's moves beat making none? | +5.4 a week | 1.93 | 5.4 | 80% |
| 2 | Do the suggested trades help you? | +1.55 a week | 0.53 | 1.5 | 83% |
| 3 | Are shown trade points too big, and is 0.71 the right scale? (old yardstick: report card; 2022-2025 on `payoff`: 0.69 [0.30, 0.99] tune, 0.54 [0.06, 0.84] held-out, so far less sure; rerun at the freeze) | 0.65 | 0.08 | 0.23 from 1 | 94% (old) |
| 4 | Is the trade confidence honest? (old yardstick: report card, line 0.5; the line is now shuffled gap sizes, rerun at the freeze) | 0.93 | 0.14 | 0.38 above 0.5 | 89% (old) |
| 5 | Is a second look before Sunday worth it? | +1.0 a week | 0.50 | 1.4 | 50% |

**Rules for all.** Settings are the ones in the code at the freeze commit (step 3). Ranges are
95%, from 2,000 draws that resample leagues and, separately, players (for a trade, the best
player on each side). News is `reports`. Seats are drawn with seed 0. Only a range decides a
verdict. Where a mean is compared as well, it says so, and it can file an issue but change
nothing on the page. A question whose range
misses its line is "not shown", never "nearly". Each has about 1 chance in 40 of passing by
luck, so about 1 in 6 (seven questions) that at least one does. A question whose dummy
passes in the sealed run is void: it decides nothing, the page stays as it is, and the fault
is fixed before the question is asked again on another season (added 26 December 2026, see
"Changes before step 5").

### 1. Do the helper's moves beat making none?

- **Measure:** lineup points a week over the regular season, helper with the second look minus
  no moves. Active managers' seats, two a league.
- **Pass:** the range is above 0. The Waivers tab keeps ranking moves.
- **Fail:** the Waivers tab stops ranking moves and lists free agents by expected points.
- **Mean only:** the helper against the `simple` rule. In 2025 it was 1.8 a week ahead with a
  spread of 1.5, and one season only shows a gap of 4.2, so this can't decide anything. If the
  helper's mean is behind (about 1 chance in 8 if 2026 is like 2025), the tab stays as the
  range says and an issue is filed to compare the two on made-up leagues of several seasons.
- **Dummy:** the helper with each player's numbers swapped among the six nearest at his
  position. In 2025 (8779a57) it lost 2.1 a week to making no moves, so it fails, as it must.

### 2. Do the suggested trades help you?

- **Measure:** the first trade idea (PR 569), points a week over the regular-season weeks left,
  as its own backtest does: one team, before week 4, 6, 8 or 10.
- **Pass:** your range is above 0. The list stays. In a draw a row is weighed by its league's
  draw times the mean of its two players' draws (since 26 December 2026, #1867, see "Changes
  before step 5"); the range as it was printed before stands beside it and decides nothing.
- **Fail:** "Trades worth offering" comes off the page.
- **Mean only:** your gain against that of a random trade that looks as real (spread 0.67, so
  one season shows a gap of 1.9). If your mean is behind, the list stays as the range says and
  an issue is filed to find out what the choosing adds.
- **Dummy:** the same finder on swapped player values. In 2025's held-out part: +0.75
  [-0.52, +2.38], fails.

### 3. Are shown trade points too big?

- **Measure:** the slope of the real lineup gap between the two sides (real = `payoff`:
  lineups set by the estimate known before each week, see the change of 23 December below)
  on the gap forecast **before** any scaling. Redraft trades without draft picks, at least two weeks left. 1 means
  the points come true in full.
- **Pass:** the range is below 1, above 0 and includes the code's `SHOWN_SCALE` (0.71; 0.65
  was the first figure, #601 and the 23 December change below).
- **Fail:** if the range includes 1 but not `SHOWN_SCALE` (0.71), the scale is taken out. If it is
  below 1 and above 0 but misses `SHOWN_SCALE`, the scale becomes the average of the two
  seasons' slopes. Anything else that isn't a pass (it holds both 1 and `SHOWN_SCALE`, or
  reaches 0): "not shown in 2026", and the scale stays as it is.
- **Dummy:** forecasts shuffled between trades. Slope near 0, so the range misses `SHOWN_SCALE` (0.71).

### 4. Is the trade confidence honest?

- **Measure:** trades with a clear real winner (5 points or more, real = `payoff` as in
  question 3). Forecast: the lineup change alone, the number the page now shows. Fit one
  number: how much the shown formula's strength (0.1466, docs/TRADES.md) must be multiplied
  by to fit 2026 best. 1
  is honest, below 1 is too sure.
- **Pass:** the range includes 1 and the range of the multiplier less the mean multiplier of
  10 shuffles of the gap sizes (the same redraws) is above 0. The yardstick is shuffled gap
  sizes, not a fixed line: with the lineup change as forecast they score 0.60 to 0.66; the
  dummy has the average rate right and knows nothing about size.
- **Fail:** the page shows the average winner rate of both seasons instead of a rate per trade.
- Reported beside it: how often the favoured side won (2025: 61%).

### 5. Is a second look before Sunday worth it?

- **Measure:** as question 1, helper with the second look minus helper without.
- **Pass:** the range is above 0.
- **Pass means:** the page asks you to look again after Friday's injury reports. **Fail:** it
  doesn't, and nothing else changes.
- **Dummy:** none of its own; question 1's dummy uses the same second look.

### 6. Do player props set better lineups than Sleeper's number alone?

Added 23 December 2026, before any 2026 price file was opened (#715).

- **Measure:** lineup points a week, Sleeper's weekly number corrected by sportsbook player
  props (the frozen weights fitted on 2023 to 2025, not refitted) minus Sleeper's number
  alone, both set again before every kickoff. Every competitive manager's seat (the
  definition under "Changes before step 5") in every usable redraft league of the sealed part.
  Ranges resample leagues and, separately, players, counting what a player scores above his
  position's usual points.
- **Weeks:** 3 to 15. No free prices are known for week 1 and almost none for week 2, and weeks
  16 to 18 have been compared price against price.
- **Prices:** the free collections of 2026 found on 23 December (listed in the project's
  files), rows from The Odds API only. DraftKings, FanDuel, BetMGM and Caesars, as far as they
  are there, and the six markets the weights use. A decision reads, for each game, book and
  market, the last snapshot taken at least 30 minutes before it and before that game's kickoff
  that holds that book's market for the game at all, median over books (per book and market
  since 26 December 2026, see "Changes before step 5"; before, each game's last snapshot). A
  player a book left out of its last copy of a market is unpriced by that book. A row with no
  snapshot time is left out.
- **A game with no price** by then keeps Sleeper's number for all its players. A player of a
  priced game with no price, including one whose name can't be matched, gets the frozen rule's
  correction for an unpriced player.
- **Sleeper's number** is the one saved at kickoff. A later game's player it shows as 0, who
  was not yet known to be out, keeps his last number.
- **Pass:** the range is above 0 on 2026 alone, never pooled with earlier seasons. Props may
  then go into the lineup advice (#707). **Range ends below +0.3:** the lead is closed.
  Otherwise it is "not shown".
- **Dummy:** each correction goes to another player of the same position and near the same
  number.
- **It can't hold up questions 1 to 5.** It runs after their report is written, into its own
  file, and can be added later with the same command if its inputs aren't ready.
- **2025** (tune part, 9,604 seats; in-sample, because the weights were fitted on 2023 to
  2025, so 2026 is the first season they haven't seen). With all the quotes, weeks 1 to 17:
  +0.63 a week [+0.15, +1.14]. Cut down to what 2026 has (two books, one Sunday-morning
  snapshot, no touchdown market, so no Thursday or Saturday game priced), weeks 3 to 15:
  +0.42 [+0.02, +0.85], spread 0.21, a 50% chance to pass on a season like it (in-sample).
  That is above the 1 in 4 under which it would only have been reported.

## Reported only

These numbers are printed in the same run and change nothing by themselves, because one
season can't show them. Each has a better place to be settled.

| Question | 2025 | Smallest effect one season shows | Where it is settled |
|---|---|---|---|
| Does the helper beat active managers? | -4.5 a week | 9.5 | More seasons (#487). The "not proven" label comes off only if the range is above 0, which needs a lead of about 7 points |
| Lower claim floor (#506) | +1.3 | 3.5 to 5 | Made-up leagues on several seasons |
| Kicker and defense fix (#605) | 0.0 | 3.6 | Weekly results of 2020 to 2024 |
| Defense stream | +0.6 | 2.8 | 13 seasons of betting lines (docs/WAIVERS.md) |
| Whom to drop (PR 546) | +0.5 | 1.4 | It fixed an arbitrary choice and stays |
| Trade value against adding up points | +1.0 points of winner rate | 3.3 | #487; the blend stays |
| ESPN waiver package against today's ESPN advice (#795) | +0.80 on teams it was found on | 1.0 to 1.9 | Pooled with 2027, under a rule written before 2027 is read. It is closed and not built |

With #487's three older seasons the helper-against-managers spread would fall from 3.4 to
about 1.7, which shows a gap of about 5 points.

## How many leagues

| Questions | Sealed leagues used | Crawled leagues that takes |
|---|---|---|
| 1 and 5 | 1,000 usable, the first by hash, 2 seats each (600 give the same range) | about 1,500 |
| 2 | about 2,000 redraft leagues with a suggestion | about 3,600 |
| 3 and 4 | about 2,000 leagues with a redraft trade (64% of leagues have one) | about 4,500 |

So the crawl stops at **4,500 leagues**, not the 10,500 of 2025. At 2025's pace that is about
5 hours instead of 12. Doubling it would narrow question 3 and 4's ranges by about a seventh
and the others by less.

## Order of work

Each step waits for the one before it.

1. This plan and the seal are merged.
2. The run is built as one command and tried on 2025's tune leagues (#632), dummies included.
3. **Freeze**, by 12 January 2027: the commit goes into #247, with the SHA-256 of the 2026
   preseason projections. What is merged by then is what is tested (the floor of #506, the
   fix of #605, the scale of #601, the trade ideas). What isn't waits for another season. At that
   commit the run is repeated on 2025's tune leagues, and its output goes into #247 as the
   reference: 2025's result, spread, chance to pass and dummies for the same helper, with both
   sets of weights. 2026 is compared with that, not with the 2025 numbers in this plan. The
   2025-only weights were fitted on 2025, so their 2025 column flatters them. If a dummy passes
   here, its question is fixed before step 5.
4. From Tuesday 12 January, on the PC: first the weekly results of weeks 14 to 18 (#611),
   then the crawl, alone. The 2025 crawl died when other jobs filled the memory. By then week
   18 is over and most stat corrections are in. The job file is
   `c-seasons-2026.json`, in the project files under `/mnt/project-files/pc-jobs/waivers/`;
   `ontheclock jobs check` accepts it. If the crawl runs in several pieces (a cloud command
   lasts about 2 hours, the crawl about 5), every piece uses **one salt file and one
   folder**, one piece after another, and from the second piece on `--need-salt`: it stops if
   the salt file is missing instead of making a new one. A folder keeps `salt-check.txt` (a
   fingerprint of its salt, nothing more); a piece with another salt is refused before any
   call, since it would keep the same leagues twice under other names, and could put a sealed
   league in the open part. A folder made before the check existed only gets a warning.
5. **Data checks on the open part**, no comparison: our scoring matches Sleeper's points on at
   least 97% of QB, RB, WR, TE, K and DEF player-weeks (2025: 98.3%; each position is printed
   on its own line, and individual defensive players, with their share and number of leagues,
   outside the verdict), which week a waiver run comes before, weeks
   present, leagues by kind and size, and at least 1,900 sealed leagues with a redraft trade
   expected from the open part's share. If a check fails, the reader is fixed and the checks
   repeated. If leagues are short, the crawl goes on in the same folder.
5b. **A pass for errors** (`--smoke`, 2026 only, without `--open-seal`): every stage over the
   open part, in a temporary folder that is always deleted. It prints only, for each stage, how
   many leagues finished and failed and each error's type and place (file and line), never a
   message, a point, a comparison or a report; logs from the workers get the same treatment.
   Every stage is run to its end, and a stage that failed on more than 1% of its leagues says that the real run would have stopped there. It never reads a sealed league. After it, a fix may only stop a crash, rows of leagues that
   already worked must stay identical on 2025, and the new commit goes into #247.
6. **The run**, once, on the sealed part. The whole output goes into #247 whatever it says.
   Its pull request takes 2026 off the `ONE_LOOK_SEASONS` list and adds the results here.
7. An issue for each change a verdict calls for.

If the run crashes before it prints a verdict, it is fixed and repeated, and the report says
so. If a mistake is found after verdicts were seen, both reports are kept and the second is
marked "not blind".

A change to this plan before step 5 is a dated note at the bottom saying what was known then.
From step 5 on there are none.

## The command

`ontheclock backtest in-season` (`backend/src/ontheclock/backtest/in_season/`) is the whole run:
all five questions, the reported-only list and the dummies in one report.

```
ontheclock backtest in-season --season 2025 --seasons <2025 sleeper seasons> \
  --weekly-stats <folder of 2025-wNN.json and 2026-wNN.json> \
  --projections <2025 preseason projections> --nflverse <nflverse fetch folder> \
  --games <nflverse folder>/schedules/games.csv --out <new folder>
```

That is the dry run and the reference of step 3: the tune part only (about 4 hours with 3
workers on a 4-core machine, 23 December 2026). For 2026 give its leagues
and projections. Without `--open-seal` it runs the data checks of step 5 and nothing else. With `--smoke` (2026 only) it runs step 5b instead: every stage over the open part, printing only
how many leagues finished and failed and each error's type and place.
Step 6 adds:

```
  --open-seal --freeze <commit> \
  --rehearsal-seasons <2025 sleeper seasons> --rehearsal-projections <2025 projections>
```

It then refuses unless the code is at that commit with no local change and `--out` holds no
report. It checks every input (each row of the right season and kind) and runs 20 tune leagues
of 2025 through every stage before it reads anything sealed; it stops if a stage gets fewer
than 20 leagues or nothing out of them. Rows are saved league by league in `--out`. A run that
dies is started again with the same command and goes on, unless the code or an input file has
changed since.
Every input that is given is read and checked first, before the rehearsal and before any
sealed league is asked for (and in the data checks, which print one line for each: found, and
the weeks it covers; nothing is compared). Question 6's prices and question 7's weekly
numbers, lines and forecast stop the run if they can't be read, naming the file. The
nflverse injury and roster tables must reach week 17: `ontheclock nflverse fetch` keeps a
file that is already there, so one fetched in December can stop at week 15; the run then says
to fetch again with `--force`. Question 6 is guarded like question 7: if it fails, the run
prints "6. DID NOT RUN: ..." and goes on with question 7 and the reported-only rows (with
`--only-props` it still stops). A stage that has saved no row may be started again with other
files, and its manifest (`run-props.json`, `run-q7.json`, `run-sunday.json`, `run-espn.json`)
is replaced; with a saved row a changed file is still refused. Input files must not be
changed while a run is under way. No verdict is printed before all five are done. The job queue has no entry for
it, so it can't be opened by a queued job.

Question 6 is added to either run with four more, and writes `props.txt` after `report.txt`:

```
  --props <folder of the season's price quotes, *.csv> \
  --weekly-projections <folder of Sleeper's <season>-wNN.json projections> \
  --frozen-props <frozen-props.json> --props-weeks 3-15
```

With `--open-seal` add `--rehearsal-props <2025 price quotes>`. The quote files have the
columns season, week, event_id, bookmaker, market, player_id (gsis), line, over_odds,
under_odds, commence_time and snapshot_time. They are private and never committed. If they
are not ready for the one run, leave these out and add `--only-props` with them later, to the
same `--out`.

The quote file for 2026 is made from the collected prices with

```
ontheclock backtest props-quotes --season 2026 --events <folder> --tables <folder> \
  --nflverse <nflverse fetch folder> --games <nflverse folder>/schedules/games.csv \
  --out <private folder>/2026.csv
```

`--events` holds the API's own JSON, one game a file, named `<YYYYmmddTHHMMSSZ>_<event
id>.json` for when it was asked for. `--tables` holds CSV with one side of a price a row
(`event_id, commence_time, book, market, player_raw, side, line, price_american, fetched_at`,
and `team` if it has it). A price is given to the one player of that name on a team playing
that day (with two, the `team`, else the one at a skill position); the command prints every
name it couldn't place, and per week and market how many prices have both sides. A price
that isn't American odds, or a time without a zone, stops it.

Question 7 (under "Changes before step 5") is added the same way and writes `question7.txt`
after the others:

```
  --weekly-projections <folder of Sleeper's <season>-wNN.json projections> \
  --lines <betting lines, JSON> --forecast <verdict forecast, CSV> \
  --live-forecast <the same forecast with the page's weights, CSV>
```

* The lines come from `ontheclock backtest in-season-lines --nfldata <clone of
  nflverse/nfldata> --season 2026 --out <file>`: each week's copy of `games.csv` as it stood
  before the Wednesday look and before the Sunday look.
* The two forecasts hold the expert ranks' effect and are private. `panel_q7.py` builds the
  panel (`FORM=fit2025` for the verdict) and `forecast_q7.py` fits and writes the CSV
  (`player,week,ahead,app,new`), both in the project files under `swarm-1222/q7/`. The fit
  sorts its rows first, so it gives the same file every time, and the report prints the
  SHA-256 of the verdict forecast. The two scripts are pinned here:
  `panel_q7.py` `05e22f20d26e24156ed4b1d0be8983bf49c464333e351e995c0d78d4d30307e2` (changed
  23 December 2026, see "Changes before step 5"),
  `forecast_q7.py` `6941e56064496086283d00ef80eeb4d93da324ff0c1c7aa1cc3e5ff93a9ce990`.
* Add `--own-numbers` if the leak check hasn't called weeks 15 to 17 `time-safe` by the freeze.
* With `--open-seal` add `--rehearsal-lines <2025 lines>` and `--rehearsal-forecast <2025
  forecast, fitted without 2025>`. If its files are not ready for the one run, or its part
  fails, the other questions are unaffected: give the files with `--only-question-7` later, to
  the same `--out`.
* About 2 seconds a seat for each version replayed: several hours for 1,000 leagues with 3
  workers.

**Reported only, #731** (props choosing the Sunday pickup too). A run given question 6's files
and question 7's files together also writes `sunday-props.txt`: question 7's version with
props in pickup and lineup minus the same with props in the lineup only, over question 7's
leagues. It decides nothing and its failure stops nothing. A result below 0 closes #731.

**Reported only, #795** (the ESPN waiver package). A run given question 7's files also writes
`espn-package.txt`, last: the package (floor 2 and up to 4 moves, question 7's Wednesday forecast,
backup claims, a drop price of 4 points times the share of leagues that roster the player) minus
today's ESPN advice, and each of the two minus the manager's real roster, in question 7's leagues
that ESPN's stock league can be played on. It decides nothing and its failure stops nothing. First
the run counts every redraft league of the season (who holds whom when a week opens, who adds whom
in a week and between the looks); those counts, and no later number, give the shares and the
chances. With `--own-numbers` neither side reads Sleeper's number at the Sunday look. Give question
7's files later with the same `--out` to add it. At the freeze the module's commit goes into #247
with the SHA-256 of question 7's verdict forecast.

## Files

`/mnt/project-files/waivers/plan-2026/`: scripts, output and per-team rows behind every 2025
number above. Trades use the 2025 tune rows of the trade and trade idea studies.

## Changes before step 5

**23 December 2026, issue #849 (no 2026 league had been read; the test's owner agreed to all of
this the same day).**

* **Scoring check.** The 97% counts QB, RB, WR, TE, K and DEF only. On 2025 the old all-player
  check gave 91.3% (30 leagues) and 94.7% (130 leagues) on good data: the misses are leagues
  that start individual defensive players, whose points we don't match. On the six positions
  alone it is 98.3%. Each position is printed on its own line; individual defensive players are
  printed with their share and number of leagues, outside the verdict; a position under 90%
  prints "explain in #247 before the seal is opened".
* **A pass for errors** on the open part, `--smoke` (step 5b), described under "Order of work".
* **A league that raises an error in the sealed run** is saved as failed (league hash, type, code
  line) and left out of that stage for every version; no other league takes its place, and a
  restart doesn't try it again. The run stops when more than 1% of a stage's leagues failed,
  judged from the 200th league tried on and again at the stage's end; if it stops, no verdict has
  been printed or written. The number failed per stage stands above the verdicts (a line in the
  header of `report.txt`; in the other reports when there were any). Stuck workers, memory
  failures and missing files still stop the run at once. The same rule holds for the 2025
  reference run; in the rehearsal any failure stops it.
* After the pass for errors a fix may only stop a crash; rows of leagues that already worked must
  stay identical on 2025, and the new commit goes into #247.
* **After a stop in the sealed run** (agreed by the test's owner on 23 December): the fix may only
  stop a crash, rows of leagues that already worked must stay identical on 2025, and the new
  commit goes into #247. The run is repeated into a **new `--out`**, with `--repeat-of <the first
  --out>`; the first `--out` is kept and named in the report. `--repeat-of` refuses a folder that already holds the report of the question repeated, or whose season, seal or input hashes differ from this run's, so it can't be used for a second look at a finished result. The stop wrote no report, but the
  saved rows hold sealed results, so nobody opens or summarises the rows of the first `--out`:
  the fault is found from the error type and code line, and tried on 2025 or open 2026 leagues;
  if it only shows on a sealed league, that one league may be run to reproduce the crash,
  printing no points. The repeat uses the same leagues, seeds, inputs (same SHA-256s) and the
  same 1% rule. After it, a program compares the rows of every league that worked in both runs
  and prints only how many are the same and how many differ; if any differ, the report says so
  above the verdicts and the reason goes in #247. The first run's verdict is never worked out.
  Every stop of the first run is listed in the repeat's report with its stage, the number of
  failed leagues and the error types, however many there are. A stop in question 6 or 7 is
  repeated for that question alone (`--only-props` or `--only-question-7`), also into a new
  `--out` if the code changed; questions 1 to 5 are not run again and their report stands as
  printed (a stop in question 6 or 7 does not touch them).
* Question 7's forecast: `panel_q7.py` now has the SHA-256
  `05e22f20d26e24156ed4b1d0be8983bf49c464333e351e995c0d78d4d30307e2` (the old one,
  `fcd4a4f4a1674436739a67cacc8378ba2d79a8716b41cce88e50fa22db4083e9`, is out of the pinned list).
  It reads 2026's ranks, fits 2026's rank curve on 2020 to 2025 only, stops when 2026 lacks ranks
  in any week 2 to 17, and doesn't print 2026's mean result. The private builder had dropped every
  rank after 15 January 2026 without a word, so question 7's forecast had no expert ranks for
  2026. All rows of 2020 to 2025 came out the same as before.
* Known and left alone: Sleeper's own points in the saved results of 2024 and 2025 are 1 too low
  for a defense that allowed 14 to 20 points (148 of 149 such games in 2024, 128 of 129 in 2025,
  none of 87 in 2026). 2025's reference carries it, alike in every version.

**23 December 2026, issue #758 (PR 786), made after reading only 2022 to 2025 results (the
held-out rows of the trade study included) and before any 2026 league was crawled or compared.**

* The trade page's number is now the lineup change alone (it was lineup change + 0.25 x the
  players' points), and trades are judged by `payoff` (`trades/payoff.py`: each week both
  rosters start the lineup the estimate known before that week would set, real points, open
  seats filled from the wire) instead of the report card's hindsight lineups, which read
  about 2 points a week too hard on the side giving more players (docs/TRADES.md, "Honest
  points in uneven trades").
* Question 3 takes its "real" from `payoff` (`SideCheck.real`). Pass: the range is below 1,
  **above 0** (a slope of nothing must not pass) and includes the code's `SHOWN_SCALE` (0.71),
  not the 0.65 written above. The fail lines changed because the new yardstick's range is
  wider (it can hold both 1 and 0.71); decided on 2022 to 2025 rows, before any 2026 league was
  read. On 2022 to 2025 rows the slope is 0.69 [0.30, 0.99] (2025
  tune) and 0.54 [0.06, 0.84] (held-out).
* Question 4 takes its forecast from the lineup change. Shuffled gap sizes now score 0.60 to
  0.66, not 0.49, so "above 0.5" no longer rules out knowing nothing. Pass: the range of the
  multiplier includes 1 **and** the range of (multiplier less the mean multiplier of 10
  shuffled gap-size draws, same redraws) is above 0. Fail: as before. On 2025 that
  difference is +0.70 [+0.20, +1.16] (tune) and +0.59 [+0.28, +0.88] (held-out).
* The odd-scoring rule (a team averaging over 300 points a week before the playoffs leaves
  its league out) now applies to questions 3 and 4 as well (`odd` in each saved trade row);
  one 2025 league with 2 trades moved the held-out slope from 0.54 to 0.65.
* Reported only: the old report card's hindsight `real` is saved as `card` and printed as the
  winner rate of the page's number judged by it; `trade value minus adding up points` and the
  all-trades rate use the lineup change.
* The finder (question 2) still chooses by the old blend.

**23 December 2026 (no 2026 league had been read): defenses in leagues that pay return yards.** Sleeper projects about four times the punt return yards a defense really gets. Its number is punt and kick returns added together. A projected weekly defense row is now paid its own `pr_yd` (the punt part), or 15.2 without one (mean of 2020 to 2024), and `pr_yd`, a player's key, is taken off the row, so a league paying `pr_yd` (players only) reads a changed defense number too. In the saved 2025 leagues with a DEF slot, 251 of 6,275 pay `def_pr_yd`, 246 pay `pr_yd` and 104 pay both: about 2% to 4% of leagues. All versions compared in the test read the same corrected number, and results are scored as before. The season averages of 2026 (11 to 18 real yards a game) had been seen, but didn't set the size.

**22 December 2026, when the command was built (no 2026 league had been crawled).**

* "News is `reports`" holds for questions 1 and 5. The trade questions (2 to 4) are replayed on
  results news, as they always were measured: the trade replays have no injury reports.
* A league where a real manager averaged over 300 points a week is left out of questions 1
  and 5: odd scoring there would outweigh hundreds of leagues (4 of the 300 sizing leagues).
* "The first by hash" counts usable leagues (not best ball), and each league draws its two
  seats from its own seed made from seed 0 and its hash.
* "Best player on each side" is the one expected to score most, as known at the trade.
* Issue #601 is merged: question 3 asks about the code's own scale, `SHOWN_SCALE` (0.71),
  and not the 0.65 written above. The slope is still taken on the unscaled gap.
* Issues #506 and #605 are merged (claim floor 6, kicker and defense correction). The
  reported-only list compares the floor with the old 10 and the correction with none (in the
  claims only).
* Added to the reported-only list: questions 1 and 5's seats (the 2 sampled a league) whose
  manager is competitive by `backtest/whole_attention.py` as of commit d25a7df, `COMPETITIVE`:
  over weeks 1 to 11 (moves scaled if the regular season is shorter), 0 dead starts (a starting
  slot empty, or filled by a player on a bye, on a reserve list, or Out or Doubtful), a waiver
  claim (won or lost), add or drop in at least 9 weeks, and a kicker or defense drafted only in
  the last 4 rounds (a team that drafted neither doesn't count). Helper minus their own moves
  and helper minus no moves, weights fitted on 2025.
  * Bias: they are picked by what they did in weeks that are also scored, and "no dead starts"
    picks seats whose own lineups went well, so helper minus their own moves leans against the
    helper. The mean over weeks 12 on, which has no such overlap, is printed too.
  * It changes no question and no pass line, and can't take the "not proven" label off: only
    the active managers' range in the table above can.
  * The number of seats and the smallest effect are printed. In #247, 2025's result and
    smallest effect from the reference run at the freeze go beside them: the group is smaller
    than the active managers, where one season only shows gaps of 9.5 points a week.

**23 December 2026, question 6 added (no 2026 price file had been opened).** Only the names
of the price files and the collectors' code had been read. With six questions that can each
pass by luck about 1 time in 40, the chance that at least one does is about 1 in 7. The loader
that turns the collections into the command's CSV is written before the freeze and changes
none of the rules above.

**23 December 2026, a game in both collections (no price file had been opened).** When the
API's own JSON has a game's prices from at least 30 minutes before its kickoff, the game is
read from the JSON alone and its table rows are left out. Otherwise a later, thinner table
would stand in for the fuller copy, since a decision reads only a game's last moment. The cost,
accepted: a midweek JSON copy is read instead of a fresher Sunday table. The command that makes
the quote file prints how many games that happens to.

**26 December 2026, issue #1838: question 6 reads the last copy per game, book and market (no
2026 price file had been opened, no 2026 league read).** Before, a decision read only each
game's last copy. A last copy thinner than an earlier one (a collection cut short, or one that
asked for fewer books or markets) then made every player it lacks "unpriced in a priced game",
with the frozen rule's markdown, although an earlier copy priced him. Found by a planted case
on 2025 tune leagues (300 leagues, 1,061 competitive seats, weeks 3 to 15, all quotes): one
more copy holding pass yards only, two hours before each kickoff of weeks 4, 8 and 12, took
props minus Sleeper from +0.66 [+0.12, +1.25] to +0.54 [-0.00, +1.16], so a pass became "not shown".
With the change the planted file gives rows identical, byte for byte, to the file without
the planted copies. What the change did to 2025's own
number, known when it was made: 2025's copies are not all whole. In 23 of the 192 games of
weeks 3 to 15 the last copy before kickoff lacks a book's markets that an earlier copy held
(BetMGM in 21 of them; 11 of the games are in week 11), and those are now read from that
book's earlier copy, at the median 6 hours older, at most 71. On the same 300 leagues that
changed the rows of 158 leagues in the three arms that read prices (the Sleeper arms and the
managers' own lineups are byte for byte the same) and moved props minus Sleeper from +0.66
[+0.12, +1.25] to +0.65 [+0.09, +1.26]; the change itself is -0.01 [-0.06, +0.03], so it is
not in the rule's favour. `backtest props-quotes` now prints, for each week, in how many games
the last copy lacks a book's market that an earlier one held, and how many book and market
pairs: counts only. The rule above for a game in both collections stays as it is.

**26 December 2026, issue #1839: a passing dummy makes its question void (no 2026 league had
been read).** Question 7 already said so; questions 1 to 4 and 6 printed "PASS" and what the
pass calls for, with "this question's test is broken" only on the dummy's line, and the rules
only covered a dummy that passes in the 2025 reference run. Now their verdict line is
"VERDICT: VOID. The dummy passed, so this question's test is broken and decides nothing.",
nothing it would call for is printed, and the rule stands under "Rules for all". Question 5 has
no dummy of its own and says so under its lines; question 1's dummy uses the same second look.
No saved row changes. Known then: on 2025 tune leagues every dummy fails.

**26 December 2026, issue #1840: a plain "+1" passes question 6, and the code was left as it is
(no 2026 price file had been opened, no 2026 league read).** A known answer the yardstick gets
wrong, found by a planted arm on 2025 tune leagues (300 leagues, 1,061 competitive seats,
weeks 3 to 15): Sleeper's number plus 1 point for every player scores +0.10 [+0.07, +0.15]
against Sleeper's number, where a plain shift should score 0. The cause is the kept last
number (question 6, "Sleeper's number"): the arms that correct numbers never correct a kept
one, so an arm that lifts everybody else benches that player a little more often, and he
mostly scores nothing. The frozen rule does not gain from this. Correcting the kept number
like any other would move props minus Sleeper on those seats from +0.66 to +0.72 (+0.06
[+0.02, +0.10]), and the "+1" arm to -0.01 [-0.06, +0.04]. Because that fix would raise the
rule's own 2025 number days before the freeze, it was not made: the kept number stays
uncorrected in the one run, which on 2025 leaned against the lead by that +0.06.

**23 December 2026 (no 2026 league had been crawled): ranges of the waiver questions corrected.**

* The ranges of questions 1 and 5, their dummies and the reported-only waiver rows were about two
  to three times too wide. A player drawn out of a resample counted as 0 points, though somebody
  else would have started for him. Now each start counts as what it scored above an average start
  at that position in that league, and the average start itself isn't resampled, as in
  `backtest/whole_report.py`. The means don't change.
* On the 300 sizing leagues of 2025, active managers (floor 10, commit 8779a57):

  | Points a week | Result | Spread before | Spread now | Smallest effect now |
  |---|---|---|---|---|
  | Helper minus no moves | +5.4 | 2.1 | 0.9 | 2.6 |
  | Second look | +1.0 | 0.6 | 0.4 | 1.1 |
  | Helper minus the real manager | -4.5 | 3.6 | 1.2 | 3.4 |
  | Dummy minus no moves | -2.1 | 2.7 | 2.2 | fails as before |

  Checked by drawing player seasons with a known spread on the same lineups: true 0.69 and 1.06,
  the old way 1.99 and 3.30, this way 0.66 and 1.10.
* No pass line moves. This makes questions 1 and 5 easier to pass, and it was changed before any
  2026 league was read.
* So this plan was wrong to say that one season can't show helper minus the real manager unless
  the gap is about 9.5 points: about 3.4 is enough. It stays reported only. The "not proven" label
  still comes off only if its range is above 0, which now takes a lead of about 2.4.
* More leagues still don't help much: with 1,000, most of the spread is the players'.
* Questions 2 to 4 are unchanged: they average a difference per trade, which has no such fault.

**23 December 2026 (no 2026 league had been crawled), issue #834: a small lean in the replay.** The replay leaves players the real manager added between Wednesday and Sunday open to our side. On the explored leagues of 2022 to 2025 that is worth about 0.15 a week to question 7's first step (at most 0.3) and about 0.05 to the second. The replay stays as it is, and the lines move instead: the first step passes only if its range is above +0.3, the second only above +0.1, and an issue about the real manager is filed only if that range is above +0.3. All were 0 before.

**26 December 2026, issue #1868: question 7's lines moved up again (no 2026 league, result or
price file had been opened). Every change makes a pass harder, none easier.** The lean of #834
was measured again, on the test's own replay. 2025 tune leagues, 1,211 competitive seats in 300
leagues, the forecast fitted without 2025, points a week. "Fair pool": a player the manager
added between Wednesday and Sunday is gone at our Sunday look with the chance that busy leagues
of that size had added him by then. "Closed": he is never open to us.

| | as the test runs | fair pool | closed | lean, test minus fair | lean, test minus closed |
|---|---|---|---|---|---|
| First step | +4.26 [+3.00, +5.63] | +3.96 | +3.79 | +0.30 [+0.10, +0.53] | +0.47 [+0.21, +0.76] |
| Second step | +1.69 [+0.77, +2.66] | +1.58 | +1.54 | +0.12 [-0.06, +0.30] | +0.15 [-0.07, +0.39] |

On older tune leagues (inputs rebuilt quickly and not vouched for, so only the paired leans):
first step 2022 +0.16, 2023 +0.14, 2024 +0.06; second step +0.12, +0.09, -0.09. The four
seasons average 0.16 and 0.06, as the note of 23 December says. But one season's lean is known
only to about 0.2 either way, 2025's sits on the old first line and above the old second, and
"at most 0.3" was wrong (closed cost 0.47 in 2025). So the first step now passes only above
+0.5 (was +0.3), the second only above +0.2 (was +0.1), and an issue about the real manager is
filed only above +0.5 (was +0.3). The replay is unchanged and no saved row changes.

**26 December 2026, issue #1867: question 2's range corrected (no 2026 league, result or price
file had been opened). This makes question 2 easier to pass.** Its range was about twice as
wide as the luck it stands for. A draw weighed a row by its league's draw times the draw of
the player given times the draw of the player got; with about one idea a league and nearly
every pair of players its own, the same one-off luck was counted three times. Checked on 2025
tune leagues (831 first ideas in 1,031 leagues) with 200 made-up seasons on the real ideas
(each idea's gain is a planted gain plus player luck shared by every league that holds him):
the value really moved by 0.35 from season to season, the test printed a spread of 0.67, and
its range held the planted gain in 200 of 200 seasons; a planted +1.5 a week (2025 measured
+1.56) passed in only 69%. A row is now weighed by its league's draw times the mean of its two
players' draws: printed spread 1.05 times the real one, the range holds the truth in 95.5%,
a planted 0 passes in 4 of 200 and a planted +1.5 in 197. The worthless versions still fail
under it on 2025: the dummy +0.15 [-0.52, +0.85], a random look-alike trade +0.19 [-0.53,
+0.86]. On 2025 tune rows the first idea reads +1.56 [+0.91, +2.24] (before [+0.35, +2.90]).
The pass line stays at 0, no saved row changes, and questions 3 and 4 keep the product (real
trades come about four a league with the same stars again and again; their printed spread was
1.07 and 1.15 times the real one). The report prints the range as it was before beside the
new one, for the first idea and for the dummy, labelled and deciding nothing. Question 2's
2025 columns in the table above (spread, smallest effect, chance to pass) are replaced at the
freeze. The test owner's stand-in (the project's coordinator) agreed to both changes on 26
December 2026.

**23 December 2026 (no 2026 league had been crawled): question 7 added.** Known then: the version
had passed on 2,605 teams of 2022 to 2025 (+3.24 [+2.49, +4.09]), and nobody had scored it on 2026.

### 7. Does the new waiver version beat advice read only on Wednesday?

Questions 1 and 5 test the helper as every page but Caleb's Sleeper leagues uses it: a floor of 6
points, up to 2 moves. What they decide applies to those pages only. This one tests the version
his Sleeper leagues use (issues #719, #723, #724): moves on Wednesday and again on Sunday at noon
Eastern, a floor of 2, up to 4 moves a look, and the Wednesday forecast.

* **Measure:** points a week over the regular season, the version (`SUN+both`) minus the floor of 6
  read on Wednesday only (`WED`), by the frozen code in `swarm-1222/waiver-why/` in the project
  files. Seats: every competitive manager (`backtest/whole_attention.py`, `COMPETITIVE`) in the
  first 1,000 sealed leagues by hash that the frozen code can replay. Range: 95%, leagues and
  players resampled, each start above an average start at the position, as above.
* **Pass:** the range is above +0.5 (`FIRST_STEP_ABOVE`; the replay's lean, #834, was worth 0.30 to it on 2025; it was +0.3 until 26 December 2026, #1868). The docs may then say that the whole version held in a season it
  wasn't built on. That says nothing about ESPN leagues, one part of it alone, or managers.
* **Miss:** "not shown in 2026", and the word "confirmed" comes out of the docs and the page. The
  version stays on until 2027's check (#646), unless the top of the range is below +1.6, half of
  what it showed before. Then those leagues go back to the floor of 6, 2 moves and no forecast.
* **Second step, read only after a pass:** the version minus the plain Sunday look (`SUN`), same
  range. Above +0.2 (`SECOND_STEP_ABOVE`, +0.1 until 26 December 2026, #1868): the lower floor and the forecast together held. The
  forecast alone is not judged: the lower floor and the four moves can pass this step without
  it (26 December 2026, #1845, under "How the results are judged"). Otherwise that is "not shown" and
  nothing changes.
* **Reported beside it, deciding nothing:** the version minus the real manager, minus `SUN` if the
  first step missed, minus no moves, without any Sleeper number, and the version minus the same
  without the forecast (its floor, moves and Sunday look on Wednesday's plain numbers; added 26
  December 2026, #1845), which is the forecast's own share. The first can't take "not
  proven" off. If its whole range is above +0.5 (`REAL_MANAGER_ABOVE`, +0.3 until 26 December 2026), an issue is filed.
* **Dummy:** the version with each player's numbers swapped among the six nearest at his position.
  It must not pass.
* **Size:** from the 2022 to 2025 range, one season's spread is about 0.8 for the first step
  (smallest effect 2.3; chance to pass 98% at the average of the four seasons, about 77% at the
  weakest) and about 0.7 for the second (1.9; 46%). Against the manager it is about 1.1 (3.0).
  The freeze replaces these.

**What it may use.** The forecast was fitted on 2020 to 2025 only, and its settings were chosen on
2020 and 2021. The floor was chosen on 2022 to 2025. One input isn't clean: the app's own number,
which the forecast corrects, uses the form weights that have seen 2026 to week 13. So:

* The verdict uses the 2025-only form weights in every arm, and a forecast fitted again on 2020 to
  2025 with those weights in its inputs, same code and settings. Its SHA-256 goes into #247 at the
  freeze. The live forecast with the page's weights is printed beside it and decides nothing.
* Sleeper's stored weekly numbers for 2026 may have been changed after the games. If
  `ontheclock sleeper leak-check` (docs/CAPTURES.md) hasn't called weeks 15 to 17 `time-safe` by the
  freeze, the first step uses the version without any
  Sleeper number (2022 to 2025: +2.43), and the second step is only reported.
* Betting lines are each week's last copy before Wednesday 07:00 UTC, from the public history of
  nflverse's `games.csv`; expert ranks are dated copies. Both built by the frozen rules.
* Before the freeze these inputs are built and checked for gaps, but no 2026 forecast is compared
  with results and no 2026 league is read.

**It can't hold up questions 1 to 5.** Like question 6 it is a part of its own: if its inputs
aren't ready or it fails, the others go ahead and it runs once later, under this same rule.

**How the results are judged.** With seven questions, the chance that at least one passes by luck
is about 1 in 6 (it was 1 in 8 with five). The second step adds nothing to that, because it is read
only after a pass. No question's range is widened for it: each decides its own thing on the page.

**26 December 2026, issue #1845: the second step does not judge the forecast alone (no 2026
league had been read; no pass line moved).** Its pass text said "the lower floor and the
forecast held too". Planted forecasts on 2025 tune leagues (767 competitive seats, the forecast
fitted without 2025) showed that the step can't tell whether the forecast held. Minus the plain
Sunday look, points a week: the version +1.68 [+0.71, +2.60]; the version with no forecast at
all (floor 2 and 4 moves only) +1.00 [+0.27, +1.73], which passes; the version with the
forecast's corrections dealt among like players +0.86 [-0.16, +1.88]. The forecast's own share
on those seats, the version minus the same without the forecast, was +0.68 [+0.08, +1.32], and
nothing in the report measured it. So the pass text is now "the lower floor and the forecast
together held (the forecast alone is not judged)", and one more arm is replayed and printed
beside the others whatever the verdict, deciding nothing: "the version minus the same without
the forecast". The verdict's arms, lines and logic are unchanged, and no action hangs on the
second step. The ranges count each start above an average start at the position over every
arm of the report, so the new arm is left out of every line but its own: on 60 of the 2025
tune leagues (208 competitive seats) the saved points, starts and moves of every other arm
were byte for byte the same with it, and every other line of the report too (without that
care the second step's range had moved from [+0.33, +2.59] to [+0.31, +2.59]). There the new
line read +0.62 [-0.18, +1.42].

**23 December 2026 (no 2026 league had been crawled): a reported-only row for an ESPN waiver version.**

* The row compares one waiver version under ESPN's stock rules (floor 2 with 4 moves, question 7's
  Wednesday forecast, backup claims, and a drop price of 4 points times the share of leagues that
  roster the player) with today's ESPN advice, and each of the two with competitive managers' real
  rosters.
* Known then: the version was found after about 12 rows (+0.88 points a week [+0.19, +1.59]), then
  missed its one check on teams it was not found on (+0.65 [-0.04, +1.43]). It is closed and not
  built. Against managers it was level: +0.17 [-0.94, +1.22] with the replay's final rules, which
  include the teams it was found on. The two gains over today's advice were measured before two pool
  rules were made stricter on the same day; that moves them little (+0.88 to +0.80 [+0.15, +1.53] on
  the 1,525 teams in leagues with a kicker and a defense).
* One season is not expected to settle it. From 2022 to 2025, one season's spread is about 0.4 to 0.7
  for the version minus today's advice (smallest effect 1.0 to 1.9) and about 0.7 to 1.5 against
  managers' rosters (2.0 to 4.2).
* It decides nothing. No 2026 result builds or reopens the version by itself. It counts only pooled
  with 2027, under a rule written before 2027 is read.

**How the replay is built** (`backtest/in_season/version/espn_replay.py`, `espn_package.py`). Leagues:
those of question 7's with one quarterback and no superflex, 10 or 12 teams and 13 to 17 draft
rounds, played with ESPN's standard scoring, the lineup QB, RB, RB, WR, WR, TE, FLEX, K, DEF with 7
bench and 1 IR, no bids and one-day waivers that clear at 4 AM Eastern. A player whose game has
started can't be dropped, by the helper or the defense stream. A claim is lost only to a rival who
stands ahead of us (worst record first, points as the tie-break); after a claim of ours went through
in a week we are last for the rest of it.

* Rule A: the manager's completed trades happen on both sides at their minute, if we still hold
  everyone he gave; otherwise the trade is skipped.
* Rule B: a player the manager picked up in an earlier week may still be in the pool. For each week
  since he is taken by someone with the chance that busy leagues of the same size (drafts under 150
  picks, 150 to 169, 170 or more; all sizes together when fewer than 15 leagues) where he was free
  added him that week (a hash draw, the same in every arm). Busy: moves per team at or above the
  season's median.
* Rule C: a player the manager added between the Wednesday and the Sunday look is taken out of our
  Sunday pool with the chance that busy leagues of that size where he was free on Wednesday noon had
  added him by Sunday noon.
* The chances of B and C see later adds, so they shape the pool only and never reach the advice. The
  share of leagues that roster a player is counted for each week from the leagues holding him when
  the week opened (240 minutes after the last kickoff of the week before; week 1: after the draft).
* Rows, points a week, competitive seats: the package minus today's advice; each minus the
  manager's real roster played with our lineup rule, only in leagues with a kicker and a defense;
  and the dummy (the package with the shares dealt among the same week's players) minus today's
  advice, then the package minus the dummy. The dummy is not a zero check: it keeps the floor of
  2, the new forecast and the backup claims, so it does about as well as the package when only
  those matter (over 2022 to 2025 it did, +1.3 against about +1.2). The package minus the dummy
  is what the real shares add. The report prints seats, leagues, the spread and the smallest
  effect one season can show. Means here weigh every team equally; the research figures in #795
  weigh seasons equally, which is why +0.70 against the manager's roster stands where #795 has
  +0.37.
