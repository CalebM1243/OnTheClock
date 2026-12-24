# Backtesting the pick advice

The question: **does a team drafted by following our advice do better than one drafted
by taking the best player available by ADP?** The backtest answers it on real drafts of
past seasons, scored on what the players really did.

Code: `backend/src/ontheclock/backtest/`. Command: `ontheclock backtest run` (and
`ontheclock backtest adp-check`, below). The draft rewind page replays one person's own
draft the same way, for one seat (docs/REWIND.md).

## How it works

1. **Drafts.** Finished Sleeper drafts from the crawl corpus. Only drafts that can be
   replayed faithfully are used: complete snake or linear drafts of real redraft
   leagues (mocks only with `--include-mocks`), with no kept players, no traded picks
   and no defensive-player slots, inside the weeks asked for. With `--models`, also
   only boards the pick model was fitted on (league size, rounds). The report counts
   every draft left out, by reason.
2. **Seats.** A few board columns per draft (`--seats`, chosen at random with a fixed
   seed, the same for every strategy).
3. **Replay.** For each strategy the draft is replayed with the strategy making the
   seat's picks. Every other team takes the player it really took; when the seat
   already has him, the team takes the best player of the same position still on the
   board by ADP (any position if none is left). The report counts these stand-ins.
   The players the seat's real manager took leave the board at the pick he took them,
   whether or not the strategy took them (see "Making it fair").
