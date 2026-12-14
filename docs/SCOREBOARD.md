# Scoreboard

The numbers that say whether OnTheClock helps, in one place. Update this page in the
same PR as any change that moves them, and say which commit and which drafts each
number comes from. How the backtest stays fair: [BACKTEST.md](BACKTEST.md).

The stats page (`/app/stats/` on the server) shows these numbers from
[`backend/src/ontheclock/showcase/scoreboard.json`](../backend/src/ontheclock/showcase/scoreboard.json).
Change that file in the same PR as this page: `tests/unit/test_showcase.py` fails when
the two disagree.

Last updated 2026-12-14, main at e7de469 (advice of PR 112 and later).

## Advice edge: points per season over the real manager

Our advice drafts the seat in place of the real manager in real Sleeper drafts; the
other teams keep their real picks. Points are the season's actual points. The headline
is **wire** scoring: the lineup is set from preseason projections each week, and an
empty slot is filled from the best free agent (no streaming, no trades). Intervals
are 95%, paired bootstrap over seats.

| Season | Drafts | Seats | Advice with pick odds | Without odds | Better seat | First place (advice vs manager) |
| --- | ---: | ---: | --- | --- | ---: | --- |
| 2025, test part, weeks 1-17 | 1,500 | 1,500 | **+89** [+79, +100] | +66 [+55, +76] | 67% | 15.0% vs 7.5% |
| 2026, test part, weeks 1-13 | 1,500 | 1,500 | **+53** [+44, +62] | +62 [+54, +71] | 62% | 12.7% vs 8.7% |

* The drafts: the first 1,500 of each season's test part by draft hash, fixed before
  any result, from the 99,430-draft crawl of 2026-12-12 (6,185 usable in 2025, 6,558
  in 2026). Tune-part and sealed drafts are left out. Each league is scored by its own
  points per stat (96-97% of these drafts; the rest standard).
* 2026 covers 13 of 17 weeks (the season is still being played): about +69 over a
  full season at the same rate. No 2026 draft was ever used to tune the advice.
* Odds come from a pick model that never saw the season: trained on 2024 for 2025,
  on 2024-2025 for 2026. They helped in 2025 (+24 [+16, +32] over the same advice
  without them) and cost points in 2026 (-10 [-17, -3]). The no-odds edge, +66 and
  +62, is the steady part; why the 2026 odds hurt is open.
* Superflex leagues gain the most: +134 [+100, +169] in 2025 and +122 [+92, +153] in
  2026 (PPR superflex, with odds).
* Earlier, smaller runs (2026-12-12, the 8,826-draft corpus, standard scoring): 2025
  +70 [+56, +84] (466 drafts), 2026 +43 [+34, +53] (627 drafts).
* Only 2025 and 2026 projections are preseason-clean; earlier seasons' payloads know
  how the season went and are never used.

## Head to head: weekly wins, playoffs, titles

