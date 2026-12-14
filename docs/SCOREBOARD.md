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
The advice buys its manager's player at his real price if it bids that much, and
gets another team's player only by bidding over what that team would have paid,
which nobody recorded: the replay takes it as the price plus 25%, measured from how
much the same player's price varies between rooms (2024 auctions, a season no replay
uses). Same wire scoring and head-to-head seasons as above; intervals are 95%,
bootstrap over auctions.

| Season | Auctions | Seats | Rival would pay | Points over the manager | Better seat | Made the playoffs | Won the title |
| --- | ---: | ---: | --- | --- | ---: | --- | --- |
| 2025, auctions, test part, weeks 1-17 | 218 | 436 | 25% over the price | **+75 [+53, +98]** | 63.3% | 64.0% vs 54.5% (+9.5 [+5.2, +13.7]) | 13.8% vs 9.1% (+4.7 [+2.0, +7.6]) |
| 2025, auctions, test part, weeks 1-17, cautious | 218 | 436 | 50% over the price | +31 [+10, +53] | 56.4% | 57.4% vs 54.5% (+2.9 [-1.0, +6.9]) | 11.1% vs 9.1% (+2.0 [-0.5, +4.6]) |
| 2026, auctions, test part, weeks 1-13 | 224 | 448 | 25% over the price | **+47 [+31, +65]** | 61.4% | 63.5% vs 53.6% (+9.9 [+6.0, +13.8]) | 10.9% vs 9.9% (+1.0 [-1.2, +3.2]) |
| 2026, auctions, test part, weeks 1-13, cautious | 224 | 448 | 50% over the price | +23 [+7, +40] | 55.8% | 57.4% vs 53.6% (+3.8 [+0.0, +7.5]) | 10.5% vs 9.9% (+0.6 [-1.6, +2.7]) |

* The auctions: every usable test-part auction of 2025-W35/W36 and 2026-W35/W36 in the
  99,430-draft crawl (redraft, complete, prices known, no keepers; tune-part and
  sealed auctions left out), two seats each. Standard scoring with the league's
  reception points (the auction extract keeps no league tables). Code a33bfb4, run
  once on the test part after the 25% was fixed.
* The answer leans on that one unknown. If no rival would have paid a dollar more,
  the edge is +127 (2025) and +124 (2026); if every rival would have paid any price,
  the advice can only keep some of its manager's buys and loses (-177 in 2026,
  leaving $102 unspent). The advice also paying its own most (not $1 over the
  rival) gives +22 in 2026.
* 2026 is the clean season: the advice's price constants were fitted on 2024 and 2025
  rooms. Its title share barely moves in 2026 (+1.0 points, interval includes 0),
  while points, weekly wins (54.5% vs 50.6%) and playoffs (+9.9) do.
* Nominations stay in their real order, so how the advice nominates is not tested.
  A rival it outbid keeps that money for later sales whose prices stay as they really
  were, which flatters the advice a little.
* The advice leaves more money unspent than the managers ($6.9 vs $2.5 in 2025,
  $6.8 vs $2.7 in 2026), a place to look for more.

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