4. **Score.** With weekly stats (`--weekly-stats`, the fair way), the seat's team
   scores, every week from 1 to 17, the points of the best lineup it could field that
   week, summed ("best ball"): a starter who is hurt or on bye scores nothing and his
   backup plays, so depth counts. Lineups are found exactly (flex slots included), in
   the draft's own reception scoring. Without weekly stats the same is done once on
   season totals (cruder). The seat is **placed against the league's real other
   teams**, as they really drafted, scored the same way.
   Best ball knows each week's scores when it sets the lineup, which favours rosters
   with many swingy players. `--lineups projected` removes that hindsight: each week
   the lineup is set by **preseason projected points** among the team's players who
   played that week, and the team scores what those starters actually scored (no
   waivers, no knowledge of the week's result). `--lineups wire` adds a stand-in for
   the waiver wire: a starting slot no rostered player who played can fill (a bye, an
   injury, a kicker never drafted) goes to the best undrafted player of that position
   by preseason projection who played that week. Every team may pick up the same
   player (no waiver order), and a free agent never replaces a rostered player who
   played. Without it, a replay punishes a team that drafts no backup kicker or
   defence, though a real league covers those byes from the wire. Compare the
   scorings before trusting a difference that only one of them shows.
   `--lineups replay` is a second score whose lineups follow the season
   ([below](#the-season-replay-score)).
5. **Compare.** Strategies are compared seat by seat (same draft, same seat, same
   opponents), with two 95% ranges on the mean difference (below), the share of
   seats where one beat the other, and the mean change in league place. Results are
   also split by scoring format and by draft slot (early, middle, late third).
6. **Play the season head to head.** With weekly stats, every team's points in every
   week (the same lineups as above) are turned into a fantasy season
   (`backtest/season.py`). The corpus keeps no schedule and no playoff settings, so:
   - **weekly win rate** is all-play: the share of the league's other teams the seat
     outscored each regular-season week (a tie is half);
   - the season is played over `--schedules` (default 400) random round-robin
     schedules, the same ones for every strategy of a draft; teams are seeded by
     wins, then points scored;
   - the last 3 weeks of data are the playoffs: 6 teams in leagues of 10 or more
     (seeds 1 and 2 rest a week; 4 plays 5 and 3 plays 6, then 1 meets the 4-5
     winner and 2 the 3-6 winner, Sleeper's fixed bracket), else 4 (1 plays 4, 2
     plays 3), then the final; a tied game goes to the higher seed;
   - **playoffs** and **title** are the shares of schedules in which the seat made
     the playoffs and won the title. Leagues of 4 teams or fewer get none.
     With 17 weeks that is a 14-week regular season; a season still being played is
     compressed (13 weeks: 10 + 3). The report shows the means per strategy and the
     seat-by-seat differences with 95% intervals.

### Two ranges: these drafts, any season

- **These drafts** (`low`, `high`): a bootstrap that resamples **whole drafts**, since
  the seats of one draft share its other teams. It says how much the mean depends on
  which drafts were replayed. The head-to-head numbers use the same resampling.
- **Any season** (`season_low`, `season_high`): every draft of a season is scored on
  the same player results, so which players happened to break out moves all of them
  together, and no number of drafts averages that out. `--season-worlds` (default 100,
  up to 500, 0 to leave it out) makes that many other seasons: within a position,
  players are sorted by projection, cut into blocks of 6 at a random offset, and each
  takes the whole season (points and weeks played) of another player of his block.
  The rosters, already drafted, are scored again with the same lineup rule and the same
  taken players; nothing is redrafted. `season_luck` is the standard deviation of the
  mean gain over those worlds, and the range is the mean gain plus or minus 1.96 times
  the root of `season_luck` squared plus the draft bootstrap's variance. A world
  is one deal of results for the whole season, made from standard PPR projections and
  applied by player id to every draft, scoring and strategy, and depends only on the
  seed and its number. It assumes that players
  projected about the same could have had each other's season. It needs weekly stats
  and lineups other than `best` (best ball has no projections to go by).
  100 worlds cost about a second a draft of two seats on one core: about 17% more on a
  run with pick odds, and nearly double on a run without them, which is otherwise fast.

With the default 100 worlds, `season_luck` is itself only good to about 7% (one
standard error), so another seed moves the any-season range by that much. Use 500 for a
number that will be published. The head-to-head numbers (weekly wins, playoffs, title)
have only the these-drafts range: they have no any-season range, so they leave season
luck out.

The tune, test and sealed parts hold different drafts of the **same season**, so they
share its luck: holding a part out does not guard against it.

### The season replay score

`wire` sets every lineup from preseason projections all season, so a bench player who
breaks out never starts over a healthy starter, and late picks are paid too much.
`--lineups replay` updates each week:

- A player's expected points before a week are
  `(k x preseason projection per game + points so far) / (k + games so far)`, from
  **earlier weeks only**, with `k` = 10 for a QB, 4 RB, 6 WR, 8 TE and 8 for others. The
  projection per game is the season projection over 17.
- The best lineup by those estimates starts, among the players who played that week.
- Two readings are averaged. In one (weight 0.55) a free agent fills only a slot nobody
  on the roster can; in the other (0.45) he also replaces a weaker starter. Free agents
  are the players who were not taken in the real draft and are not on the roster scored,
  including ones nobody projected once they have scored. On equal estimates the rostered
  player starts.

`wire` stays the default and the headline. **Report both, and explain a change that gains
on only one.**

Checked on 14,770 real 2025 teams (1,321 tune-part leagues, weeks 1-14), each score seeing
only the drafted rosters and compared, within each league, with the points those teams
really scored:

| Score    | Correlation with real points | What a credited point was really worth, rounds 1-8 / 9+ |
| -------- | ---------------------------- | ------------------------------------------------------- |
| `wire`   | 0.642                        | 0.85 / 0.55                                             |
| `replay` | 0.657                        | 0.92 / 0.73                                             |

Over 500 random splits of the leagues the gain in correlation was +0.0144
[+0.011, +0.018].

Limits: it was checked on **2025 only** (real league seasons exist for no other), about 35
settings were compared on those same leagues, and it still overpays late picks a little
(real managers drop many of them). Who plays each week is treated as known, as in `wire`.
The table comes from the research script; this code matches it within 0.1 points a season
on 97.5% of 640 real 2025 rosters and 96% of 432 from 2026, and on all of them once the
script's way of seating players is used. The rest come from that: equal estimates (mostly
week 1) seated in another order, and two flex slots that only partly overlap (WR/RB beside
WR/TE), which the script does not always fill in the best way and this code does.

### Strategies

| Name             | What drafts the seat                                                                                                                                                                                                             |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `advice`         | The first option of the live advice (`recommend.live.advise_draft`), with the availability predictions of the trained pick model (`--models`). This is the product.                                                              |
| `advice-no-odds` | The same advice without predictions: options ranked by what they add to the team today. Shows what the predictions add.                                                                                                          |
| `adp`            | Best available by ADP, with auto-draft guard rails: kicker and defense only in the last picks, at most one quarterback and tight end more than can start, the last picks go to open starting slots, league position limits kept. |
| `actual`         | The real manager's real picks (no replay changes).                                                                                                                                                                               |

## Making it fair

Every rule below closes a way the comparison could flatter the advice (or any
strategy against the real manager):

| Risk                                                                                                                                                    | Rule                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| ------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Projections that know how the season went                                                                                                               | Only a payload dated preseason by `adp-check`, and only drafts held **after** its date. The date is that of the payload's **ADP**: some projected points are newer, with news from the last days of August and the first days of September, so the projections can be fresher than the ADP the other strategies see (worth at most +15 of the 2025 edge without odds and +5 of 2026's, tune part). 2025: drafts of 2025-W35 and W36. |
| Research findings that know the season                                                                                                                  | Never used.                                                                                                                                                                                                                                                                                                                                                                                                                          |
| A pick model fitted on the drafts it is tested on                                                                                                       | With `--models`, `report.json`'s `split_plan` says which drafts its training held out; only those are replayed (others: "the pick model was trained on it"). The 2025 run uses a model trained on 2024 drafts only.                                                                                                                                                                                                                  |
| ADP from the future                                                                                                                                     | Stand-ins, the ADP drafter and the pick model's ADP use drafts of earlier weeks only.                                                                                                                                                                                                                                                                                                                                                |
| Season totals favour star-heavy rosters                                                                                                                 | Weekly best ball over weeks 1 to 17: byes and injuries hit, depth counts.                                                                                                                                                                                                                                                                                                                                                            |
| A strategy passes on the real manager's reach and gets him later at a discount (the other teams follow their real picks, so nobody else would take him) | The real manager's players leave the board at their real pick. This errs slightly against the strategies.                                                                                                                                                                                                                                                                                                                            |
| Opponents weakened by stand-ins make the seat's place look better                                                                                       | Places are counted against the real other teams, not the replay's. Points are the seat's own.                                                                                                                                                                                                                                                                                                                                        |
| A strawman baseline                                                                                                                                     | The ADP baseline uses the draft's own format ADP and auto-draft rails; the real manager is shown too.                                                                                                                                                                                                                                                                                                                                |
| One crashed or stuck draft hiding in the totals                                                                                                         | A failing draft is left out and counted; a stuck one stops the run with an error.                                                                                                                                                                                                                                                                                                                                                    |

## Auctions

`--auction next` replays **auctions** instead (`backtest/auction.py`): the seat bids as
a person following the auction panel would, and every other team buys what it really
bought, at the price it really paid. Strategies: `advice` (the live auction advice;
it uses no pick odds, so no `--models`) and `actual`.

1. **Auctions used.** Complete auctions of real redraft leagues: every price known, no
   kept players or defensive-player slots, a budget of $100 to $1,000, no team over
   it, at least 85% of the room's money spent, and sales in the order they happened (a
   board typed in team by team after the auction is left out: its order says nothing
   about when players went). The same weeks, seal and tune/test split as the snake
   replay.
