# Keeper calculator

Which of a team's keeper candidates to keep, before a keeper league's draft. Page:
`/app/keepers/` (linked from the draft panel before a keeper league's draft starts).
API: `POST /api/v1/keepers`, `GET /api/v1/keepers/players?q=`,
`GET /api/v1/keepers/sleeper/{league_id}?user=&roundsEarlier=`,
`GET /api/v1/keepers/sleeper/{league_id}/everyone`,
`GET /api/v1/keepers/espn/{league_id}/everyone`. Code:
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
  pick advice takes it, and that is scaled to what such a pick really adds to a finished
  team (both measured, below). The candidate is on that board too, so a player who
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
2. **A pick's worth** (`WORTH_SCALE`, `WORTH_BASE`): 0.62 × the expected best still
   there. Measured by replaying real keeper drafts with a player kept and with him
   thrown back and the pick used (next section). `keepers fit` still prints the line
   from the expected best to the best player really left (0.763 × + 23.59); that is a
   check on the odds, not the pick's worth.
3. **Does surplus predict what keeping gained?** (Measured with the pick's worth used
   until December 2026, 0.763 × + 23.59.) On 3,124 players really kept
   (2024-26), predicted surplus against realized (his real season points less the
   real points of the best-projected player left at his pick): correlation 0.499
   (rank 0.479), against 0.228 (rank 0.327) for the plain "pick less ADP place" rule.
   Gain 0.259, 95% interval [0.123, 0.398] resampling the 138 drafts. Bands of
   predicted surplus below 0 / 0-25 / 25-50 / 50-100 / 100+ realized −5.6 / 32.6 /
   54.9 / 83.9 / 133.5 points (48% / 68% / 79% / 82% / 94% positive): the order is
   right; the realized side's yardstick (one best-projected player left) is itself
   rough, so the levels are not compared.

**Other teams' keepers** are not taken off the board (the page doesn't know them).
Taking each draft's known keepers off the board, or shifting places and picks by them,
did not improve the fit of who lasts.

## Keep or throw back, replayed

What the calculator is for, tested directly (December 2026). In 80 real Sleeper keeper
drafts (2024 to 2026; none of the sealed ones), each team's kept players were thrown back
one at a time, all together, and as the calculator said. A player thrown back leaves the
board at a pick drawn from the fitted odds, so the team can draft him again if he lasts.
The rest of the draft is drafted by the pick advice (without odds), against the other
teams' real picks. The finished teams are compared by projected strength and by real
season points (lineups set by projections, empty slots from free agents).

The scale was chosen on 38 of the drafts (508 kept players; 0.60 to 0.63 whichever season
was left out; a base, a weight on the player's own value and a weight on the round did
not help; script `lin.py kd-24t.jsonl kd-25t.jsonl kd-26t.jsonl`, row "marg - b raw", in
the project files under "swarm-1222/keepers"). The other 42 drafts (2025 and 2026; 402 teams, 781 kept players) were then
used once:

| On the 42 drafts | Before (0.763 × + 23.59) | Now (0.62 ×) |
|---|---|---|
| Predicted gain less the finished teams' projected difference | −31.2 | +0.4 |
| Root mean square of the same | 42.1 | 29.8 |
| Kept players it says to throw back | 54% | 19% |
| Real points those players had added | +11.7 | −18.1 |
| Teams it tells to keep fewer than they did | 280 | 122 |
| Real points gained by following it, those teams | −20.7 [−31.2, −10.4] | +18.2 [+0.8, +35.1] |

Over all 402 teams the new scale's choice beats the old one's by 20.0 real points a season
[+11.8, +28.8] (95%, resampling drafts), in both seasons (2025 +32.2, 2026 +12.9). Most
of that is no longer throwing back players who help: against simply keeping everyone the
managers kept, the new scale gains 5.5 [+0.3, +11.6] (2025 +7.2 [-4.6, +20.3], 2026
+4.5 [+0.1, +9.5]).

**Choosing from last year's roster.** In 31 of the 2025 and 2026 drafts, both parts, the
same league's draft a year earlier is in the data and its cost rule (last year's round
less 0 to 3) can be read off the real keepers. The calculator chose from the players each
manager had drafted then, up to the most any team in that league kept. Over 330 teams,
against what the managers really kept: the new scale +27.1 real points [+12.2, +40.9],
the old one +5.6 [-10.0, +20.7]. This is an upper bound: some players it chose may have
been dropped, traded away or barred by a league rule the data doesn't show.

Why the old line was wrong: it priced a pick at the best player left on the board, taken
alone. A finished team gets less from one more pick than that, because the picks after it
fill much of the hole it would leave.

Limits: a player thrown back returns to the board until a pick drawn from the
calculator's own odds, not from what a room really did. The drafts that chose the scale
and those that confirmed it are different drafts of the same seasons. There are only two
seasons of real points, and players kept in many leagues are the same players, so the
intervals are somewhat narrow. The auction side of the
calculator is not tested (three auctions with keepers in the data).

## The league the page asks about

The format comes from "Your league", the one record every draft prep page shares
(`ontheclock.setup.v1`, `clients/src/site/league-setup.ts`, edited in the bar at the top
of the page): teams, scoring, lineup, flex and bench spots, draft spot, snake or
auction, budget, passing touchdown (and the lineup spot by spot when the starters are not
the usual ones: `slots`, `passTd` on the request). A draft spot that isn't known stays empty and is left out of the
request. The page keeps only what a keeper league adds, in "Keeper rules"
(`ontheclock.keepers.extras.v1`): the most keepers, snake or linear rounds and the
reversal round. A link from the draft panel (`?teams=10&type=auction...`) names its own
format, which is used for that visit only: changing anything in the bar goes back to the
saved league. The old page's saved format is still read (its rules, its league fields
through "Your league"), never deleted.

