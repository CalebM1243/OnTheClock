# Keeper calculator

Which of a team's keeper candidates to keep, before a keeper league's draft. Page:
`/app/keepers/` (linked from the draft panel before a keeper league's draft starts).
API: `POST /api/v1/keepers`, `GET /api/v1/keepers/players?q=`,
`GET /api/v1/keepers/sleeper/{league_id}?user=&roundsEarlier=`. Code:
`backend/src/ontheclock/recommend/keepers.py` (the calculator),
`recommend/keeper_odds.py` + `recommend/keepers_cli.py` (fitting and checking its
numbers), `recommend/keeper_league.py` (reading a Sleeper league),
`backend/src/ontheclock/api/keepers.py`, `clients/src/keepers/`.

## How a keeper is valued

**Surplus** = what the player brings, less what the pick (or money) he costs would
otherwise bring.

* **Snake.** The player's value is what he adds to the team's strength (`TeamModel`,
  the league's lineup, replacement levels before the draft): the pick advice's own
  value. The pick he costs (his round, at the person's draft spot, or the middle of the
  round when it is not given; snake, linear and reversal-round orders all follow
  `domain/draft_order.pick_no_for`) is worth what such a pick really returns: every
  player's chance of lasting to that pick is a normal curve round his place on the
  league format's ADP list, the expected best player still there is taken the way the
  pick advice takes it, and that is put on the scale keeper-league picks really
  returned (both fitted, below). The candidate is on that board too, so a player who
  would last to his cost round anyway has no surplus.
* **Auction.** Surplus in dollars: what a room would pay for him (`money_shares` by
  his ADP place, the league lineup's `PRICE_DECAY`, all teams' money above $1 a spot)
  less his keeper price.

**Together.** Every set of up to `max keepers` candidates (at most one per round) is
valued as a whole: the team's strength with the set kept, less what each pick spent
would have brought. Two quarterbacks in a one-QB lineup are not worth their two
surpluses. An auction set must leave $1 for every other roster spot, and each
player's surplus counts for the share of his strength the lineup still uses with the
others kept. The best set is shown with the next three; each kept player's *gain* is
what the set loses without him.

## The fitted numbers

Fitted with `ontheclock keepers fit` on the crawled Sleeper drafts (2024-25 fitted,
2026 held out; full printout in the project files, `keepers/keepers-fit.txt`): <!-- docs-check: skip -->

1. **Who lasts** (`PLAYER_ODDS`): a player on ADP place *p* goes at a pick drawn from
   a normal curve with mean *p* + 1.01 + 0.029 *p* and sd 7.94 + 0.160 *p* (log loss
   on 2,169,233 held-out pick × player examples 0.411, against 0.501 for the first
   guess, sd 2 + 0.12 *p*, which was far too narrow). Calibrated within about 0.04 in
   every band, keeper leagues included (0.430 on 111 of their drafts).
2. **A pick's worth** (`WORTH_SCALE`, `WORTH_BASE`): the expected best still there is
   put on the scale of the best player keeper-league boards really had left at that
   pick: 0.763 × expected best + 23.59 (least squares on the 2024-25 keeper drafts).
   On 888 held-out 2026 keeper picks: mean error +4.1 (raw −5.9), root mean square
   41.0 (raw 42.9). Raw, it overstates rounds 1-2 and understates rounds 6 on: keeper
   boards leave more value late than independent odds say.
3. **Does surplus predict what keeping gained?** On 3,124 players really kept
   (2024-26), predicted surplus against realized (his real season points less the
   real points of the best-projected player left at his pick): correlation 0.499
   (rank 0.479), against 0.228 (rank 0.327) for the plain "pick less ADP place" rule.
   Gain 0.259, 95% interval [0.123, 0.398] resampling the 138 drafts. Bands of
   predicted surplus below 0 / 0-25 / 25-50 / 50-100 / 100+ realized −5.6 / 32.6 /
   54.9 / 83.9 / 133.5 points (48% / 68% / 79% / 82% / 94% positive): the order is
   right; the realized side's yardstick (one best-projected player left) is itself
   rough, so the levels are not compared.

**Other teams' keepers** are not taken off the board (the page doesn't know them).
Measured instead: real keeper-league boards leave *more* value at a pick than the
independent odds say (point 2), and the worth line, fitted on keeper drafts where
other teams' keepers were gone, already absorbs it. Taking each draft's known keepers
off the board, or shifting places and picks by them, did not improve the fit.

## Reading a Sleeper league

`GET /api/v1/keepers/sleeper/{league_id}?user=&roundsEarlier=` (and the page's "Fill in
from your Sleeper league"): the league's format (teams, lineup, scoring, bench, flex,
tight end premium, kicker, the coming draft's type, reversal round, your slot, budget,
`max_keepers`) and your roster. Sleeper has no keeper prices of its own, so each
player's cost follows the most common rule: the round he was drafted in last season
(the newest finished draft of the league, or of the league it was renewed from, up to
two seasons back) less `roundsEarlier`, never before round 1; in an auction, last
season's price. A player nobody drafted then (a waiver pickup) gets no cost: the page
leaves it blank for the person's own rule. Nothing is kept; the username and ids only
go to Sleeper.

**ESPN** (and Sleeper keepers already set on the board): before a keeper league's
draft the panel's link to the page carries the person's kept picks (`k=cost|name`,
plus `|id` for Sleeper), and the page looks each name up and fills its cost in. ESPN
keepers cost the round they sit in on the board.

## Limits and choices

* Each pick spent is valued alone: keeping a second QB does not make the other picks
  worth less.
* Leagues whose keeper rule isn't "last season's round" (price + $5, round − 2 for a
  second year...) are the person's to apply: every cost is editable.
* At most 16 candidates and 6 keepers (2,517 sets at 4 keepers; well under a second).
  Two calculations run at a time; a third waits at most 5 seconds, then gets a 503.

Tests: `backend/tests/unit/test_recommend_keepers.py` (made-up league),
`test_keeper_odds.py` (fitting, the check and the command), `test_keeper_league.py`,
`backend/tests/unit/test_api_keepers.py`, `clients/tests/keepers.test.tsx`.