2. **Bids.** Before each sale the advice makes its sheet, knowing only the sales so
   far, and bids up to its most for the player up (`bid_up_to`, if he is among the 30
   options the panel shows, never more than the team can bid). It never sees the price
   he went for.
3. **The seat's real buys.** If its manager bought him for X, the advice buys him for X
   if its most is X or more; otherwise he leaves the board unsold. As in the snake
   replay, the advice can't pass on a player its manager paid up for and get him
   cheap later when nobody else bids.
4. **The other teams' buys.** A team that bought a player for X would have paid X and
   maybe more; nobody recorded how much. The replay gives it a limit over X and the
   advice gets the player only by bidding more than that limit, paying $1 over it
   (`next`, as an open auction ends) or its own most (`max`, doubly cautious). By
   default the limit is X plus the headroom measured for X's price band, and always at
   least X + $1 (`HEADROOM` in `backtest/auction.py`); `--auction-margin` replaces it
   with one flat share for every price. The headroom is measured, not tuned: the price
   is the second-highest bidder's limit, so how much the same player's price varies
   between rooms says how far the winner's limit tends to sit above it. In 1,123
   Sleeper redraft auctions of 2024 (a season no replay uses), with each room's heat
   taken out and prices put on a 12-team $200 scale:

   | Price ($200, 12 teams) | Log sd of the price | Winner's median limit over the price |
   | ---------------------- | ------------------- | ------------------------------------ |
   | $40 and up             | 0.19                | 18%                                  |
   | $20-40                 | 0.23                | 23%                                  |
   | $10-20                 | 0.39                | 42%                                  |
   | $5-10                  | 0.70                | 88%                                  |
   | $3-5                   | 0.83                | 111%                                 |
   | under $3               | 0.66                | 82%                                  |

   (median of the top of 8 bidders' limits over the second; the mean is higher, as a
   few winners would have paid far more). Rooms differ in scoring and week as well, so
   the spread between rooms overstates the spread within one: the measured limits
   lean cautious.

