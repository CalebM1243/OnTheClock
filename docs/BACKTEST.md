# Backtesting the pick advice

The question: **does a team drafted by following our advice do better than one drafted
by taking the best player available by ADP?** The backtest answers it on real drafts of
past seasons, scored on what the players really did.

Code: `backend/src/ontheclock/backtest/`. Command: `ontheclock backtest run` (and
`ontheclock backtest adp-check`, below).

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
4. **Score.** Every team of the replay gets the season points of its best possible
   lineup on actual results, found exactly (flex slots included), in the draft's own
   reception scoring. That gives the seat's points and its place in the league.
5. **Compare.** Strategies are compared seat by seat (same draft, same seat, same
   opponents), with a 95% bootstrap interval on the mean difference, the share of
   seats where one beat the other, and the mean change in league place. Results are
   also split by scoring format and by draft slot (early, middle, late third).

### Strategies

| Name | What drafts the seat |
| --- | --- |
| `advice` | The first option of the live advice (`recommend.live.advise_draft`), with the availability predictions of the trained pick model (`--models`). This is the product. |
| `advice-no-odds` | The same advice without predictions: options ranked by what they add to the team today. Shows what the predictions add. |
| `adp` | Best available by ADP, with auto-draft guard rails: kicker and defense only in the last picks, at most one quarterback and tight end more than can start, the last picks go to open starting slots, league position limits kept. |
| `actual` | The real manager's real picks (no replay changes). |

## Keeping the future out

A backtest that knows how the season went proves nothing, so nothing a strategy sees
may come from after the draft:

* **ADP** (for stand-ins, the ADP drafter and the pick model) is built from corpus drafts
  of **earlier weeks only** (`AdpBook.table_for`). A draft with no earlier ADP is left out.
* **Projections** are one payload, made at one time. The run takes it on trust, so
  pick `--weeks` that start after the payload was made and end before the season.
  `adp-check` dates a payload (below).
* **Research findings are never used.** The models that write them know how past
  seasons went. The backtest measures the projections-plus-advice pipeline only.
* **The pick model** may have been fitted on some of the replayed drafts. It predicts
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

Two more signs from earlier checks: every skill player is projected for the full
season, and players who missed half of 2025 were projected like their healthy ADP
neighbours.

## Running it

From `backend/`, with the corpus, a trained model folder and the two Sleeper payloads
(season projections and season stats, `/v1/projections/nfl/<season>` and
`/v1/stats/nfl/<season>` with `season_type=regular`; never commit them):

```
ontheclock backtest run --corpus data/sleeper --season 2025 \
    --projections 2025-projections.json --stats 2025-stats.json \
    --weeks 2025-W34:2025-W36 --models data/models --workers 4 --out report.json
```

About two seconds per seat per advice strategy with `--runs 300` on one core (the
odds re-read the whole board at every pick, as the live draft does). `--max-drafts`
and `--time-budget-min` bound a run; a draft that takes over 30 minutes stops the run
with an error instead of hanging it.

## What it does not measure

* **Weekly play.** Scores are season totals in a best lineup ("season best ball"), not
  head-to-head weeks, waivers or trades. A team that drafts well but would have lost
  matchups on weekly swings looks the same as one that would have won.
* **The managers' reactions.** Other teams keep their plans; a real room would react
  to the seat's picks a little.
* **League scoring** beyond reception points and the TE premium (passing touchdowns at
  4 points; the corpus does not keep the full table).
