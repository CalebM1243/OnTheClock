# Keeper calculator

Which of a team's keeper candidates to keep, before a keeper league's draft. Page:
`/app/keepers/` (linked from the draft panel before a keeper league's draft starts).
API: `POST /api/v1/keepers`, `GET /api/v1/keepers/players?q=`. Code:
`backend/src/ontheclock/recommend/keepers.py`, `backend/src/ontheclock/api/keepers.py`,
`clients/src/keepers/`.

## How a keeper is valued

**Surplus** = what the player brings, less what the pick (or money) he costs would
otherwise bring.

* **Snake.** The player's value is what he adds to the team's strength (`TeamModel`,
  the league's lineup, replacement levels before the draft): the pick advice's own
  value. The pick he costs (his round, at the person's draft spot, or the middle of the
  round when it is not given) is worth the expected best player still there: every
  player's chance of lasting to that pick is a normal curve round his place on the
  league format's ADP list (sd = 2 + 0.12 × place, a judgement to tune), and the
  expected best is taken the way the pick advice takes it. The candidate is on that
  board too, so a player who would last to his cost round anyway has no surplus.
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

## Limits and choices (not yet measured)

* Each pick spent is valued alone: keeping a second QB does not make the other picks
  worth less, and other teams' keepers are not taken off the board (the page doesn't
  know them).
* The league is described by its format (teams, lineup, scoring, bench). Platform
  keeper rules (cost = last year's round, minus a round, price + $5...) are the
  person's to apply: the page asks for each player's cost.
* At most 16 candidates and 6 keepers (2,517 sets at 4 keepers; well under a second).

Tests: `backend/tests/unit/test_recommend_keepers.py` (made-up league),
`backend/tests/unit/test_api_keepers.py`, `clients/tests/keepers.test.tsx`.