5. **Spots left after the last sale** are bought for $1 each with the advice's best
   option nobody bought.
6. **Score** as above (weekly lineups, the wire, head to head), the seat placed
   against the league's real other teams. A team the advice outbid keeps the player
   in its real roster: outbidding never weakens a rival.

The report gives every result with its rival limit, and the limit decides a lot: a
rival that would have paid more for every player leaves the advice only its own
manager's buys (`--auction-margin inf`, a floor that wastes most of its money), and one
that would not have paid a dollar more (`--auction next --auction-margin 0`) is the
hopeful bound. What the replay can't show: which players the advice would nominate
(nominations stay in their real order), how a rival it outbid would have spent the
money it kept (later prices stay as they really were, which flatters the advice a
little), and the advice's price constants (price decay, room heat), which were fitted on
2024 and 2025 rooms, so 2026 is the fully clean season.

## Tune, test and sealed drafts

Settings chosen by looking at results flatter themselves on the drafts they were
chosen on. So the drafts of a run are cut three ways, by a hash of the draft id (the
same draft is always in the same place, on every machine and in every season):

| Part                   | Share     | Use                                                                                                                               |
| ---------------------- | --------- | --------------------------------------------------------------------------------------------------------------------------------- |
| Tune (`--part tune`)   | 30%       | Try settings and pick the best. As often as needed.                                                                               |
| Test (`--part test`)   | about 45% | Report a setting chosen on the tune part, once. Never choose on it.                                                               |
| Sealed (`--open-seal`) | about 25% | The final test of a major go/no-go decision (a new advice model, a retrain that changes the odds, launch). Nothing else reads it. |