## Reading a Sleeper league

`GET /api/v1/keepers/sleeper/{league_id}?user=&roundsEarlier=` (the page's "Read my
keepers from Sleeper", which also puts the league into "Your league"): the league's format (teams, lineup, scoring, bench, flex,
tight end premium, kicker, the coming draft's type, reversal round, your slot, budget,
`max_keepers`) and your roster. While no new draft is set up, the type and budget are
the last finished draft's, so an auction league stays an auction. Sleeper has no keeper prices of its own, so each
player's cost follows the most common rule: the round he was drafted in last season
(the newest finished draft of the league, or of the league it was renewed from, up to
two seasons back) less `roundsEarlier`, never before round 1; in an auction, last
season's price. A player nobody drafted then (a waiver pickup) gets no cost: the page
leaves it blank for the person's own rule. Nothing is kept; the username and ids only
go to Sleeper.

**In one tap.** When "Your league" (or the League page) names a Sleeper league and a username
is known, the empty list starts with "Fill in my players" (`clients/src/keepers/FillIn.tsx`,
`known-league.ts`). `/app/keepers/#fill` does the same on opening; nothing else reads Sleeper
before a tap. A read only replaces a list that was read and not touched since: otherwise the page
asks first, and "Keep my list" changes nothing. A read that gives nobody changes nothing either.

**What the prep pages don't count** is named, not dropped: `scoringLeftOut`
(`receptions`, `first_downs`, `carries`, `yardage_bonuses`, `quarterback`), with
`catchPoints` when a catch pays something other than 0, 0.5 or 1. `leagueTeams` and
`leagueBudget` are the league's own numbers, sent only when `teams` or `budget` were cut.
The page says all of it after filling "Your league"; the live draft uses the full scoring.

**ESPN** (and Sleeper keepers already set on the board): before a keeper league's
draft the panel's link to the page carries the person's kept picks (`k=cost|name`,
plus `|id` for Sleeper), and the page looks each name up and fills its cost in. ESPN
keepers cost the round they sit in on the board.

## What the others will probably keep

`GET /api/v1/keepers/sleeper/{league_id}/everyone?user=&roundsEarlier=&maxKeepers=`
(`recommend/keepers_everyone.py`, #2147), asked for with a tap on the page under your own
result. Every team's roster gets the costs your own gets, and the calculator above finds
its best set. It is a guess: people keep their favorites.

* **Candidates** are those the page offers for your team: a projection and a cost, the
  most projected 16. A player nobody drafted last season has no cost and is not guessed.
* **Picks.** Each team's own draft spot, and traded picks: a round a team traded away is
  one it can't keep at; with two picks in a round the later one is spent.
* **Named keepers** (the roster's `keepers`, or keeper picks already on the draft board)
  are in every set and shown first. One without a cost or a projection still takes one of
  the places. Once the draft has started, only the named ones are shown.
* **"Likely" or "maybe"** by what the team's best set loses without him: 15 points or more
  (5 dollars in an auction) is likely. These two numbers are chosen, not fitted.
* **Rules.** One rule for every team: the person's "rounds earlier" and, where the league
  doesn't say or the person set another, the most keepers. Yearly raises and limits on how
  long a player may be kept are not counted: Sleeper doesn't say them.
* **Back in the draft:** the 20 players on no team's list who go earliest on the ADP list of
  the league's format.
* Each team's result is kept in memory for an hour, one worker a league at a time, and it
  stops between teams when the page is left. Dynasty leagues are not covered.

**ESPN** (#2279): `GET /api/v1/keepers/espn/{league_id}/everyone?roundsEarlier=&maxKeepers=`
(`recommend/keepers_espn.py`) runs the same calculation on the rosters of the extension's
last read, with costs from the last finished draft, whose year the page shows. The most
keepers is ESPN's number where the extension sent it, else the page's. A player picked up
after that draft has no cost and is not guessed; one with no match in the player list is left
out and counted. Before the league drafts, a team holding no more players than it may keep
has named them. Without a past draft or the league's scoring the page says so. Nothing is kept
on the server but the hour's answers.

## Kept players on the cheat sheet

Before a keeper league's draft the cheat sheet marks the players the league says are kept, and
the person's own as this page last advised (`clients/src/cheatsheet/kept.ts`). They stay in
their tiers, marked, and are left out of the picks and the money plan. In an auction each of
your own takes his keeper price and a spot out of the money plan until the draft holds him. In a snake draft each of
your own takes the later pick of his round. Once the league lists one of the advised players,
its word goes for the rest. Display only: no number or order changes.

## Limits and choices

* Each pick spent is valued alone: keeping a second QB does not make the other picks
  worth less.
* Leagues whose keeper rule isn't "last season's round" (price + $5, round − 2 for a
  second year...) are the person's to apply: every cost is editable.
* At most 16 candidates and 6 keepers (2,517 sets at 4 keepers; well under a second).
  Two calculations run at a time, one for each account; an account may have three running
  or waiting, and a fourth gets a 429.

Tests: `backend/tests/unit/test_recommend_keepers.py` (made-up league),
`test_keeper_odds.py` (fitting, the check and the command), `test_keeper_league.py`,
`backend/tests/unit/test_api_keepers.py`, `test_keepers_espn.py`, `clients/tests/keepers.test.tsx`.