The same replays played as fantasy seasons ([BACKTEST.md](BACKTEST.md#how-it-works),
step 6): every team's weekly points, with the same wire lineups, over 400 random
schedules per league, seeded by wins, with Sleeper's playoff bracket on the real
points of the last three weeks. Weekly win rate is all-play: the share of the
league's other teams the seat outscored each regular-season week. The difference
(advice minus manager, in percentage points) has a 95% paired bootstrap interval.

| Season | Drafts | Seats | Weekly win rate (advice vs manager) | Made the playoffs | Won the title | By luck alone (playoffs, title) |
| --- | ---: | ---: | --- | --- | --- | --- |
| 2025, test part, 14 + 3 weeks | 600 | 600 | 53.7% vs 49.6% (+4.1 [+2.9, +5.3]) | 63.2% vs 51.9% (+11.3 [+7.8, +14.7]) | **16.6% vs 8.2% (+8.4 [+6.4, +10.6])** | 52.6%, 9.1% |
| 2025, 12-team leagues, 14 + 3 weeks | 319 | 319 | 53.2% vs 49.4% (+3.8 [+2.2, +5.4]) | 59.3% vs 48.6% (+10.7 [+6.2, +15.3]) | **15.1% vs 7.4% (+7.7 [+4.9, +10.4])** | 50.0%, 8.3% |
| 2026, test part, 10 + 3 weeks | 600 | 600 | 54.2% vs 50.6% (+3.6 [+2.3, +4.8]) | 63.2% vs 53.9% (+9.3 [+6.1, +12.3]) | **12.0% vs 8.7% (+3.3 [+1.6, +5.1])** | 52.4%, 9.0% |
| 2026, 12-team leagues, 10 + 3 weeks | 335 | 335 | 54.1% vs 50.9% (+3.2 [+1.7, +4.9]) | 60.8% vs 52.7% (+8.1 [+3.9, +12.5]) | **11.4% vs 8.8% (+2.6 [-0.0, +5.0])** | 50.0%, 8.3% |

* The drafts: the first 600 of each season's 1,500 test-part drafts above, by draft
  hash, one seat each; advice with pick odds against the real manager of that seat.
  Code c84f25f (the head-to-head code; the advice is that of e7de469).
* The drafts keep no playoff settings: 6 teams make the playoffs in leagues of 10 or
  more, 4 otherwise. Ten-team leagues send 60% of their teams, so over all league
  sizes a team makes it about 52% of the time by luck alone; 12-team leagues (50%)
  are shown on their own.
* 2026 is still being played: its 13 weeks are a 10-week regular season and 3
  playoff weeks.
* No hindsight waiver pickups, trades or real schedules; every team is treated the
  same way.

## Auction advice: points per season over the real manager

The auction advice bids for one seat of real Sleeper auctions; every other team buys
what it really bought at the price it really paid ([BACKTEST.md](BACKTEST.md#auctions)).
The advice buys its manager's player at the real price if it bids that much, and
gets another team's player only by bidding over what that team would have paid,
which nobody recorded. The headline takes that as the price plus the headroom
measured for the price's band (18% for $40+ players, 23% for $20-40, 42% for $10-20,
80-110% under $10, always at least $1), from how much the same player's price varies
between rooms (2024 auctions, a season no replay uses). Flat limits of 25%, 50% and
0% over the price show how much the answer rests on that unknown. Same wire scoring
and head-to-head seasons as above; intervals are 95%, bootstrap over auctions.

| Season | Auctions | Seats | Rival would pay | Points over the manager | Better seat | Made the playoffs | Won the title |
| --- | ---: | ---: | --- | --- | ---: | --- | --- |
| 2025, auctions, test part, weeks 1-17 | 218 | 436 | measured per price band | **+58 [+36, +81]** | 59.4% | 60.3% vs 54.5% (+5.8 [+1.6, +10.2]) | 13.5% vs 9.1% (+4.4 [+1.5, +7.6]) |
| 2025, auctions, test part, weeks 1-17, flat 25% | 218 | 436 | 25% over the price | +56 [+35, +78] | 59.6% | 62.0% vs 54.5% (+7.5 [+3.5, +11.6]) | 11.7% vs 9.1% (+2.6 [+0.1, +5.1]) |
| 2025, auctions, test part, weeks 1-17, flat 50% | 218 | 436 | 50% over the price | +22 [+2, +44] | 54.8% | 56.4% vs 54.5% (+1.9 [-1.9, +5.8]) | 10.1% vs 9.1% (+1.0 [-1.4, +3.6]) |
| 2025, auctions, test part, weeks 1-17, flat 0% | 218 | 436 | 0% over the price | +127 [+100, +153] | 69.7% | 72.9% vs 54.5% (+18.4 [+13.8, +23.1]) | 20.8% vs 9.1% (+11.7 [+8.2, +15.5]) |
| 2026, auctions, test part, weeks 1-13 | 224 | 448 | measured per price band | **+37 [+19, +55]** | 58.3% | 60.6% vs 53.6% (+7.0 [+3.0, +11.1]) | 11.6% vs 9.9% (+1.7 [-0.7, +4.0]) |
| 2026, auctions, test part, weeks 1-13, flat 25% | 224 | 448 | 25% over the price | +37 [+21, +55] | 57.4% | 61.6% vs 53.6% (+8.0 [+4.1, +11.8]) | 9.8% vs 9.9% (-0.1 [-2.3, +2.0]) |
| 2026, auctions, test part, weeks 1-13, flat 50% | 224 | 448 | 50% over the price | +19 [+2, +36] | 54.7% | 56.6% vs 53.6% (+3.0 [-0.7, +6.7]) | 9.7% vs 9.9% (-0.2 [-2.3, +2.0]) |
| 2026, auctions, test part, weeks 1-13, flat 0% | 224 | 448 | 0% over the price | +124 [+104, +144] | 74.3% | 78.7% vs 53.6% (+25.1 [+21.0, +29.0]) | 18.5% vs 9.9% (+8.6 [+5.3, +11.9]) |

* The auctions: every usable test-part auction of 2025-W35/W36 and 2026-W35/W36 in the
  99,430-draft crawl (redraft, complete, prices known, no keepers; tune-part and
  sealed auctions left out), two seats each. Standard scoring with the league's
  reception points (the auction extract keeps no league tables). Code fea0aa3, run
  once on the test part after the measured limits were fixed; the 0% rows are from
  code a33bfb4, whose rule at 0% is the same.
* The answer leans on that one unknown. If no rival would have paid a dollar more,
  the edge is +127 (2025) and +124 (2026); at 50% over the price it is +22 and +19;
  if every rival would have paid any price, the advice can only keep some of its
  manager's buys and loses (-177 in 2026 at code a33bfb4, leaving $102 unspent).
  An earlier run with a flat 25% that allowed $0 of headroom on $1-3 players gave
  +75 and +47: the at-least-$1 rule costs the advice cheap players it used to win.
* 2026 is the clean season: the advice's price constants were fitted on 2024 and 2025
  rooms. Its title share moves little in 2026 (+1.7 points, interval includes 0),
  while points, weekly wins (53.7% vs 50.6%) and playoffs (+7.0) do.
* Nominations stay in their real order, so how the advice nominates is not tested.
  A rival it outbid keeps that money for later sales whose prices stay as they really
  were, which flatters the advice a little.
* The advice leaves more money unspent than the managers ($10.0 vs $2.5 in 2025,
  $9.1 vs $2.7 in 2026). The spend-down below spends most of it.

Outbids in the headline run, per seat, by the rival's price (prices on a 12-team $200
scale). The advice pays over the rival's limit, so it pays more than the rival did;
points are each player's actual points over the weeks scored (2026: weeks 1-13).

| Season | Rival's price | Outbids per seat | Rival paid | Advice paid | Season points per player |
| --- | --- | ---: | ---: | ---: | ---: |
| 2025 | $40 and up | 0.43 | $46.1 | $54.9 | 256.9 |
| 2025 | $20-40 | 1.86 | $27.2 | $33.9 | 201.7 |
| 2025 | $10-20 | 1.28 | $13.7 | $20.0 | 163.6 |
| 2025 | $5-10 | 0.78 | $6.6 | $13.1 | 168.5 |
| 2025 | under $5 | 4.82 | $1.9 | $4.4 | 146.3 |
| 2026 | $40 and up | 0.61 | $51.9 | $61.9 | 218.7 |
| 2026 | $20-40 | 1.48 | $26.9 | $33.5 | 175.8 |
| 2026 | $10-20 | 1.48 | $13.2 | $19.3 | 130.9 |
| 2026 | $5-10 | 0.99 | $6.8 | $13.4 | 125.9 |
| 2026 | under $5 | 4.90 | $1.9 | $4.5 | 112.6 |

### Spend-down: spending the money the advice left

Since PR 175 a team's price of a point never drops below the one at which its spare
money would buy the best players for its open spots twice over (`SPEND_DOWN`, chosen
on the tune part over 1 and 3). Run once on the same test-part seats with the
headline rule (measured per price band), paired against the advice above:

| Season | Auctions | Seats | Spend-down vs before, same seats | Points over the manager | Better seat | Made the playoffs | Won the title | Money left (manager) |
| --- | ---: | ---: | --- | --- | ---: | --- | --- | --- |
| 2025, auctions, test part, weeks 1-17, spend-down | 218 | 436 | **+13.9 [+7.3, +20.6]** | +71 [+49, +94] (was +58) | 61.5% | 62.6% vs 54.5% (+2.3 [+0.8, +3.9] over before) | 14.1% vs 9.1% (+0.6 [-0.6, +1.7]) | $3.1 ($2.5) |
| 2026, auctions, test part, weeks 1-13, spend-down | 224 | 448 | **+9.9 [+4.7, +15.0]** | +46 [+29, +65] (was +37) | 62.2% | 62.8% vs 53.6% (+2.2 [+0.8, +3.6] over before) | 12.4% vs 9.9% (+0.8 [-0.3, +1.9]) | $4.0 ($2.7) |

* Code 4643b6b. The run used main at ffb6309 with this advice change, whose logic
  4643b6b holds unchanged; "before" is main at ffb6309, whose rows reproduce the
  headline rows above (the advice has not changed since fea0aa3). Tune part (158 and
  121 auctions): factor 1 +14.0 and +2.5, 2 +27.4 and +8.4, 3 +30.4 and +13.3 (3 no
  surer than 2, and it already raises half the bids with 10 to 12 spots open). With
  every rival going up to 50% over its price (tune part): +14.6 and +7.6.
* The tables above, `scoreboard.json` and the stats page stay on fea0aa3 until the
  auction rows are rerun in full at the new code.

## Sealed final test

Opened: never. See [BACKTEST.md](BACKTEST.md#tune-test-and-sealed-drafts) for when it
may be.

## Pick prediction (who the other managers take)

Held-out season, every real pick replayed. Log-loss of the real pick (lower is
better), share of picks in the top 1 and top 5, and the Brier score of "is this player
still there at my next pick" after calibration.

| Model | Tested on | Picks | Log-loss | Top 1 | Top 5 | Brier |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| ADP baseline | 2025 | 56,306 | 4.044 | 9.9% | 32.7% | 0.1323 |
| Archetypes, trained on 2024 | 2025 | 56,306 | **3.155** | 16.7% | 51.3% | **0.1176** |
| ADP baseline | 2026 | 54,735 | 4.098 | 8.6% | 30.6% | 0.1317 |
| Archetypes, trained on 2024-2025 | 2026 | 54,735 | **3.195** | 16.7% | 50.7% | **0.1179** |

## Advice speed

Timed replays of real mock drafts through the server, pinned to one CPU as on Railway
(the CI job "real draft replay, timed" runs them on every push; budgets 6 s to the
first advice, 12 s to advice on the board's own odds).

| Replay | Turns | Slowest advice | Slowest on its own odds |
| --- | ---: | ---: | ---: |
| Sleeper 10x15 mock, slot 3 | 15 | 1.12 s | 1.68 s |
| Sleeper 10x15 mock, slot 9 | 15 | 1.04 s | 1.64 s |
| ESPN mock | 16 | 0.99 s | 0.99 s |
| ESPN superflex keeper | 15 | 0.95 s | 0.95 s |

Measured 2026-12-12 in a cloud container (one core); the time counts from the pick
before the turn reaching the server.
