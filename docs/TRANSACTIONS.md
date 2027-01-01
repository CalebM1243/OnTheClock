# Transaction report card

Grades every trade, waiver claim and free-agent add in a league by who really benefited. Shown on the League page, tab "Trades and pickups".

**Method** (`backend/src/ontheclock/transactions/grade.py`). Raw point totals mislead (three bad players for one star is a win for the star's side). For each side of a move, from the first week the move shows in the team's real roster (`live_week`: a player received is newly on it, or failing that a player given is gone, looking no further than a week past the week the site filed; the sealed test keeps the older `effective_week`), compare the lineup a manager could have set from the real roster with the same roster as if the move never happened. Since 23 Dec 2026 (issue #777) starters are picked by each player's average over the weeks he played this season, then paid what they really scored that week (a missing entry or exactly 0 means he did not play: he can't start and the 0 does not enter his average); before, every lineup was set in hindsight by that week's real points, which made a deep bench look far more useful than any manager could make it. Both lineups may start a replacement-level player in any open slot (picked at that position's season-average level, paid that week's), so a spot freed by a many-for-one trade is filled at waiver level. The roster without the move is cut to the real roster's size, dropping its lowest averages (not for a side that only gives players away). The old rule is `hindsight_lineup_points` (the draft grade, and the second figure of `backtest trades`). A side's gain is the sum of the weekly differences. A trade's winner is the side with the larger gain (within 1 point: even). In a league with individual defender spots, a trade that moves a player we don't rate beside ones we do has no winner, adds to no team total and is left out of What if (issue #1657).

**Replacement level**: the lower quartile of points of rostered players who played and sat on a bench that week at that position (free agents are not listed in a league's matchups).

**Limits**: each move is graded alone against "everything else as it was", so chained moves are each credited for the weeks their players were on the roster. Roster limits are not enforced in the counterfactual. Playoff-odds impact is not included. A live season is graded to date.

**Platforms**
- Sleeper: `GET /api/v1/sleeper/leagues/{id}/transactions`, read by the server (about 2 calls per week, kept 10 minutes).
- ESPN: `POST /api/v1/espn/leagues/{id}/transactions` takes a league history (who was on each team each week, points, completed moves; see `transactions/espn.py`), and `GET` returns the kept card. The extension (`espn-league.ts`, `core/espn-history.ts`) reads the history on any ESPN league page, at most every 6 hours: per finished week `?view=mRoster&scoringPeriodId=N` (rosters, slots, actual points) and `?view=mTransactions2&scoringPeriodId=N` (the default view lists only the last two periods). Waivers and free-agent adds come from `WAIVER`/`FREEAGENT` transactions with status `EXECUTED`; a trade shows as `TRADE_ACCEPT` with no items but points (`relatedTransactionId`) at its `TRADE_PROPOSAL`, which lists the exact players. The league's Recent Activity feed (`communication/?view=kona_league_communication` with the page's own `X-Fantasy-Filter`, type-244 messages: one per player moved, with from/to team and player id) lists every trade, and is what the reader uses first; the week is that of the executed accept within a day of the topic (a trade of the still unread current week has none and is left out until that week is read). A trade the feed lacks but whose proposal was kept is added; trades are never guessed from rosters when the feed was read. It gave all 31 trades of the league checked, 16 Dec 2026. If the feed can't be read, trades are taken from proposals: ESPN keeps only some of these (8 of 25 completed trades in the league checked, 16 Dec 2026), so a trade with a kept proposal is taken from it; the rest are found from who moved between teams in a period that has an accepted trade (players picked up on waivers are excluded) and a swap where one team got nothing back is left out, as it is a piece of a bigger one. Team names come from `mTeam` (`name`, else location + nickname) and are sent with the history (never manager names). Shapes checked on a real league, 16 Dec 2026.

**Where to open it**: the League page, `/app/league/` on the server (linked from the dashboard's footer), tab "Trades and pickups".

ESPN numbers matchups, not weeks. In a league with matchups longer than a week the history carries `matchupWeeks` (matchup -> its weeks): opponents, the end of the regular season and a trade's effect on a matchup follow it, and a matchup counts once all its weeks are in.

A player who left every roster counts with 0 points after he left (free agents are not in a league's matchups). Grading is capped at 800 moves per ESPN history and runs one at a time.

Two inferred trades between the same pair of teams in one week are shown as one trade. Past 800 moves the oldest-listed pickups come first and later trades are cut.

## Lately (issue #2045)

`GET /api/v1/{sleeper|espn}/leagues/{id}/activity` (`api/activity.py`, `transactions/activity.py`): the newest 60 adds, drops and trades. Only completed moves; a lost claim is left out.

- Sleeper: the finished weeks as the report card read them, plus one read of the running week's transactions, kept 2 minutes. Each move has its time; a claim has its price where waivers go to the highest bid.
- ESPN: the moves of the kept history. It has each move's week but no time, no price and no commissioner changes, and reaches only the finished weeks.

## The page (12-16 redesign)

The trades tab shows a leaderboard, two charts (net points per team; the running total week
by week from each side's `trail`) and trade cards with player headshots. Headshots are
loaded by the visitor's browser from `sleepercdn.com` (Sleeper ids) or `a.espncdn.com` (ESPN
ids), the only hosts the dashboard's CSP `img-src` allows besides itself; pictures are sent
with no referrer, are decorative (names are written beside them) and fall back to initials.
Defenses have no picture. `tests/e2e/trades-fixture.mjs` holds an invented league used by the
accessibility check.

## Manager profiles

League page, tab "Managers" (`transactions/profiles.py`, `clients/src/league/Profiles.tsx`): one card per team from the same data the moves are graded on. Trades (count and net lineup points), pickups (waiver and free-agent adds, and the share that added lineup points), biggest drop regret (a dropped player's points for other teams, at least 25), and lineup accuracy and the points left on the bench (taken from the Lineup regret tab's own numbers, `lineup_regret` over the same regular-season weeks, so the two tabs always agree: a starter's real score counts, a negative one included; a week whose lineup the platform didn't send is not judged; issue #814). Badges (trade machine, trade shark, fleeced, wire hawk, waiver sniper, sharp lineups, lineup slips, drop regret) go only to a clear, untied leader past a minimum (3 trades, 4 pickups, 5 trade points, 25 regret points, a 50% hit rate for the sniper, 2 points of lineup efficiency from the median, which needs at least 4 teams with known lineups). Teams are labelled by team name only; no account or manager names are read or kept. Draft tendencies (PR 147's habits) are not here yet: they need the league's past drafts, which this card does not carry.

## Season recap (league page, "Season recap" button)

`clients/src/league/recap-text.ts` turns optional section data into award cards (`buildAwards`),
and `Recap.tsx` shows them, with copy-as-text only (no public link). Teams are display names.
Once the season is over the page is `RecapEnd.tsx` (issue #3178): how the person's own season
ended (`recap-end.ts`), their awards, the league's, then rows to every other page about the
season, only those the league has. One Share button opens the picture and the text. A page opened
from there leads back to it: a page under More by what `useOpenTab` remembers, a page of its own
by `#from-recap` in its address (`site/PageBack.tsx`).

Each input is optional and an award with no data is skipped:

- `transactions`: the existing `TransactionCard` (best/worst trade, best pickup, market, busiest).
- `bench`: `{team, pointsLeft, winsCost}[]` (most points left on the bench).
- `luck`: `{team, wins, expectedWins}[]` (luckiest and unluckiest).
- `draft`: `{team, player, round, surplus}[]` (steal and bust; surplus = points vs slot expectation).
- `teamName(n)`: display name for a transaction card team number.
- The recap names teams with the card's own `teamNames` (PR 291), falling back to "Team N". Best and worst trade are the highest and lowest single-side gain across all trades.

**Lineup regret** (`transactions/regret.py`, League page tab "Lineup regret"). Each week and team, the best legal lineup from the players the team held (real points, the league's own slots, no replacement fill) against the lineup it started; the gap is the week's regret, summed per team. A **lost win** is a week the team lost but the best lineup would have beaten the opponent's real score (strictly more). Only regular-season weeks count (the schedule's `regular_weeks`; playoffs leave out the teams that missed them), and lost wins need the schedule (ESPN: the extension's `games`; absent: leaderboard without lost wins). It is a hindsight bound: it ignores game locks at kickoff and that nobody knows who will score. Rides on the same card as the trade grades (`regret` in `TransactionCard`). Each costly week also sends its players (`benchedPlayers`, `startedPlayers`: id, position, NFL team, points), so the page can show who sat and who played as faces; a kept answer without them is read from its words and draws letters (issue #1441).

## What-if standings

On the same tab, "What if the trades never happened?" replays the league's head-to-head schedule (`backend/src/ontheclock/transactions/whatif.py`, `clients/src/league/WhatIf.tsx`). Each week's score is the team's real score plus a per-trade effect: its best lineup from the roster with the trade undone minus its best lineup from the real roster, the same lineup method as the grades. With every trade on that is exactly the real score, so the real record falls out as a check; "No trades" takes every trade back; any trade can be switched off on its own. Each trade lists who it changed wins for and whether it moved anyone into or out of the playoffs (the top `playoffTeams` by wins, then points scored).

For a team-week touched by trades the server sends a table of effects for every combination of undone trades (exact, since two trades can compete for one lineup slot). Every trade a team made up to a week stays in play for that week, since undoing it still changes the roster; when that is more than 5, the 5 that move the week's lineup most get the exact table and each other one's own effect is added when it is switched off, so every trade can be switched but such combinations are approximate (the page says so), so toggling is arithmetic in the page with no new request. Only two-team trades can be switched off (a trade among three or more teams always counts as real; ESPN and Sleeper trades in practice are two-team). Undoing a trade assumes the players a team gave would have stayed on its roster, even if the other team later traded or dropped them. Regular season only (weeks up to `regularWeeks`); ties in the standings are broken by points scored, which may differ from the league's own tiebreaker.

Leagues that also play the weekly median (Sleeper `league_average_match`, ESPN's extra win for the top half, `medianGame`) get that second result too, from the *changed* scores of all teams that week, so taking back a trade can move the median and flip a third team's result (the same rule as the playoff odds). Only weeks in which every team has a score count. The answer then carries `median` (the weeks, and the scores of teams without a game).

Schedule sources: Sleeper from the matchups already read (teams sharing a `matchup_id`, `playoff_week_start`, `playoff_teams`); ESPN from one extra extension read, `?view=mStandings` (`schedule[]` with each side's `totalPoints`; the same view the capture script reads), plus `scheduleSettings.matchupPeriodCount` and `playoffTeamCount` from the settings already read, sent as `games`, `regularWeeks` and `playoffTeams` on the history. The same read gives `pairings` (unfinished regular weeks, no scores), used only by the playoff odds (docs/PLAYOFF_ODDS.md). An older extension sends none of these and the section is left out.

## Draft vs reality

League page tab "Draft vs reality" (`GET /api/v1/{sleeper|espn}/leagues/{id}/draft-report`, code `transactions/draft.py`). Grades a finished draft against what the players really scored.

- **A pick's value**: each team's draft class is a roster of its own (open slots filled at replacement level, as above). Each played week the class fields its best lineup by the real points; a pick is worth the sum over weeks of `lineup(class) - lineup(class without him)`. Trades, drops and waivers after the draft don't change who gets the credit. A bench player who never starts is worth 0; a handcuff is worth what he scored while the starter was out.
- **Expected value**: a local straight-line fit (tricube weights, never below 0) of value against slot across the league's whole draft. A pick's *over expected* is value minus the curve; a team's total is the sum over its picks. Keeper picks sit outside the curve and totals.
- **Not rated**: a player known to play another position than the six we rate (an individual defender) is listed with `unrated`, and left out of the curve, the totals, best and worst picks, steals, busts and round bests; a team that drafted nobody else has an empty `grade`. A player whose position nobody gives counts as a pick that returned nothing (on ESPN, one cut before week 1: the history only describes players who were on a roster). A player whose listed position is another one takes the first of his fantasy positions a lineup has (a cornerback who also plays receiver is a receiver, a fullback a running back).
- **Auctions**: the slot is the rank by price (ties by nomination order); "rounds" become tiers of one team's worth of players.
- **Grades** are relative to the league (z-score of the team totals: A+ from 1.5 SDs up, B at the average, F below -1.5), so an average draft is a B. Hindsight only.
- **Sleeper**: read by the server with the report card (shares its season read; the finished draft's picks come from `/league/{id}/drafts` and `/draft/{id}/picks`). **ESPN**: the extension adds `draft` (team numbers and player ids, prices for an auction; no member ids) to the history it already sends, read from `?view=mDraftDetail` (auction told by the league's `settings.draftSettings.type` or prices on the picks). The pick fields (`overallPickNumber`, `roundId`, `teamId`, `playerId`, `bidAmount`, `keeper`, `drafted`) match a real 12-team snake league's capture (PR 332); an ESPN auction draft is not yet checked.
- **Faces**: a pick carries `playerId` and the NFL team (`club`, Sleeper only). Both are left out when unknown, and the page then draws the player's letters.

A league with no trades (issue #1452): What if says there is nothing to undo and leads to the Trades tab, unless the card says `tradesClosed` (trades off, or past the league's deadline); Trades and pickups opens with the pickups.

## Past drafts (issue #2715)

`GET /api/v1/sleeper/leagues/{id}/past-drafts` gives every finished season's draft with what
each pick went on to do. The drafts are read when asked (`adapters/sleeper/history.py`, five
seasons at most) and kept in memory for an hour. A past season has no weekly lineups kept, so
`transactions/past_drafts.py` values a pick as season points over a replacement at his
position, from the season table of the player view, against the same slot curve as above.
Managers are named only while they are in the league.

`GET /api/v1/espn/leagues/{id}/past-drafts` does the same for the past drafts the person shared
from the ESPN page, and only for that account. A league is shown only when its drafts were shared
under the second wording of the consent box (or later), which says they are shown back. The
columns are named from the extension's last read of the league page, held in memory by keyed
hash; before that they read "Draft spot N". An ESPN player Sleeper doesn't know is not rated.

## Team names on Sleeper leagues (issue #752)

Sleeper's rosters carry no names, so every League tab used to say "Team 7" on Sleeper. One helper, `adapters/sleeper/team_names.py`, now reads the league's `/users` list and maps each roster to the name its manager gave the **team** (`metadata.team_name`; the owner first, then co-owners). A team without a name has none and the pages say "Team N". These answers never hold the manager's own display name: only the "Which team is yours?" list shows it ([issue #1707](https://github.com/CalebM1243/OnTheClock/issues/1707)). Names are cut at 60 characters and shown as text only.

Every route that sends names uses the helper (power rankings, the transactions card that feeds Trades and pickups, What if, Lineup regret, Luck, Season recap, Managers and Draft vs reality, rivalries, playoff odds): one extra `/users` call per league read, none where a route already read it. A failed `/users` read gives no names, never an error. The clients label teams with `league/names.ts` (`teamLabel`, `teamLabelFor` for the " (you)" mark where the tab knows the person's team: playoff odds, and the rivalry tab's picked team). An answer with no `teamNames` (older server, kept copy) still opens, with "Team N". ESPN rivalry and playoff-odds answers send no names yet. The trade analyzer (and so the Lineup tab's opponent) and the guillotine view use the same helper; they used to fall back to the manager's display name.


## Grading with lineups a manager could have set (#777, 23 Dec 2026)

Hindsight lineups were too hard on the team that gives more players in an uneven trade. Measured on 2,754 accepted trades (1,114 uneven) of the 2022-2025 tune parts, points a week for the side giving more players (half the gap between the sides, 95% ranges over leagues):

| How the starters are picked | Side giving more | Same winner as lineups set by what was known then |
|---|---|---|
| In hindsight (before) | -1.86 [-2.20, -1.48] | 79% |
| By each player's season average, paid by his real points | -0.32 [-0.66, +0.04] | 81% |
| The same, and both rosters the same size (now) | **+0.09 [-0.26, +0.47]** | 81% |

The named winner changes in about 15% of trades; pickups (8,738 one-in-one-out moves) average +0.99 a week instead of +0.85. Managers' real lineups caught about none of the extra points hindsight promises (4,051 uneven trades). An honesty fix, not an edge. Left as they were: `best_lineup_points` (lineup regret and lineup accuracy are hindsight on purpose) and the draft grade. What-if standings use the same rule, including when the roster is cut (only when the trades undone bring that team a player), so with every trade on it is exactly the real score.

Check in this PR (2025 tune part sample, 377 uneven trades up to 3 a side without picks, script in the project files under swarm-1222/trade-honest/card-fix): side giving more, hindsight -1.56, now +0.41 a week. On the larger run of 1,418 uneven 2025 trades: hindsight -1.42 [-1.73, -1.12], now +0.36 [+0.06, +0.66]. The range stays above 0, so a small lean toward the side giving more is left in 2025. The one-time 2026 test (#247) does not read this grade: `backtest/in_season/` uses `trades/backtest.py`, which keeps the hindsight figure for its second number (`grade_move(..., hindsight=True)`).

## Your season in one minute (issue #3049)

The Off-season tab's card splits the difference between your starting points and the
champion's (second place's when you won) into draft, keepers, players already on the team,
pickups, trades and lineups (`transactions/season_gap.py`, `league/season-gap.ts`). Each
week's best legal lineup in hindsight is split by how each player came (as in "How teams
were built"); "lineups" is the difference in what was left on the bench, so the parts add up
to the difference in points scored. Regular season, kickers and defenses included; a move
nothing explains counts as a pickup. There is no card without a draft, in a best ball or
guillotine league, or before there is a champion.

Each row opens its page (Draft vs reality, Trades and pickups, Left on your bench), and the
sentence on the schedule opens Luck. The list further down then leaves those pages out and is
called "Your league" (`looksLeft` in `league/OffSeason.tsx`, #3199); without the card it is whole.

### Goals for next season

Under the card, up to three goals are offered from the parts where you stood in the lower
half, each with its number (`league/goals.ts`), and kept with the account
(`/api/v1/goals/{league}`). The draft goal is shown on the Draft page in August, the others
on This week once the next season has a week played, each with how it stands. A renewed
ESPN league keeps its number, so they carry over; a renewed Sleeper league's goals are moved
when you go to it.
