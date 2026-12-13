# Scoreboard

The numbers that say whether OnTheClock helps, in one place. Update this page in the
same PR as any change that moves them, and say which commit and which drafts each
number comes from. How the backtest stays fair: [BACKTEST.md](BACKTEST.md).

The stats page (`/app/stats/` on the server) shows these numbers from
[`backend/src/ontheclock/showcase/scoreboard.json`](../backend/src/ontheclock/showcase/scoreboard.json).
Change that file in the same PR as this page: `tests/unit/test_showcase.py` fails when
the two disagree.

Last updated 2026-12-12, main at 6eb7e0e (advice of PR 58 and later).

## Advice edge: points per season over the real manager

Our advice drafts the seat in place of the real manager in real Sleeper drafts; the
other teams keep their real picks. Points are the season's actual points. The headline
is **wire** scoring: the lineup is set from preseason projections each week, and an
empty slot is filled from the best free agent (no streaming, no trades). Intervals
are 95%, paired bootstrap over seats.

| Season | Drafts | Seats | Advice with pick odds | Without odds | Better seat | First place (advice vs manager) |
| --- | ---: | ---: | --- | --- | ---: | --- |
| 2025, test part, weeks 1-17 | 466 | 932 | **+70** [+56, +84] | +32 [+20, +44] | 64% | 14.7% vs 8.5% |
| 2026, all drafts, weeks 1-13 | 627 | 1,254 | **+43** [+34, +53] | +34 [+25, +43] | 60% | 11.0% vs 9.6% |

* 2026 covers 13 of 17 weeks (the season is still being played): about +56 over a
  full season at the same rate.
* Odds come from a pick model trained on 2024 drafts only. With a model trained on 2024
  and 2025, 2026 gives +41 [+32, +50]; the odds' own share is small in 2026 (+4 to
  +6) and large in 2025 (+35). The no-odds edge is the steady part.
* Other scorings (with odds; 2025 | 2026): best ball +119 | +43, projected lineups
  +104 | +57.
* Only 2025 and 2026 projections are preseason-clean; earlier seasons' payloads know
  how the season went and are never used.
* The 2025 test part above is the one from before the seal (it includes drafts now
  sealed). The next run on a new crawl reports the new test part and leaves the seal
  closed.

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