Every run leaves the sealed drafts out ("sealed for the final test" in the report's
left-out counts), with or without `--part`. `--open-seal` replays only them, refuses
to run with `--part`, and marks the report (`seal_opened` in the JSON, "SEALED
FINAL-TEST DRAFTS OPENED" in the text). The rule for opening it:

- Only for a decision that would change what users get, after the change is settled
  on the tune part and reported on the test part.
- Say beforehand, in the PR or thread, what result would count as a pass.
- Write the result down (docs/SCOREBOARD.md) whatever it says. Nothing is tuned
  after seeing it; a change made because of it waits for drafts that came later
  (a new season or a new crawl) before it is checked again.
- Use a pick model that never trained on the sealed drafts' season: a sealed 2025 run
  takes the 2024-only model, never `models-train2025`. `--open-seal` refuses any other
  (a `split_plan` split by draft id, or one that held out a later season).

The split lives in `ontheclock/sealed.py` (`is_sealed`, `in_tune_part`), shared with
model training so the pick model's held-out scores can leave the sealed drafts out
too. It applies to every season. The tune part never holds sealed drafts
(`is_sealed` checks the tune hash first), so the seal takes its share from the old
test part only: tune-part results from before the seal still stand. One honest caveat: the seal came on 2026-12-12, after report-only
runs had read the whole 2025 test part and all of 2026. No setting was chosen on those
runs, but the drafts are not unseen. Drafts added by later crawls are.

Whole league seasons of 2026 (waivers and trades) are cut differently: everything outside
the tune part is shut until one run, see [IN_SEASON_TEST_2026.md](IN_SEASON_TEST_2026.md).

## Keeping the future out

A backtest that knows how the season went proves nothing, so nothing a strategy sees
may come from after the draft:

- **ADP** (for stand-ins, the ADP drafter and the pick model) is built from corpus drafts
  of **earlier weeks only** (`AdpBook.table_for`). A draft with no earlier ADP is left out.
- **Projections** are one payload, made at one time. The run takes it on trust, so
  pick `--weeks` that start after the payload was made and end before the season.
  `adp-check` dates a payload (below).
- **Research findings are never used.** The models that write them know how past
  seasons went. The backtest measures the projections-plus-advice pipeline only.
- **The pick model** may have been fitted on some of the replayed drafts. It predicts
  managers' picks, not player outcomes, so it cannot leak how players scored; it can
  make the odds a little better than they would have been live.

### Dating a projections payload: `adp-check`

Sleeper stamps a past season's projections with a date after that season ended, so the
stamp says nothing. The `adp_ppr` the payload carries does: draft positions move all
summer with news, so the corpus ADP of one week's drafts agrees with the payload best
in the week its ADP was taken.

```
ontheclock backtest adp-check --corpus data/sleeper --season 2025 \
    --projections 2025-projections.json
```

Result for the 2025 payload (December 2026): agreement climbs from 0.97 in July to
**0.992 in 2025-W34** (18 to 24 August), then falls (0.98 in early September, 0.83
to 0.87 in late September and October). So the payload is a late-August 2025 view,
and drafts of weeks 34 to 36 can be replayed against it. The 2024 payload peaks in
2024-W35 (0.994) and falls in-season the same way, though its summer is flatter.

That dates the ADP, not the projected points. Give `adp-check` the season's stats
(`--stats`) and it also tests the points: within each position, it compares how well
the projected points and the payload's own ADP rank the season's actual results.
Preseason points and preseason ADP know the same things and rank the season about
equally well; points revised during the season know who got hurt or lost his job and
rank it clearly better.

| Season                  | QB          | RB          | WR          | TE           | Verdict           |
| ----------------------- | ----------- | ----------- | ----------- | ------------ | ----------------- |
| 2025: projections / ADP | 0.17 / 0.05 | 0.64 / 0.62 | 0.33 / 0.37 | -0.07 / 0.04 | no sign of a leak |
| 2024: projections / ADP | 0.60 / 0.33 | 0.70 / 0.61 | 0.56 / 0.36 | 0.51 / 0.53  | **likely leak**   |

The 2024 payload's points were revised in-season (its ADP still looks preseason). A
2024 backtest confirms it: advice from those points finishes first in 69% of leagues
and beats ADP in 98% of seats, which no preseason information could do. **Do not use
the 2024 payload.** For 2025 the advice's edge is modest, as honest advice should be.

## Dynasty drafts

`ontheclock backtest dynasty` replays real **dynasty** drafts (`backtest/dynasty.py`):
rookie drafts (`--kind rookie`, that year's rookies only) and startups (`--kind
startup`, every player). The replay is the same as for snake drafts: one seat drafts by
a strategy, the other teams pick what they really picked (a stand-in by ADP when the
seat took their player), and the seat's real manager's players leave the board at the
pick they were taken. Traded picks stay with the team that made them. Strategies:
`value` (the dynasty value ranking, `dynasty/rank.py`), `market` (best by ADP) and
`actual`.

`value` takes the top of the ranking each turn and knows nothing of the roster, so in a
startup it piles onto whichever position ranks highest (in the 2022-24 tune it drafted
about 15 QBs a seat). It measures the ranking, not the product. Startups also replay
the **live room's** path, three ways, with the same team-aware advice (`advise_draft`,
no pick odds) as a redraft:

- `advice`: each player's points are his season equivalent over the horizon
  (`dynasty/live.py` `dynasty_baselines`, the bar each position's replacement level
  before the draft), with the age curves' spread, as the live room ranks a startup once
  its dynasty value is switched on;
- `advice-sure`: the same with the spread left out (later seasons taken as sure);
- `season`: this season's market points alone, what the live room advises today.

A strategy that picks a player already taken is a fault in the strategy, and the run
stops: leaving out just those drafts would bias the comparison. A board that runs out
of stand-ins is left out for every strategy alike and counted.

**What a draft is worth.** A dynasty team keeps its players for years, so each draft
is scored on every season from its own to `--last-scored`, on real season totals
(`stats-<season>.json`, unscaled; a season still being played counts its weeks so far):

- startup: each season, the roster's best starting lineup on that season's totals. Only
  the drafted roster plays: no later rookie drafts, trades or waiver moves, for any team;
- rookie draft: the rest of a team's roster is not in the corpus, so the rookies are
  scored on their own: each season, each one's points over his position's bar (the
  points of the best player in the whole league, veterans included, past the league's
  starters at that position that season; a superflex slot counts as one more QB per
  team), 0 when under it. Kickers and defenses are not scored.

The value strategy sets its own bars the same way on last season's league (not on the
board, which in a rookie draft is one class and often thinner than the starters).

The report compares strategies seat by seat over the first 1, 2, 3 ... scored
seasons, overall and by draft season, with 95% intervals that resample whole drafts.

**Keeping the future out:**

1. Every ADP a draft uses (the market strategy, the stand-ins, rookie ADP, this
   season's market points) comes from dynasty drafts of the same kind held in
   **earlier weeks** (`AdpBook`); a draft without one is left out. Veterans-only
   startups (Sleeper `player_type` 2) are a market of their own and are left out.
2. The dynasty model of a draft in season Y (age curves, rookie map) is fitted on
   seasons up to Y - 1 only; `rank_options` and the advice strategies refuse anything
   fitted later.
3. This season's points come from the market (the ADP order read against last season's
   points at each place), not projections: saved projections before 2025 know the
   season they project.
4. Mock drafts are left out. Tune, test and sealed drafts as above.

What it can't show: what a team does after the draft (later rookie drafts, trades,
waivers), the rest of a rookie-draft team's roster, or weekly lineups before 2024
(season totals see no byes and undervalue depth, the same for every strategy).

**What the tune part decided (12-15, tune part only; the test part was not run because
nothing passed).** Points per seat over the first 1 / 2 / 3 / 4 scored seasons; 95%
intervals resample drafts. Raw files and scripts are in the project files
(`dynasty/backtest/`).

- Rookie drafts, classes 2022-24 (2021 has no earlier class to fit the rookie map on),
  5,111 drafts: `value` vs managers over 3 seasons -27.3 [-30.9, -23.8], `market` +7.3.
  `value` takes 2.0-2.3 QBs a seat (managers 0.5-0.7): with no rookie near the bar, its
  value is all spread, and a constant spread per position favours deep QBs. The rookie
  map alone orders a class about as the market does (Spearman 0.758 vs 0.761 against
  real points over the bar), so there is nothing to add.
- Startups 2022-24, 320 drafts, 640 seats, `advice` vs `season`:

  | dynasty settings                        | 1   | 2    | 3                 | 4 seasons |
  | --------------------------------------- | --- | ---- | ----------------- | --------- |
  | horizon 2, weight 0.5                   | -56 | -78  | -97 [-133, -59]   | -67       |
  | horizon 3, weight 0.75 (live)           | -88 | -121 | -186 [-228, -143] | -139      |
  | horizon 5, weight 0.9                   | -96 | -159 | -263 [-311, -214] | -198      |
  | horizon 3, weight 0.75, flat age curves | -47 | -108 | -195 [-241, -148] | -152      |

  The more weight on later seasons, the bigger the loss. With no weight (horizon 1),
  `advice` is `season`. `advice` drafts younger (top-10 age 25.4 vs 26.0) and gives up
  88 points in year 1 to get back 44 in year 4. The spread helps (`advice` vs
  `advice-sure` +44 over 3 seasons) but not enough. The curves' levels fall steeply for
  RBs and TEs (about x0.67 a season for RBs), and the market's order already prices
  that in. `season` beats `market` by +128 over 3 seasons.

So the dynasty value stays off in the live room (`dynasty/live.py` `CALIBRATED`), and
startups keep today's season-long advice.

**What the live room does today, measured on 2025 and 2026 drafts (12-22, tune part
only).** The live room ranks both kinds of dynasty draft by _this season's_ projected
points, through the same advice as a redraft; a rookie draft only cuts the board to
rookies. (An earlier version of this page said rookie drafts were advised in their usual
order. They are not.) A roster's future is counted as its value on Sleeper's December 2026
dynasty list, in the trade chart's points (docs/DYNASTY_TRADES.md); that is a market
price, not points scored. The 95% ranges include season luck (each season's results dealt
among similar players) and 2026 is scaled from 13 to 17 weeks.

| gain per seat, 2025 and 2026 pooled      | points so far    | future value      | both             |
| ---------------------------------------- | ---------------- | ----------------- | ---------------- |
| startups: live advice vs managers        | +293 [+88, +498] | -367 [-562, -172] | -71 [-389, +248] |
| rookie drafts: live advice vs managers   | -2 [-10, +6]     | -2 [-27, +24]     | +1 [-26, +27]    |
| rookie drafts: rookie ADP vs live advice | +3 [-5, +12]     | +22 [-7, +50]     | +20 [-9, +49]    |

So the startup advice is a win-now draft: it wins the first season and gives up about as
much later. In rookie drafts no edge over managers shows. Following rookie ADP instead
looks better in both classes but is not proven, so nothing was changed; it needs the 2027
season.

## Running it

From `backend/`, with the corpus, a trained model folder and the two Sleeper payloads
(season projections and season stats, `/v1/projections/nfl/<season>` and
`/v1/stats/nfl/<season>` with `season_type=regular`; never commit them):

```
ontheclock backtest run --corpus data/sleeper --season 2025 \
    --projections 2025-projections.json --stats 2025-stats.json \
    --weekly-stats weekly/ --weeks 2025-W35:2025-W36 \
    --models data/models-trained-on-2024 --workers 4 --out report.json
```

About two seconds per seat per advice strategy with `--runs 300` on one core (the
odds re-read the whole board at every pick, as the live draft does). `--max-drafts`
and `--time-budget-min` bound a run; a draft that takes over 30 minutes ends the worker
processes and stops the run with an error instead of hanging it. A model trained on
earlier seasons only: `ontheclock predict train --corpus data/sleeper --test-season
2025 --out data/models-trained-on-2024`.

Auctions: add `--auction next` (no `--models`; `--auction-margin` defaults to the
measured 0.25). About 3.5 s per seat on one core: the advice makes a sheet before every
sale while the seat has spots left.

Weekly stats: `https://api.sleeper.com/stats/nfl/<season>/<week>?season_type=regular`,
saved as `<folder>/<season>-w01.json` ... `-w17.json`.

## What it does not measure

- **Lineup decisions, matchups, waivers and trades.** Best ball assumes the best
  lineup every week; `--lineups projected` sets it from preseason projections instead,
  which is closer to a manager but still knows who played (a late scratch never
  costs a start). `--lineups wire` fills only empty slots from free agents; it does
  not stream a better free agent over a weak starter, pick up breakouts or trade.
  The head-to-head numbers use random schedules and default playoff settings, not
  the league's own. Drafting is all that is compared.
- **The managers' reactions.** Other teams keep their plans; a real room would react
  to the seat's picks a little.
- **League scoring, in older corpora.** A corpus written since version 2 keeps each
  league's own points per stat (`scoring_table`), and the replay uses it for the
  advice's projections, the wire and the actual points (the report counts these
  drafts under "League scoring"). Drafts without one (mocks, older corpora) are scored
  as standard with their reception points and TE premium, so 4 points a passing
  touchdown.

## The whole season: draft, waivers and lineups

`ontheclock backtest season` plays one team of each finished league through the whole
season: it drafts with the advice, then makes the waiver helper's claims and starts its
lineups every week, while every other team does what it really did. It answers "is the
app worth wins?", and it is how to judge a change to any redraft part by wins and playoff
odds. Code: `backtest/whole.py`.

**When to use it.** A draft test on rosters nobody touches (`backtest run`) shows about
**twice the real edge**: on 604 leagues of 2025 the draft advice was worth +7.0 points a
week if nobody ever made a move and +3.2 once both sides used the waiver advice, because
waivers repair a weaker draft. Use `backtest run` to choose between draft settings (it is
quicker and more sensitive), and this command to say what a change is worth in wins.
Waiver and lineup changes can be judged here directly.

```
ontheclock nflverse fetch --out data/nflverse --seasons 2025 \
    --tables injuries weekly_rosters schedules
ontheclock backtest season --seasons data/sleeper-seasons --season 2025 \
    --projections 2025-projections.json --weekly-stats weekly-stats \
    --nflverse data/nflverse --models data/models-train2024 --corpus data/sleeper \
    --work data/whole-2025 --workers 4 --waiver-floor 5
```

**Which leagues.** Redraft snake leagues of 8 to 14 teams without keepers or superflex,
started in week 1, with all 17 weeks and one-week playoff rounds, that drafted in the
kickoff week (read from the pick order; `--any-draft-date` drops that rule, at the price
of projections newer than the draft). One team per league, picked by the league's hash.
The tune part by default; `--part test` needs `--open-held-out` and prints a warning.
Sealed leagues are never read, and a season kept for its one look (`sealed.py`, now 2026)
is refused before anything is read. The pick model must be trained on earlier
seasons only.

**Arms.** `real` (the manager), `full` (the app), `no-draft`, `no-waivers`, `no-lineups`
(each part off with the others on) and `lineups-only` (our lineups on the manager's real
rosters; `no-draft` less this is our waivers against the manager's own moves).
`--waiver-floor`, `--max-moves` and `--week-points` (a file of this week's projected
points, `{"week": {"player id": PPR points}}`) play `full` and `no-draft` a second time as
a variant beside them. A change to the code is judged by running before and after it,
each into its own `--work` folder.

**Who an edge is judged against.** The report starts with the **competitive** managers,
those who follow every week and prepare, told apart only by what they did in weeks 1 to 11
(`backtest/whole_attention.py`; nothing about wins or playoffs): no empty, bye, reserve,
Out or Doubtful player started; a claim, add or drop in at least 9 of the 11 weeks; and no
kicker or defence drafted before the last 4 rounds. About the top third of 2025 teams.
Beside it: a `looser` cut (2 such starts, 7 weeks, last 5 rounds), a `strictest` one (10
weeks and 13 adds), all seats and managers who stayed active. Staying attentive partly
means still being in contention, so no group is free of how the season went.

**Reading it.** Points a week are over the regular season, also for weeks 1-4, 5-9 and 10
on. Ranges resample leagues and players
together, so they include that season's luck; one season is still one season. In playoff
weeks every team, the manager's too, starts its best expected lineup, because
knocked-out teams stop setting theirs. **Title odds can't be settled by one season**: they
rest on three weeks.

**Runs and time.** Each finished league is written to `--work` at once, so a stopped run
(or `--time-budget-min`) goes on where it was with the same command; the `--out` file says
how many leagues were `not_played`. A work folder is refused once the code or the contents
of an input file differ from the run it holds. On four cores with a variant,
640 leagues of 2025 took 31 minutes: **100 leagues in about 5 minutes**, plus about two to
read the files. The command prints its own rate at the end.

## Guillotine league seasons

Real guillotine waiver bids, for the guillotine bid engine (docs/WAIVERS.md). Kept in a
folder of their own: the other backtests read every season in the folder they are given as
a head-to-head league. Up to 1,000 leagues of 2025 and 2026, on the PC, after both seasons
are over (only finished leagues are kept). Not queued anywhere; run it by hand:

```
backend\.venv\Scripts\ontheclock.exe -v sleeper seasons --seed CalebM1243 `
    --seed-draft-season 2025 --seed-draft-season 2026 `
    --season 2025 --season 2026 --kinds guillotine --min-teams 8 --max-teams 32 `
    --out data\sleeper-guillotine --max-seasons 1000 --max-requests 300000 --max-hours 24
```

Few people play the format, so the crawl also walks on through other leagues (one call
each) and may stop short of 1,000. `LeagueSeason.living(week)` gives each week's teams; every
claim, won or lost, keeps its bid.
