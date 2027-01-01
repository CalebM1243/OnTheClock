# Waiver helper

The in-season waiver helper (plan approved December 2026: the "Waiver wire helper:
architecture and plan" doc linked from the project). It ranks add/drop moves (and FAAB
bids) by how much each raises a team's rest-of-season value. It is read-only: it never
submits a claim. Advice changes ship only with a measured gain in the backtest below.

Build order: the backtest data and harness first, then the League page on the dashboard.

## Backtest data: past league seasons

A fair backtest replays real leagues week by week, lets the helper run one team's
waivers instead of its real manager, and settles every contested player the way the
league really did (a rival's real $18 bid beats any bid of $18 or less). That needs, for
many real leagues, every week's lineups and points and every add, drop, claim and bid.

The draft corpus can't supply them: it keeps league ids only as hashes. So
`ontheclock sleeper seasons` crawls them separately:

```powershell
# On the PC (the cloud can't reach Sleeper), or as a queued job (`sleeper seasons`):
backend\.venv\Scripts\ontheclock.exe -v sleeper seasons --seed CalebM1243 `
    --season 2025 --seed-draft-season 2026 --seed-draft-season 2027 `
    --out data\sleeper-seasons --max-hours 12 --max-seasons 5000
```

It walks people the way the draft crawl does: a seed user's leagues for each season,
then the managers of every league it keeps, and so on. A seed with no league in those
seasons (an account that only runs mocks: the first PC run, 15 December 2026, ended
after one call) needs `--seed-draft-season`: the people who drafted with the seed in
that season's drafts, mock rooms included (at most 50 drafts a season, one picks call
each), are visited first. A league is kept when it is
finished (`status: complete`), redraft or keeper (`--include-dynasty` adds dynasty),
not best ball (`--include-best-ball`), and has 8 to 16 teams (`--min-teams`,
`--max-teams`). For each one it reads:

| Endpoint | Kept as |
| --- | --- |
| `/league/<id>` (from the user's league list, no extra call) | settings (every numeric one: waiver type, FAAB budget, waiver day, playoff weeks, trade deadline), lineup slots, scoring |
| `/league/<id>/rosters` | per team: hashed manager, final roster, wins, losses, points, FAAB used, waiver position |
| `/draft/<id>` and `/picks` | the draft: pick, round, team, player, auction price, keeper |
| `/league/<id>/matchups/<week>` | per week and team: matchup, points, starters, roster, each player's points |
| `/league/<id>/transactions/<week>` | every claim (won and lost, with its FAAB bid), free agent add, trade (with FAAB sent and the number of draft picks) and commissioner move, with the minute it was made and took effect. Pending claims are left out |

Weeks run to the league's last scored week (`last_scored_leg`, at most `--max-week`).
A full season costs about 40 calls; at the default 600 calls a minute that is about 15
seasons a minute. Every run writes a new shard (`seasons-*.jsonl.gz`); a rerun into
the same folder resumes (one rosters call per stored league, to keep walking).

**Privacy.** Stored like the draft corpus: league and manager ids are salted hashes
(the same corpus salt, so a manager can be linked across both), teams are roster
numbers, and nothing else that names a person or league is read (league and team
names, transaction notes, who proposed or accepted a trade). Players are NFL players'
public ids. Times are kept to the minute, including the minute each draft started
(`start_min`, from Sleeper's `start_time`, else `created`). Logs and summaries have ids redacted.
Forgotten accounts and leagues are never kept, and `sleeper forget ... --corpus
data\sleeper-seasons --out data\sleeper-seasons-v2` writes a copy without them (it
recognises season shards by name). Format: `ontheclock.inseason.seasons`.

**What it can't see.** Sleeper keeps no old injury news: the injury status in an old file
is the day it was downloaded, so it is never read.
nflverse does publish each week's official injury report (final status and practice level)
and weekly roster (reserve, practice squad, with Sleeper ids), which the `reports` news
mode below reads. What still can't be replayed: news that is not in those two tables (a
role change, a coach's remark), and each week's projections as they stood before the
game (see "Sleeper's own weekly numbers" for what its saved ones are). The server's
in-season captures (docs/CAPTURES.md) keep real dated projections and injury status from
December 2026 on, for later replays.

## Sleeper's own weekly numbers (`--week-projections`)

The live pages use Sleeper's projection for the week being played. With
`--week-projections DIR` (files `<season>-w01.json` ..., in each league's scoring) the
replay does too, instead of its own estimate; later weeks are unchanged. It needs the
`nflverse fetch` folder for the injury reports, whatever `--news` is. The files are
private research data and are never committed.

**Do they hold hindsight?** Not that we found (issue #337, 22 December 2026): copies saved
before kickoff in 2026 by a public repository match the same weeks read later (week 2:
88% identical, mean change 0.06 points, same error against results), and players hurt
during a game are not marked down. They have not yet been checked against the server's
own dated captures. **They do know the inactives** (99.5% of inactive players read 0), so
they are what was known at kickoff:

* Lineups and the look before Sunday read them as they are.
* Claims (Wednesday, and the second look) do not read them: a number saved at kickoff
  already shows Friday's injury news (a backup's number rises once the starter is ruled
  out), so claims take our own estimate. The live page shows a midweek number, which we
  have no copy of and which knows more than our estimate, so the live helper lies between
  this and `--claims-read-kickoff`.
* `--claims-read-kickoff` is that upper bound, and too kind: claims read the kickoff
  number, except a 0 for a player whose team plays and who was not ruled out.
* 2021 is warned about: worse numbers in weeks 8 to 15, and 6% of inactive players still
  have one.

**What they change (23 December 2026).** 2025, tune part, the first 200 leagues (2,207
seats), `results` news. Helper less real managers, points a week, 95% with leagues and
players resampled (these ranges and the older ones in this file are too wide, see "Ranges"
below):

| | Our estimate | Sleeper's number | Claims read the kickoff number (too kind) |
|---|---|---|---|
| All managers | -6.09 [-12.43, +0.99] | -1.45 [-6.40, +3.98] | +0.88 [-3.10, +4.75] |
| Active managers | -8.05 [-14.79, -0.23] | -3.40 [-8.59, +2.36] | -0.98 [-5.03, +3.63] |
| Helper less no moves, all | +4.80 [+0.40, +10.67] | +4.91 [+1.12, +9.13] | +7.24 [+3.56, +11.22] |

The gain over the first column is lineups: with `results` news our estimate doesn't know
the inactives, and Sleeper's number does at kickoff, as a real manager does. With
`--news reports --second-look` and the league's IR slots (PR #694) Sleeper's number gives
-1.85 [-6.93, +3.82] against active managers and +0.06 [-4.66, +5.13] against all. So the
helper is about level: neither side is shown to be ahead, and the middle estimate against
active managers is behind. One season, tune part only.

The first figure published for this (-0.98 against active managers, PR #688) let claims
read the kickoff number.

**`ontheclock backtest lineups`** asks the lineup part alone: the best lineup by the week's
number against the one each real manager set. Its range resamples leagues and players, and
each swapped start counts against the player's own number for that week. Until 23 December
2026 it counted against an average starter at the position, which made the range too wide
(1.3 to 1.7 times in made-up seasons where the right width is known; now 1.2 to 1.3 times,
so still on the careful side). The averages did not change. On real 2022 to 2025 rosters
of active managers the range against the manager shrinks by about an eighth.

## The backtest

```powershell
ontheclock backtest waivers --seasons data\sleeper-seasons --season 2025 `
    --weekly-stats weekly-stats --projections 4-com-projections-2025-season.body.json `
    --part tune [--news inactives] [--strategies nothing,simple] [--seats 4] [--out report.json] `
    [--exclude data\sleeper-seasons-test2]

# With injury reports and a second look before Sunday:
ontheclock nflverse fetch --out data\nflverse --seasons 2025 `
    --tables injuries weekly_rosters schedules
ontheclock backtest waivers ... --news reports --second-look [--nflverse data\nflverse]
```

Each chosen seat of each league is played by every strategy and compared with what
its real manager did, seat by seat (same league, same rivals, same draft). Package
`ontheclock.waivers`.

**What a replay keeps real.** Every other team keeps its real roster, lineup, claims
and bids each week. The seat starts from its real draft, never trades, and its waivers
and lineups are run by the strategy. Only these change for the rivals: a player the
seat holds is not on a rival's roster (if he was a rival's starter, the rival's best
bench player of the same position, chosen with hindsight, plays instead), and a
contested claim is settled by the rival's real claim in that run: in a FAAB league
the seat must bid more (ties lose); in a waiver-order league any rival claim in the
same run beats the seat. A player is free at a run when no team, the seat's real
manager included, held him at the end of the week before: a player the real manager
added stays his while the real manager kept him, so the replay can't wait for proof
and add him later for nothing (and a draftee the replay dropped can't come back while
the real manager still had him). Two simplifications remain, in opposite directions:
the hindsight bench sub above favours the rivals, and a rival who loses a contested
player to the seat does not fall back to another claim (it keeps only the claims it
really filed), which favours the seat. Which week's games a run comes before is read from the data
(`waiver runs:` line), since Sleeper's filing week (`leg`) is not documented.

**IR slots** (issue 689). In `reports` news the seat has its league's IR slots
(`reserve_slots`), by the rules of the live page (`ontheclock.waivers.ir_slots`). A
player may go there if the official status allows it: reserve (which covers PUP)
always, Out and Doubtful where the league's setting does, Questionable never. Claims on
Wednesday read last week's status (a team on its bye files no report, so the week
before it stands), the second look and the lineup this week's. He is moved only to make
room for an add, and a player not on reserve only if he is less than even to play. When
his status no longer allows it he takes a roster spot again, from the cheapest drop if
the roster is full and nobody else may go. Other news modes know no official status and
use no IR slot, and leagues without IR slots replay exactly as before. The `simple` rule always offers a drop, so it never
uses an IR slot: "helper minus simple" now holds what the slots are worth as well. Two limits:
nflverse does not mark suspensions, `NA`, `COV` or `DNR` apart, so those count as
reserve or not at all; and runs made before this gave the seat no IR slot while the real
managers used theirs, so their results against real managers lean against the app.

**No future knowledge.** A strategy decides week `w` from the preseason projections
(a payload taken before week 1), the games of weeks before `w`, and the schedule
(which teams play), plus in `reports` news the reports named below. Its expected points for a player are his points per game times
his chance to play, both from the fitted in-season estimate (`form`, see "In-season
projections" below; `--estimate simple` replays the first one: the projection worth 4
games plus real points, 0.92 / 0.25 to play by his last game). Three news modes:

* `results` (default): the chance to play comes only from games (the run of team
  games he missed, the share he played, how far ahead; 0 on a bye).
* `inactives`: the strategy knows this week's gameday active list (Sleeper's
  `gms_active`), as if all injury news were read at once. It does not know who gets
  snaps: an inactive player won't play, and an active one plays 95.6% if he played
  his team's last game, 11.4% if he was dressed but unused (a backup), 72.9% if he
  was inactive (fitted on 2024; script `active_fit.py` in the project files). Seasons
  whose stats have no active lists are refused in this mode. Before 12-16 this mode
  read who actually played, which leaked results: the `inactives` numbers in the
  12-15 sections below (40 test-crawl leagues) predate the fix and overstate the
  mode. Real news is noisier, so `inactives - results` is an upper bound on what
  reacting fast to news is worth.
* `reports` (`ontheclock.waivers.reports`): the official injury report and weekly roster
  status. Wednesday claims read them through last week only; the second look and the
  lineup read this week's too. The roster file's active/inactive split is the game-day
  inactive list, which nobody has at either time, so both are read as "on the roster".
  Byes come from the schedule. The chance to play is logistic, fitted on 2020-2024
  (`ontheclock backtest chance-fit`, which prints the constants): this week from status x
  practice level, on the roster / reserve / other, games missed in a row and share of
  games played; weeks ahead from the state (weeks on reserve, ruled out once or more,
  questionable, listed, not listed) x log(weeks ahead), the streak, the share and the
  four-game reserve minimum. Defences play whenever their team does. Brier score on the
  season left out of each fit (byes excluded): this week 0.026 against 0.083 for
  `results` news, better in 5 of 5 seasons. Weeks ahead the reports add little: 0.122
  against 0.125 (Wednesday, 4 of 5 seasons) and 0.123 against 0.137 (before kickoff, 5
  of 5).

Two limits of `reports`: nflverse's roster status is the week's final one, so a Saturday
move (a reserve placement or a practice-squad call-up) is known to the Friday look a day
early; and the second look and the lineup decide about Thursday's to Saturday's players
with Friday's reports already in hand (a drop or a bench swap after that player's game).
Taking either away cost about 0.1 points a week when measured (before the bye-week fix,
issue #480).

**Second look** (`--second-look`, `reports` news only). After Wednesday's claims the
strategy runs again, on what is known before Sunday, over players no team held at the end
of last week or of this week (the seat's real manager included), nobody claimed in this
week's run, and whose team plays Sunday or Monday. It bids nothing.

**Active managers.** Every report repeats its table for seats whose real manager made 10
or more adds and left at most 3 starting slots empty over the replayed weeks. The average
over all managers includes the ones who stopped playing, so it flatters the helper.

**Ranges.** The 95% intervals on points per week resample leagues and, separately,
players: the same few hundred players decide every league, so resampling leagues alone
gives ranges several times too narrow. Each start counts as what it scored above an average
start at that position in that league, and only that part is resampled with the player: had
he not been there, somebody else would have started. Playoff and all-play intervals resample
leagues only.

**Ranges up to 23 December 2026 are about three times too wide.** They counted a
player drawn out of a resample as 0 points. This is every range in this file on points a
week with players resampled, from this command or from a script that worked the same way.
The averages are right, and so are the ranges of "The Wednesday forecast" and of `backtest
lineups`, which were worked out another way. Checked on 46 comparisons over 5 to 12 seasons
of made-up leagues: the gains moved from season to season about a third as much as the old
ranges said, and as much as the new ones say. So "not proven" in the older sections can mean
only that the range was too wide. The old tables were not rerun.

The new ranges can still be up to twice too wide where good players change hands: what a star
always scores above an average starter is counted as if it were luck. In neither check (these
46, and made-up seasons with each player's luck drawn again) were they too narrow.

**What the reports are worth (22 December 2026).** 2025, tune part, 289 leagues and 575
seats not used to choose any setting, helper with `--usage`, points a week:

| Helper minus real managers | All managers | Active managers |
|---|---|---|
| `results` news | -3.92 [-10.03, +2.76] | -8.13 [-15.23, -0.87] |
| `reports` | -1.05 [-7.43, +5.73] | -5.32 [-12.23, +1.70] |
| `reports` + second look | -0.05 [-6.47, +6.80] | -4.27 [-11.26, +3.07] |

| Step (same seats) | All managers | Active managers |
|---|---|---|
| Injury reports and roster status | +2.88 [+1.31, +4.53] | +2.82 [+1.11, +4.69] |
| Second look | +0.99 [+0.00, +2.04] | +1.05 [-0.06, +2.23] |

The reports are a clear gain; the second look is not proven. The gap
to real managers is too uncertain to say which side is ahead for all managers, and **the
helper is still not ready to advise**: one season, tune part only, and the held-out part
has not been read for this mode. The earlier verdicts below (12-16 to 12-19) were
measured before byes were counted (issue #480), which counted against the helper.

Before that fix `results` news stood at -11.64 on these seats, and most of the gap the
reports seemed to close was byes.

**Scoring.** Every seat's lineup, the real manager's included, is scored from the
same weekly stats in the league's own scoring table (`scoring:` line: how often that
matches the platform's own points). Rivals keep the platform's points. Reported per
strategy: points per week, wins against the real schedule, all-play win rate (no
schedule luck), playoff rate (by wins, then points), adds and FAAB spent; and each
strategy minus the real managers and minus doing nothing, with 95% intervals from
resampling leagues.

**Baselines.** `nothing`: no moves, best expected lineup each week. `simple`: each
week the one add (dropping the player with the lowest expected points per game) that
most raises this week's expected lineup, if by at least a point, for a $0 bid. The
helper must beat both, and the real managers, before it ships.

**The helper** (`helper`, `ontheclock.waivers.helper`): ranks add/drop pairs (the best
four free agents per position against every player on a full roster) by
how much they raise the roster's value: expected best-lineup points over this week and
the next three, later weeks weighed 0.85 per week, from what was known when the week
was decided (a player who missed his last game is taken to return step by step).
Claims the best pair worth at least 6 points (less in the league's last three weeks,
see "The floor near the season's end"), then the next on the new roster (two at most a
week). FAAB bid: $1 per point gained per $100 of the league's full budget (so $12 for a 12-point
move in a $100 league and $120 in a $1,000 league), at most half the budget left. Where a Sleeper
league sets a minimum bid (`waiver_bid_min`), no claim, defense swaps included, is under
it, the bids shown together stay within the money left, and with less than the minimum
left only players who can be added now are offered.

Scaling by the budget is a units fix, **not a proven points gain**. Share of contested
claims won, 2025 tune part, waiver floor 4, injury-report news:

| Budget | $1 a point whatever the budget | Scaled to the budget | Contested claims |
|---|---|---|---|
| $100 | 42% | 42% (same bids) | 492 |
| Over $100 | 35% | 54% | 283 |
| $500 and up (24 teams) | 19% | 52% | 52 |

Over all FAAB leagues that is worth +0.10 points a week [-0.26, +0.56] (leagues and
players resampled); in leagues over $100, +0.27 [-0.66, +1.47].

**Who is dropped (22 December 2026).** Bench players who would not start in the four
weeks all cost nothing to drop, and before this change the tie went to the lowest player
id as text ("11..." before "4..."), so the newest players were dropped first. Only the
four cheapest drops were tried too, priced before the add, so the old defense was rarely
offered for a new one. Now every roster player is tried, and among equal gains the one
dropped is the one worth least to hold: what he adds above the three best free agents at
his position in the weeks he plays (his expected points over every week left, times the
share of his per-game score that is above theirs), so the weeks a hurt player misses don't
count against him. Those level on that, mostly players no better than the free agents, are
ordered by their points over the weeks left less the free agents'.

**This is a bug fix for an arbitrary choice, not a proven gain in points.** Seven variants
were tried.

* The sixth, points over the weeks left less the free agents', is the one measured first.
  On 2025's tune part, over 10,966 real add/drop moves with the same team and add, the
  dropped player outscored the added one for the rest of the season 38.2% of the time with
  real managers' drops, 38.1% with the old choice and 30.3% with that rule. On 578 leagues
  not used to develop it, it gave +0.49 points a week, 95% range -0.44 to +1.51 with
  leagues and players resampled (+0.36 to +0.61 with leagues only), which missed the pass
  rule written beforehand. In made-up leagues on six other seasons it was up in five, by
  0.20 on average. Measured on PR 488's code, before the injury-report changes.
* It suggested dropping a star on injured reserve, so the seventh, the rule used now,
  stopped counting missed weeks. Against the sixth on 390 of 2025's tune leagues it is
  level: -0.06 points a week [-0.14, +0.02] with `results` news and +0.13 [+0.03, +0.23]
  with `reports`, leagues only resampled, so not a proven gain either.

The replay numbers elsewhere on this page were made with the old choice.

**The floor near the season's end (22 December 2026, issue #506).** A move's gain sums
only the weeks left, but the floor stayed at its full-horizon level, so in a league's final
week one week had to bring all of it and the helper went quiet in the fantasy playoffs. The
floor is now its level over the full four weeks and the same per week counted when fewer
are left: with 6 points, 4.8 with three weeks left, 3.5 with two, 1.9 with one
(`Helper.floor`). A defense keeps the
full level in every week: which one to play for a week is the betting-line pick's question (see
"Streaming a defense"), and a move here that shares a player with that pick would hide it.

Measured with injury reports and the second look on leagues carried through their last
playoff week: 960 made-up 12-team leagues (160 on each of 2020-2024 and 2026, eleven rivals
running the helper, one tested seat) and 240 real 2025 tune leagues (480 seats). The rule,
written beforehand: up in at least 5 of the 6 made-up seasons, with a range above 0 when
leagues and players are resampled. Points a week, shrinking floor less fixed floor of 10:

| | Difference | Leagues and players | Seasons up |
|---|---|---|---|
| Made-up leagues, last three weeks | **+0.98** | [+0.31, +1.81] | 6 of 6 |
| Made-up leagues, whole season | +0.19 | [+0.06, +0.34] | 6 of 6 |
| Same without holding defenses to 10, last three weeks | +0.95 | [+0.18, +1.85] | 6 of 6 |
| Real 2025 tune leagues without holding defenses to 10, whole season | +0.12 | [-0.38, +0.88] | |

The made-up leagues pass. The real season agrees in direction but can't prove it alone; its
last three weeks were +0.17, +1.73 and -0.17. Most of the made-up gain comes in the final
week (+2.08). About 0.4 more moves a season.

**Before the kicker and defense correction** the level stayed at 10. Eight levels were tried, each fixed and shrinking
(16 variants). Shrinking floors less the fixed 10, points a week over the whole season:

| Floor | Made-up, mean of 6 seasons | Leagues and players | Seasons up | Real 2025 tune | Moves a season (made-up) |
|---|---|---|---|---|---|
| 2 | +1.13 | [-1.13, +3.51] | 5 | +1.06 | 13.9 |
| 4 | +1.25 | [-0.49, +3.22] | 6 | +1.07 | 9.7 |
| 5 | +1.36 | [-0.27, +3.07] | 6 | +1.20 | 8.5 |
| 6 | +1.34 | [-0.01, +2.70] | 6 | +0.93 | 7.4 |
| 7 | +1.17 | [-0.05, +2.39] | 6 | +0.82 | 6.1 |
| 8 | +0.80 | [-0.11, +1.78] | 6 | +0.71 | 4.6 |
| 10 | +0.18 | [+0.03, +0.35] | 6 | +0.12 | 3.1 |
| 12 | -0.18 | [-0.90, +0.58] | 2 | -0.56 | 2.3 |

The rule picks 6 (the level nearest 10 within 0.05 of the best), and it misses the range test
by 0.01, so it is not proven. A lower floor doesn't help in weeks 1 to 4 (-0.30 at 6) and
gains about 2 points a week from week 5 to 14. The 2025 held-out part was not opened.

Kickers and defenses blurred this. With their moves left out, floors of 5, 6 and 7 beat 10
by +0.92 [+0.11, +1.81], +0.83 [+0.18, +1.57] and +0.74 [+0.17, +1.38] on the made-up
leagues, up in 6 of 6 seasons, which was a planned split and not the test. So the levels
were run again with their estimate corrected ("Kickers and defenses" below).

**The floor's level is 6 (22 December 2026), shipped with that correction.** Points a week
over the whole season against the state before (no correction, floor 10, shrinking near the
season's end), on 960 new made-up leagues, 160 on each of 2020-2024 and 2026:

| Version | Difference | Leagues and players | Seasons up | Moves a season |
|---|---|---|---|---|
| Correction, floor 5 | +1.40 | [+0.08, +2.79] | 6 of 6 | 7.5 |
| **Correction, floor 6** | **+1.45** | **[+0.32, +2.58]** | 6 of 6 | 6.7 |
| Correction, floor 7 | +0.91 | [-0.13, +1.95] | 6 of 6 | 5.5 |
| Correction, floor 8 | +0.21 | [-0.61, +1.03] | 5 of 6 | 3.7 |
| Correction, floor 10 | -0.17 | [-0.89, +0.53] | 2 of 6 | 2.6 |

Real 2025 tune leagues (480 teams), correction with floor 6: +1.02 [-1.24, +3.77]. By part
of the season on the made-up leagues: weeks 1-4 +0.07, weeks 5-9 +2.04, weeks 10-14 +2.42,
weeks 15-17 +0.37 (up in only 2 of 6 seasons). The level's gain sits in weeks 5 to 14, so it
is not a playoff gain. A rerun on the code as shipped gave the same +1.45 [+0.32, +2.58],
with every league's moves and points unchanged: it confirms the code and is not new
evidence.

**Where the floor stays at 10.** A Sleeper league whose weekly stats can't be read is
valued on the platform's season projections (`LiveKnowledge`), which the correction above
doesn't reach, so it keeps 10 (`UNCORRECTED_MIN_GAIN`). So do ESPN's kickers and defenses
when they can't be corrected ("The floor on ESPN league pages").

**This is not proven.** It departs from issue #506's own criterion, a range above 0 on the
2025 held-out part: that part was not opened, because it shares 2025's players, and the new
made-up leagues take its place (agreed with the reviewer who guards it). It was decided
after a first miss (6 without the correction: -0.01 to +2.70), with 21 variants tried on the
same six seasons, and the real 2025 range includes 0. Neither half stands alone: the
correction at floor 10 loses a little. Issue
[#646](https://github.com/CalebM1243/OnTheClock/issues/646) checks it on 2027 and says when
the floor goes back to 10.

Limits: the made-up leagues' rivals follow one rule, 2026 has only 13 weeks of stats (its
"last weeks" are not real playoff weeks), and Sleeper may have revised its old preseason
projections. Scripts, the plan and outputs: `/mnt/project-files/swarm-1222/waiver-floor/`.

**Weeks replayed.** From the league's first week with a lineup to the week before its
playoffs. A league started later in the NFL season (Sleeper's `start_week`, 8 of 40
leagues in the first crawl) lists the weeks before with empty starters and no players;
those weeks are not replayed (scoring them gave every strategy free points over a real
team that scored nothing). For its first week, a rival's draft roster and his roster at
the end of that week both count as taken, so pickups made before the start are never
free to the seat.

**Tuning (15 December 2026).** First crawl: 40 finished 2025 leagues (`a2-seasons-test`;
crawl file, scripts and reports in the project files under `waivers/backtest-1215/`),
tune part 14 leagues and 158 seats. Moves the helper expected to add 2-10 points lost
points over the next four weeks once played. Floors tried, points per week
(`inactives` / `results`): 2: 119.6 / 106.9; 5: 120.8 / 107.4; **10: 122.1 / 108.9**;
15: 122.1 / 108.8; 20: 120.7 / 108.5. 10 and 15 tie on points; 10 is the default (more
wins in both modes). Real managers: 125.9, so on the tune part the helper is **3.8
points a week behind them** [-5.5, -1.9] (`inactives`), though 4.3 ahead of doing
nothing: not ready to advise yet. The verdict comes from the full crawl, with the tune
leagues left out (`--exclude data\sleeper-seasons-test2`: a later crawl finds them
again).

**RB usage experiment (`--usage`, off by default).** Most of the gap to real managers
is running backs (+2.3 points a week): backups whose role grows. `--usage` adds a
running back's snap-share trend (his share of team offensive snaps in his last game less
his average before it) x a fitted gain to his per-game estimate. The gain follows the
league's scoring: 6.09 points per unit of share in standard, + 1.48 per reception point
(6.83 half-PPR, 7.57 PPR; leagues read between 0 and 1 point a reception). It is a
next-game effect, so games after the next one get half of it (`RB_SNAP_LATER`: the
fitted slope for games 2-5 ahead was about half). Fitted on 2021-2024 weekly stats only;
out of sample (PPR) it cut the next-game error (RMSE 6.44 -> 6.36 on 2025, 6.25 -> 6.21
on 2026), and RBs whose share rose 20+ points went from 2.7 / 1.7 points a game
under-estimated to 0.4 / -0.8. WR and TE showed no steady gain, so they are left out. On
the 14 tune leagues it moved the helper only +0.25 (`inactives`) and 0.0 (`results`)
points a week; the full crawl's tune part then showed +0.25 [+0.21, +0.29] on the form
estimate, so it stays as an opt-in experiment (off by default). Scripts and numbers: `/mnt/project-files/waivers/backtest-1215/`
(`usage.py`, `usage_bt.py`, `tuning-1215.txt`).

**What same-week news is worth (`--strategies ...,late`).** `late` is the helper
deciding its claims on news a week old (estimates and injury status as of the week
before; the free agents and lineups are this week's). Tune leagues, points a week:

| news mode | nothing | helper | late |
|---|---|---|---|
| `inactives` | 117.80 | 122.13 | 118.86 |
| `results` | 107.54 | 108.89 | 107.56 |

In `inactives` the helper knows game-day inactives at claim time, which no live helper
has at a midweek waiver run, so +3.3 there is an **upper bound** on what fresh news is
worth. The realistic cost of acting a week late is the `results` gap: **+1.3 points a
week** (about all the helper adds over doing nothing in that mode). Fresher news helps
the helper; how much a real news feed earns between those bounds is the next thing to
measure.

**Handcuff experiment (removed 12-19).** A team's second running back gained a share of
the lead's points per game when the lead was out (0.27 known the same day, 0.09 per
chance predicted; fitted on 2021-2024). On the full 2025 crawl's tune part (form
estimate, 766 leagues, `results` news, the mode that decides) it moved the helper
+0.00 [-0.02, +0.02] points a week; the +0.45 [+0.38, +0.54] in `inactives` news is
upper-bound-only. The rule (written before the held-out look, PR 351) was to remove a
flag without a `results` gain, so the flag, `HANDCUFF_*` and the code are gone. Fit
and tune scripts stay in `/mnt/project-files/waivers/backtest-1215/` and `full-crawl-1216/`.

**Full-crawl verdict (12-19, 2025).** The 2025 crawl (10,530 finished leagues, salted
hashes; stopped by the PC's low-memory guard) is split by league hash. Tune part (766
leagues for the form-estimate sweep, 1,151 for the simple one): claim floor 10 stays
best (5, 15, 20 all lose 0.1-0.6 points a week); `--usage` +0.25 [+0.21, +0.29] in
`results` news so it stays as an opt-in experiment; `--handcuff` +0.00 so it was
removed; acting a week late costs 0.6 (`results`) / 3.3 (`inactives`, upper bound).
Held-out test part, read once, 4,761 leagues with 4 seats each, form estimate,
`--usage` on, claim floor 10 (2.2% of leagues left out as unscorable: a seat over
300 points a week, or no moves under half of real). Points a week, 95% interval from a
bootstrap over leagues:

| | `results` news (realistic) | `inactives` news (upper bound) |
|---|---|---|
| Real managers | 128.58 | 128.65 |
| Doing nothing | 114.65 | 117.58 |
| Helper | 116.85 | 121.10 |
| Helper - nothing | +2.20 [+2.06, +2.36] | +3.52 [+3.34, +3.71] |
| Helper - real | -11.73 [-11.98, -11.45] | -7.56 [-7.86, -7.22] |
| Playoff chance, helper - nothing | +3.4 pp [+3.0, +3.8] | +5.7 pp [+5.2, +6.2] |
| Playoff chance, helper - real | -25.8 pp | -18.3 pp |

So the helper reliably beats doing nothing (it makes 1.5 claims a season in `results`
news, 4.8 in `inactives`), but real managers are far ahead of it: **the helper is not
ready to advise**, and the League page keeps its "not proven" label. Files and scripts:
`/mnt/project-files/waivers/full-crawl-1216/` (`tune*.json`, `sweep-form.*`,
`test-verdict.*`, `filtered.py`, `active_fit.py`).

### Which week a claim's run came before (issue #675)

Sleeper files a claim under a week (`leg`) that turns over between Wednesday's and
Thursday's runs, so one offset can't place every claim: Tuesday's and Wednesday's runs
are filed a week behind the games they come before, Thursday's to Monday's under their
own week. The replay used to add one offset to every claim, so a Thursday to Sunday
claim ran a week late (about a quarter to a third of won claims). Now a claim with a
processed time is placed by it (`waivers/claim_week.py`: the week turns over on Tuesday
morning Eastern, week 1's Thursday is the one after Labor Day, daylight saving handled;
no download). A claim with no time, or a time that doesn't fit its filed week (the filed
week or the one after), takes the old offset. The replay keeps two groups per week:
runs up to Wednesday (the seat's own run competes with these) and later ones (the second
look treats those players as gone). `leg_offset_check` prints how many claims were placed
by time and the share that are on the roster the week they are placed in.

**Measured on the 2025 tune part** (first 120 leagues of 4 files of 30; 11,945 won
claims): 99% placed by time, 92% of them on the roster in the week they are placed in
(the rest mostly dropped again at once), against 27% in the week they are filed under.
This is a correctness fix, so it did not have to gain. Points a week, reports news,
helper strategy, real managers as the reference, 95% intervals resample leagues (not
players: the replay's own printed intervals are wider):

| Managers | Helper less real, before | Helper less real, after | Helper after less before | Second look less none, before | Second look less none, after |
|---|---|---|---|---|---|
| Competitive (472 seats, 106 leagues) | -6.42 | -6.42 | -0.00 [-0.06, +0.04] | +1.29 | +1.27 |
| Active, 10+ adds (1,065 seats) | -4.74 | -4.76 | -0.01 [-0.05, +0.02] | +1.22 | +1.23 |
| All (1,307 seats, 117 leagues) | -3.24 | -3.26 | -0.01 [-0.04, +0.01] | +1.18 | +1.20 |

Ranges are given only for "after less before", where players cancel out; the other
columns are means with no range, because resampling leagues alone (all this file's
script did) would make them far too narrow. The level also differs from the -1.85 and
+0.06 above: those are `--news reports --second-look` with Sleeper's weekly number
(`--week-projections`), these are our own estimate and no second look in the "less real"
columns, on 120 tune leagues.

"Competitive" is the cut written down before any result
(`backtest/whole_attention.py`). The fix changes no published number by more than 0.03
points a week, whatever the helper's level against real managers is (this run puts it
behind competitive managers, but with no range and without Sleeper's number). Nothing here is an edge. **Do not quote the -6.4 as the
app's gap:** this command ran `--news reports` without `--week-projections`, so lineups
and claims use our own estimate, not Sleeper's weekly number saved at kickoff that the
live pages read (the section above shows the helper level with real managers once it
does). The size of the gap depends on that setting; only the before/after change, which
is the same in both, is what this section measures. No 2026, held-out or sealed part
was read.

**Fairness rules** (as the draft backtest): leagues split by a hash of the league into
tune and test parts, the sealed share never read; settings tried on tune, reported
once on test. Two seasons at least (2025, 2026) before any claim of a gain.
The 2026 leagues are sealed and read once: [IN_SEASON_TEST_2026.md](IN_SEASON_TEST_2026.md).

## In-season projections

Trades, start/sit and waivers all rank players by the same in-season estimate
(`waivers/knowledge.py` `Knowledge`, `waivers/form.py`): points per game when he plays,
times his chance to play. The trade analyzer showed it is the bottleneck: with real
points its lineup math picks the trade winner 95.5% of the time, with estimates 55%.
Most of that gap is the week-to-week noise no estimate can see; the part an estimate
can fix is measured here.

```powershell
ontheclock backtest projections --season 2025 --weekly-stats weekly-stats `
    --projections 4-com-projections-2025-season.body.json [--ppr 1] [--last-week 17] `
    [--ahead 6] [--estimates simple,form] [--out report.json]
```

For each deciding week from 2 on and each position's top players then (36 QB, 90 RB,
110 WR, 40 TE by preseason projection or points so far), each estimate predicts the
next `--ahead` weeks his team plays from games before the deciding week only (`results`
news). Errors: `per_game` (squared, games he played), `chance` (Brier), `expected`
(chance x points; a missed game scores 0), `rest` (his average over the coming weeks:
the trade view). Differences against the first estimate carry 95% intervals from
resampling players.

**The `form` estimate (default since 16 December 2026).**

* *Chance to play*: a logistic fit on 2020-2024 weekly stats (all clean for this:
  results, not projections) by team games missed in a row (0, 1, 2, 3+), weeks ahead,
  and the share of team games played. A player who played his team's last game plays
  the next about 92% of the time, one who missed one 35%, two 28%, three or more 21%.
  A bye is not a team game: each week's teams are the ones the stats rows were played
  for (issue #480; before that fix byes counted as missed games).
* *Points per game*: each game counts as a mix of his real points and his
  opportunity points (targets, air yards, carries, red-zone looks and passes, priced by
  a least-squares fit on 2021-2024: standard points plus expected catches times the
  league's reception points; leagues with their own table are scaled per position by
  what their table pays on the preseason projections). Recent games count more, and the
  preseason projection per game is scaled up (projections spread a season over more
  games than are played). Weights per position (`FORM_WEIGHTS`): QB 2 games for the
  projection / 0.8 per week of age / 25% real points / x1.1; RB 1.5 / 0.8 / 25% / x1.2;
  WR 4 / 0.9 / 50% / x1.05; TE 6 / 1.0 / 25% / x1.1. K and DEF keep the old estimate, pulled toward their
  position's level ("Kickers and defenses" below). A player without a
  projection gets a low prior ("Players without a projection" below).
* *Tried and dropped*: the opponent's points allowed to the position so far (every
  weight tried raised the error in both seasons: early-season defence numbers are
  noise).

**Results (PPR; only 2025 and 2026 have clean preseason projections).**

| season | metric | simple | form | form - simple [95%] |
|---|---|---|---|---|
| 2025 (wk 2-17) | chance (Brier) | 0.185 | 0.163 | -0.022 [-0.027, -0.018] |
| | per game | 48.46 | 47.11 | -1.35 [-2.05, -0.67] |
| | expected | 55.22 | 52.78 | -2.44 [-3.23, -1.69] |
| | rest of season | 19.20 | 17.69 | -1.51 [-2.22, -0.80] |
| 2026 (wk 2-13) | chance (Brier) | 0.187 | 0.168 | -0.019 [-0.025, -0.014] |
| | per game | 46.69 | 45.80 | -0.89 [-1.66, -0.24] |
| | expected | 50.84 | 49.59 | -1.25 [-2.03, -0.43] |
| | rest of season | 18.19 | 17.45 | -0.74 [-1.58, +0.04] |

The chance fit and the opportunity prices never saw 2025 or 2026. The per-position
weights were tuned on 2025 and 2026 together; fitted on one season only and scored on
the other (fully out of sample), expected-points error still falls: 2026 -1.04 [-1.88,
-0.12], 2025 -2.09 [-2.87, -1.30] (per game -0.44 [-1.23, +0.33] and -0.89 [-1.62,
-0.21]).
Standard and half-PPR scoring and a six-point passing touchdown table gain about the
same.

**Downstream (2025, test part, results news).** Waiver replay, 60 leagues / 679 seats:
doing nothing (best lineup each week) +1.94 points a week [+1.71, +2.19] and playoffs
+3.1 pp [+1.2, +5.1]; the helper +1.70 [+1.23, +2.10] and playoffs +4.9 pp [+2.4,
+7.3] (helper - real managers: -15.2 -> -13.5). With weights fitted on 2026 only (no
2025 tuning at all): nothing +1.62 [+1.41, +1.86], helper +1.45 [+1.04, +1.81]. Raw
outputs and commands: `/mnt/project-files/waivers/projections-344/`. The helper's claim floor was tuned
on the old estimate then; it was retuned later ("The floor's level"). Trade replay (76
test trades): analyzer correlation with real +0.23 -> +0.27, winner right 55.2% ->
58.2%; too few trades to call.

### The form estimate on a live league (issues #353 and #459)

Sleeper's season projection stays as it was at draft day: the payload saved in December
2026 orders players like the late-August expert consensus (rank correlation RB 0.96,
WR 0.92), not like December's. So on the live Sleeper waiver and trade pages:

- **This week** is Sleeper's own weekly projection, unchanged.
- **Later weeks** come from the form estimate above, built from this season's real
  stats (`waivers/live_form.py`). On 2020-2024, points per game over the next 5 weeks
  had a squared error of 20.12 from the preseason number alone (built from preseason
  expert ranks) and 16.95 from form (difference -3.17 [-3.84, -2.51], better in 5 of 5
  seasons).
- **Just back.** A player with no injury tag whom Sleeper projects to score this week is
  not held to the games he just missed (his share of games played still counts). On
  2020-2024, players averaging 8+ PPR points back after missing 3 or more games
  (153 returns) then played 75% to 85% of their next five weeks; counting the misses
  gave them 33% to 54%, and this rule gives 70% to 82%.
- **This week's role counts later too** (issues #600 and #608). For a quarterback,
  running back, receiver or tight end with no injury tag and a projection above 0 this
  week, later weeks' points per game are
  `(1 - k) x form + k x this week's projection`, with k QB .48, RB .36, WR .38,
  TE .41 (`waivers/form.py`, frozen). A backup who takes over is valued sooner: his old
  games say nothing about the new role. Tagged players (Sleeper's number is already
  marked down), byes, kickers, defenses and players the season knows nothing about stay
  on form. Squared error of points a game over the next four weeks, 2020-2024, weights
  fitted on the other seasons:

  | | Change against games only | Seasons better |
  |---|---|---|
  | All 19,897 player-weeks | **-0.66 [-0.83, -0.50]** (17.10 to 16.43) | 5 of 5 |
  | Free agents | -0.60 [-0.77, -0.44] | |
  | Projection up 3+ points since last week | -1.83 [-2.77, -0.94] | |
  | Projection 3+ above his games | -3.46 [-5.16, -1.86] | |
  | Same projections dealt among similar players (control) | -0.01 to +0.01 | |

  With the weights frozen, ESPN's own weekly projections in a saved 2026 league gave
  -0.93 [-1.84, -0.17].

  **Limits.** The fit used weekly expert ranks turned into points in place of a weekly
  projection. Those ranks were published Thursday or Friday, and claims run Wednesday
  (last week's ranks gave -0.37). Sleeper's own projections are untested: captures start
  in 2026 week 15, so 2027 is the first season that can test them. Only decisions in
  weeks 2 to 13 were measured: week 1 (where form is the preseason projection alone)
  and weeks after 13 are mixed the same way but untested. **No gain in points
  is proven**: in 300 made-up leagues the waiver replay moved +0.44 points a week
  [-0.73, +1.75] at the floor of 10, and a control with dealt projections got +0.18.
- **Weeks played** are read from
  `api.sleeper.com/stats/nfl/<season>/<week>?season_type=regular`. Weeks before the
  latest are final (read once more if the copy held was read before that); the latest is
  read again every 6 hours, past Sleeper's edge cache, for stat corrections. Each row's
  own team is used (the one the player had that week), so byes aren't counted as missed
  games. Only weeks before the one being decided
  are read.
- **Fallback.** If a week can't be read, is empty, or the whole read takes over 8
  seconds, the page uses the season projection for later weeks, logs it, and tries
  again a minute later (weeks already read are kept).
- **Switch.** `ONTHECLOCK_IN_SEASON_FORM=false` goes back to the season projection.

ESPN leagues don't use it for QB, RB, WR and TE: their later weeks come from ESPN's own
numbers. Their kickers and defenses do ("The floor on ESPN league pages").

### Coming back from injury

For a player who can't play this week, the chance he plays a later week comes from how
such players really did (issue #459; ESPN leagues too).

**Ruled out** (and suspended or not active, which weren't measured) is one table,
2020-2024:

| Weeks ahead | 1 | 2 | 3 | 4+ |
|---|---|---|---|---|
| Out, suspended, not active | .37 | .61 | .69 | .72 |

**Injured reserve and PUP** (issue #679) goes by weeks ahead, the games he has missed in a
row and what he hurt: a logistic fit on reserve weeks of quarterbacks, backs, receivers
and tight ends with 40% or more of their team's offensive snaps, 2022-2024
(`ontheclock backtest reserve-fit` prints it, from the public nflverse rosters, injury
reports and snap counts). The injury is Sleeper's (`injury_body_part`), in three groups:
hamstring, calf, groin, quadriceps; knee, Achilles, pectoral, shoulder; everything else,
`Undisclosed` included. Chance of playing four weeks later:

| Games missed, this week's included | 1 | 4 |
|---|---|---|
| Hamstring, calf, groin, quadriceps | .52 | .69 |
| Knee, Achilles, pectoral, shoulder | .22 | .37 |
| Everything else | .17 | .30 |

A `Knee - ACL` or `Achilles` on reserve gets 0 for the rest of the season. That is a
judgement, not measured: the NFL's injury reports only say "Knee".

On 2025 and 2026 (110 player-seasons; ranges resample players), Brier score, lower is
better:

| Reserve players | One table (before) | Games missed | Games missed and injury |
|---|---|---|---|
| Next 4 weeks | .1042 | -.0093 [-.0117, -.0063] | -.0125 [-.0193, -.0047] |
| All weeks left | .1856 | -.0209 [-.0306, -.0105] | -.0263 [-.0425, -.0088] |

Part of the gain is only the level of the table, and the injury's part over games missed
alone is not proven by itself. **No points gain shown:** in 216 made-up leagues over six
seasons the waiver moves gained -0.03 points a week [-0.43, +0.37]. It changes the odds,
and so what a player on reserve is worth in a trade.

**Where one table still stands** for reserve (weeks ahead only, 2022-2024): when this
season's weekly stats can't be read, or an ESPN player has no sure match.

| Weeks ahead | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9+ |
|---|---|---|---|---|---|---|---|---|---|
| Injured reserve, PUP | .07 | .15 | .24 | .33 | .40 | .45 | .49 | .53 | .56 |

Against the earlier rule (+0.15 a week), a curve fitted on the other seasons lowered the
Brier score by 0.043 [0.028, 0.055] for reserve and 0.042 [0.027, 0.056] for ruled out.
On ESPN leagues, what a reserve player hurt and the games he has missed come from Sleeper
through the same player match as the injury news.

### Players without a projection

A player the season projections don't list used to be taken at face value: one game of
18.8 points made him an 18.8-point player (issue #605). Now his games are blended with a
low prior that counts for the position's `prior_games`: a share of the mean of the
position's 24 best preseason projections (`NO_PROJECTION_SHARE`: QB 0.4, RB, WR and TE
0.15), so it follows the league's scoring (in PPR about 7 points for a quarterback and 2
for the others). The prior only takes away: a quiet game is not raised to it. With no
game either he is still worth 0. The prior doesn't touch K and DEF, or any player with a
projection (checked: 73,008 estimates on 2020-2025, none differ).

Squared error of the points per game over the next four weeks, PPR, 2020-2025, among
players with no projection and a game (all of them, and those the old estimate ranked
near the top of their position):

| | QB | RB | WR | TE |
|---|---|---|---|---|
| All: before | 9.6 | 5.5 | 4.7 | 0.8 |
| All: after | 8.3 | 3.6 | 3.3 | 0.5 |
| Near the top: before | 31.2 | 30.5 | 33.9 | 20.4 |
| Near the top: after | 24.3 | 15.8 | 16.2 | 3.0 |

The shares were picked on these seasons. Leaving each season out in turn they held for
RB, WR and TE; for QB the evidence is thin (5 players near the top, and there the
left-out error did not fall).

Suggested QB, RB, WR and TE moves in made-up leagues, 2020-2025, points over four weeks:

| Player added | Moves before | Promised | Brought | Moves after | Promised | Brought |
|---|---|---|---|---|---|---|
| Has a projection | 6,051 | 6.6 | 6.5 | 6,108 | 6.6 | 6.1 |
| Has none | 350 (15 players) | 7.3 | -3.7 | 32 (3 players) | 6.0 | -0.9 |

The change does not touch a projected player's estimate. The first row differs because
rosters drift apart after the first different move, so the two runs do not suggest the
same moves; 6.5 against 6.1 brought is not a loss from the change. The few that are left
still promise too much; three players are too few to say by how much.

Waiver replay on the 2025 tune part (194 leagues, 388 seats, injury reports and second
look), points a week, new minus old: +0.10 [0.02, 0.19] at a floor of 10 and +0.21
[0.08, 0.39] at a floor of 6 (ranges resample leagues only). The held-out part was not
opened.

### Kickers and defenses

Their estimates spread about four times wider than what follows: of the gap between two of
them, about a fifth (K) or a quarter (DEF) showed up in the next four weeks (issue #605).
So only that share of the distance from the position's level that week (the mean of the
24 best estimates) is kept (`GAP_KEPT`). Estimates under half the level are scaled in
proportion, so 0 stays 0 and no two players change order.

Slope of the next four weeks' points per game on the estimate, top 24 by estimate (1 is
right), PPR:

| | 2020-2024 before | after | 2025 before | after | Squared error 2020-2024 |
|---|---|---|---|---|---|
| K | 0.21 | 1.04 | 0.58 | 2.91 | 7.98 to 7.49 |
| DEF | 0.26 | 1.04 | -0.05 | -0.21 | 12.48 to 11.59 |

The shares were fitted on 2020-2024. With each season left out of its own fit the slope
is 0.82 for DEF but only 0.46 for K, whose season slopes run from 0.1 to 0.5.

Suggested moves in made-up leagues, 2020-2025, points over four weeks:

| Added | Moves before | Promised | Brought | Moves after | Promised | Brought |
|---|---|---|---|---|---|---|
| K | 4,027 | 6.0 | 4.3 | 3,487 | 6.0 | 5.6 |
| DEF | 4,233 | 5.7 | 2.6 | 3,742 | 5.6 | 5.5 |

Waiver replay on the 2025 tune part (388 seats), points a week, new minus old: -0.45
[-0.66, -0.26] at a floor of 10 and +0.16 [-0.06, 0.37] at a floor of 6. At 10 it mostly
removes moves, so it shipped with the lower floor above.

## Settled seeds in week 18

In week 18 the Waivers and Lineup tabs say which clubs, of the players shown, have a
settled playoff seed: "The Bills' seed is settled: their starters may sit." On 2013-2025,
stars (10+ PPR points a game) of clubs whose own result could not change the seed lost
about 72% of their usual points in week 18, beyond what injuries take in earlier weeks
(issue #591, which also has the figures for the other situations).

`waivers/resting.py` works it out from nflverse's schedule file (CC BY 4.0): it tries 4,000
sets of week-18 results, seeds each with the NFL's tie-breakers through strength of
schedule, and takes the clubs that are always in and whose own game moves the seed under 2%
of the time. It runs in the background and the answer is kept for the day. Nothing is said
while an earlier game has no result or the file can't be read.

## Streaming a defense

A defense move has to add the full floor (6 points, or 10 on uncorrected numbers) in every week, so the helper seldom suggests a
one-week defense swap, worth 1 to 4 points. `waivers/matchup.py` picks it apart from the moves:
the answer's `streams`, and its own block on the Waivers tab. It does not count against
the helper's moves, and it changes none of them.

**Weights** (frozen), in Sleeper's default scoring and not rescaled for a league's own
table: `16.268 - 0.361 x (total/2 - spread/2) + 0.080 x spread - 0.304 x home`, where
`spread` is the points the team is favoured by, `total` the game's over/under and `home`
1 or 0.

**Rules.** Per starting DEF spot, the best free one against the roster's, shown only
when at least 1 point better. The drop is the current one (a spare first). FAAB leagues
bid $0. With an empty spot and a full roster the page says someone must be dropped. A
swap whose add or drop is already in one of the helper's moves is left out. A defense on
bye scores 0 and is never offered; so is one on another roster or whose game has
started. No line, or no fresh copy of the lines, means no suggestion.

**The lines** are the current week's rows of nflverse's `schedules/games.csv` (CC BY
4.0; `spread_line` is positive when the home team is favoured), read by the server, kept
3 hours (12 while re-reads fail), refused over 16 MB or after 5 seconds, and dropped
when nflverse hasn't republished the file for 3 days. They are posted for the coming
week only. The page shows the source and when they were read.

**What the gain rests on** is the 13 seasons below, not the 2025 replay. Every league in
one season shares the same 32 defenses, so one season can't prove a gain this size.

**Replay** (`--strategies helper,stream --games games.csv`; 2025 tune part, `results`
news), stream on less stream off, lineup points a week:

| defense, 2025 | points a week | 95% interval |
|---|---|---|
| all 1,957 seats, resampling leagues only | +0.63 | [+0.48, +0.84], far too narrow |
| 982 seats in leagues that start a defense, leagues and team-weeks | +1.24 | [-0.66, +3.31] |

Of the +1.24, +0.70 comes from weeks when the old defense had a bye and +0.54 from the
rest. That was measured before the backtest's helper could see byes (PR 488, since
merged), so the bye share is likely too high. About 3 extra adds a season.

**Kickers are not streamed: it is not shown to help.** In the same replay the kicker
swap was -0.43 a week [-0.51, -0.35] (leagues only, so also too narrow), while the 13
seasons said +11 a season [+4, +19]. Its weights (in issue 474) ignore how good the
kicker is. The scripts are in the project files (`replay_stream.py` for the kicker
arm, `replay_stream_def_weeks.py` for the defense table).

**Expect a small gain.** Issue 474 measured, on 213 real drafted leagues, +12 points a
season [+8, +16] for rosters drafted by our own advice from streaming kicker and defense
together, and +34.5 [+29, +40] for real managers' rosters. The often-quoted +42 is from
simulated drafts against holding one defense all season.

**How the line was chosen** (2012-2024, each season predicted by a model fitted on
earlier ones): mean squared error against the defense's own form -2.20 [-2.77, -1.65],
better in 13 of 13 seasons; correlation with the result 0.28, against 0.14 for own form.

**Limits.** The measurements used closing lines (a waiver run sees earlier ones; a line
off by a random 1.5 points changed nothing, off by 3 the gain fell about a third),
rivals' weekly pickups were their real claims or simulated, and waiver order and
competition for the same defense are only partly modelled.

## Who is never dropped

Projections cover QB, RB, WR, TE, K and DEF. In a league that starts defensive players,
a player at any other position, or whose position isn't known, counts as 0 points only
because we can't value him, so he is never offered as a drop, in waiver moves, trending
players or a trade's forced drops. His roster spot counts as taken. A team with nobody
else worth dropping gets no move, and the Waivers tab says why. This applies to ESPN
leagues too, even where ESPN itself projects them. In a league with no defensive slot
nothing is protected: a defender can't start there, so he is a fair drop.

A two-way player Sleeper lists as a defender (Travis Hunter: DB, also WR) is treated as
his offensive position in every league, and valued on it.

## Position limits

Sleeper leagues' `position_limit_*` settings are read (0 or missing: no limit; players
on IR or taxi aren't counted). When the best move would take the team over the limit at
the added player's position, he is paired instead with the best drop at that same
position, if that move still adds the helper's floor. If none does, the move is
shown with "Your league allows N at QB. Check that this fits." It is a warning, not a
block: teams in Sleeper's data did sometimes go over (issue 540). ESPN limits aren't read.

## Leagues that keep players (issue #1289)

A move is worth what it adds this season, so a young star who is out for the year looks like
the best drop. In a Sleeper keeper or dynasty league (`settings.type` 1 or 2) the players
worth keeping are never the drop: the first of the dynasty trade values
(`docs/DYNASTY_TRADES.md`), as many as the teams have starting spots together (dynasty) or
keepers (`max_keepers`, 3 when missing), from the superflex list where a second quarterback
can start. He may still go to injured reserve. When the chart can't be read within a few
seconds the advice comes without this. The answer says `keepsPlayers` (the trade
analyzer's too). ESPN leagues aren't covered yet.

## A pickup that only makes sense after another (issue #941)

The helper values each move on the roster the ones above it leave. The Waivers tab and the
evening and Sunday phone messages used to show them as separate choices, so a later move
could tell you to drop your starting quarterback for a kicker with nothing saying that
the first pickup has to come first.

Each move after the first is now also valued on **today's** roster (the same add and the
same drop alone, by the same number and floor, `Helper.depends_on`). One that falls below
its floor alone gets `after`: the players added by the fewest earlier moves that make it
hold (the earliest ones when sizes tie, since the first is the bigger gain; all of them if no smaller set does). `drop_starts`
is set when the player dropped is in this week's best lineup. Which moves are listed, their
order, points and bids do not change, and the check adds about 1% to the answer's time.

* Page: under the move, in the warning colour, "Only after you get C.J. Stroud." and, when
  `drop_starts`, ": until then you need Sam Darnold." An answer without the fields (an
  older server) shows no line.
* Phone messages: the same words at the end of the move's line. A dependent move whose
  earlier move is not named in the same message is left out, never sent bare.
* Late guillotine bids keep their own text.

## The waiver page

`/app/league/` on the dashboard (works on a phone), where signing in on the front page leads.
With no league yet it is "Find your team": Sleeper asks for the username and lists the leagues
(the only one opens by itself, unless its season is over; several are picked from), ESPN shows
the three steps that send a league (on a phone, a button that sends the link to a computer),
and a league the extension already sent opens without asking. The username's list comes from `GET /api/v1/sleeper/users/{username}/leagues` (this season's
leagues by Sleeper's `league_season`, at most 50, names cut to 100 characters and never
logged); a league link or number works too, under "Use a league link instead". The page remembers the league (and its name) and the
username in this browser, shows the league's name above the tabs on every tab with
"Switch league", and uses the dashboard's access key (a tab that needs one shows the key
form itself). The open tab is kept in the browser's history: Back goes to the previous tab
and a reload stays on the tab; a fresh visit opens the first. It shows this week's best moves from the helper above (add,
drop, FAAB bid in FAAB leagues, points gained over the next four weeks, see below), the roster
with this week's projected points and expected lineup, players' injury status, and
how old the projections are (with a Refresh button). It is read-only: it never makes
a claim. The moves are not yet shown to beat real managers: a one-line "How sure" under the
moves says "not proven to beat competitive managers" (the late guillotine bid rule says it was
tested on made-up leagues), with the longer explanation folded under "How these are worked
out". An ESPN league a week behind (409) or no longer kept (410) shows `EspnAgain.tsx`: open
the league on ESPN on a computer, or send the link there from a phone. Never an error.

**Every team's money (issue #2075).** "$41 left to bid" (without money, "You claim 4th") is a
button. It asks `GET /api/v1/sleeper/leagues/{league_id}/waiver-money` (or
`GET /api/v1/espn/leagues/{league_id}/waiver-money`) once and shows each
team still in, most money first (else the claim order), with the season's five highest winning
bids. Money left is the budget less what the site counts as used, never below zero; money
traded between teams is netted in, so it can be above the budget. Sleeper's order is rolling
(`waiver_type` 0) or by standings (1). ESPN's kept history carries no bid amounts, so the
biggest bids are Sleeper's only. It gives no bid advice.

**Who is looked at.** The best four free players at each position by their points this
week, plus, separately, the best four of those with nothing this week: those whose game has
started (by their points this week before it) and those who can play but whose team is off (its
bye in the schedule; where the schedule wasn't read, a team nobody is expected to score for).
A healthy player with 0 while his team plays, or one without a team, isn't one of them. One
of these is looked at only if he is worth more over this week and the next three than the
fourth best at his position with points this week. Both count from next week, and the page
and the evening alert say so.

**Which weeks count.** A move is worth what it adds over this week and the next three,
but never a week after the league's **final** fantasy week, playoffs included
(`waivers/season_end.py`, the trade analyzer's too): in week 17 of a league ending
there only week 17 counts, so gains and bids shrink as the season runs out, and after
the final there are no moves. Sleeper: from `playoff_week_start`, `playoff_teams` (no
more than the league's teams) and `playoff_round_type` (one week a round, a two-week
final, or two weeks every round, as the community documents it; not yet checked against
real leagues' matchup weeks). ESPN: the league's
`status.finalScoringPeriod`, else (an older extension) the regular season plus one week
a playoff round. A league that doesn't say: 14 weeks and six playoff teams, so week 17.
Never past NFL week 18.

**Smaller moves (issue #724).** On the owner's Sleeper leagues a move needs 2 points,
not 6, and up to 4 are listed (`SMALL_MOVES_HELPER`), but only where the version that
was tested applies:

| When | Numbers for QB, RB, WR, TE | Floor | Moves |
|---|---|---|---|
| Last week's games all in, this week's first game not started, forecast available | this week: Sleeper's number, read now (#1881); the next three weeks: the Wednesday forecast (#723) | 2 | up to 4 |
| The same days without a forecast (week 1, a file missing) | as before | 6 | up to 5, as before |
| From this week's first kickoff until its last game ends (kickoff + 4 hours) | as before | 2 | up to 4 |

Kickers and defenses keep today's numbers, and the defense stream is unchanged. A player
whom today's tag rules out (Out, Doubtful, IR, PUP, suspended, NA) keeps today's numbers
too, because the forecast knows last week's report only. The forecast values moves; it
does not set this week's lineup. In the league's scoring it is the forecast times the
player's form in league scoring over his form in PPR (between half and twice his
position's factor; under 2 PPR points, the position's factor), and later weeks move by
as much as it moved the app's own four-week total (0.33 to 3). Other accounts, ESPN and
guillotine leagues, the stand-in's numbers, the Lineup and Trades tabs and the backtests
are unchanged.

One run of the whole version (this floor, the forecast and a second look on Sunday at
noon Eastern, #719) on 2,605 teams of competitive managers in leagues never used before,
2022 to 2025, points a week with 95% ranges:

| | | by season 2022-25 |
|---|---|---|
| The version less Wednesday-only advice | **+3.24 [+2.49, +4.09]** | +2.63 +2.22 +3.65 +4.45 |
| The version less the earlier helper used on Wednesday and Sunday | +1.23 [+0.61, +1.91] | +0.56 +0.87 +1.69 +1.80 |
| The version less the real managers | +0.03 [-0.99, +1.14] | +0.49 -1.19 +0.50 +0.32 |
| The version less the same managers' rosters under the app's lineup rule (pickups alone; rebuild of 26 Dec 2026, 1,961 teams that never traded) | -0.85 [-1.62, -0.09] | -0.59 -1.92 -0.45 -0.46 |

A second replay written from scratch on the same leagues gave +3.15, +1.21 and +0.01 for the three rows above. The row "less the real managers" compares the app's pickups and the app's lineup rule with the managers' pickups and their own lineups; that lineup rule alone is worth +0.86 [+0.56, +1.15] on the managers' own rosters in the rebuild.

*The replay behind this table left a small lean toward our side: read the figures 0.1 to 0.3 a week lower (see "What the Sunday look is worth").*

So it is about 3 points a week over Wednesday-only advice. Pickups and the app's lineups
together are level with competitive managers' own teams; on pickups alone the app is still
about 1 point a week behind them. It is **not an edge over them**. The floor alone is not confirmed. The test had no
midweek Sleeper number or injury tag, which the live page has, so the live gain may be
smaller. #646 checks it on 2027.

**IR slots.** If the roster is full and nobody on it may be dropped ("Who is never
dropped"), the notice says so and leaves the choice to the manager. Both platforms stop a team adding anyone while a player in an IR slot may
no longer be there, so the page says **Move X out of IR** first (`irReturns`) and counts
him on the roster, this week's lineup included. On a full roster, someone who may go to IR
takes his slot; else it names the drop that costs least (among equals, the one worth least
to hold, as for a move), never a player just told to come
out. If that drop is the returning player himself, the page only says to drop him. An
empty IR slot and a bench player who may sit in it make the room for a move (`toIr`) in
place of a drop. Only a player expected to score nothing this week is sent to IR. In
later moves' values, one a move sends there keeps his later weeks (he is still the
team's); one sent there to make room for a returning player is left out, like the others
already in IR. Who may sit in IR: on ESPN only Out and Injury Reserve
([ESPN's help](https://support.espn.com/hc/en-us/articles/115003860512-Move-a-Player-On-or-Off-Injured-Reserve-IR));
on Sleeper IR and PUP, plus Out, Doubtful, Suspended, NA, COV and DNR where the league's
`reserve_allow_*` setting is on, in `reserve_slots` slots. A player whose status we don't
know (or whose setting the league doesn't send) is left where he is. Taxi slots are not
touched.

**Games already started.** From a player's kickoff (nflverse's schedule file, US Eastern
times, `waivers/matchup.py`) he can score nothing more this week. A free agent who has
played counts 0 this week and his later weeks as before; a move that still clears the
floor says "from next week". Your own starters who have played keep their slot and are
never offered as a drop, and only the open slots are filled, from players who haven't
played. The lineup comes from Sleeper's `starters`, or from the extension's `lineup`
(ESPN's `lineupSlotId` and `lineupLocked`); without it (an older extension) your own
roster is valued as before. ESPN's kept answer is worked out again when more games have
started since. When the schedule can't be read, answers are as before. The news alerts
use the same numbers.

**Moved games.** The NFL moves games late in the season, and the schedule file can trail
the announcement, so for weeks with a game from a week back to two ahead the kickoff
times are taken from Sleeper's scores feed (`api.sleeper.com/scores/nfl/regular/...`,
unpublished; `waivers/kickoff_times.py`), read every 3 hours. Everything that asks
whether a game has started goes by these times: phone alerts, locks, the defense
suggestion and the captures. If the feed can't be read (or fewer than half a week's games
in it can), the times last read stand for 12 hours, else the file's.

### Who can be added now

Everyone on no roster counts as free for valuing players, but not all of them can simply
be added (`waivers/addable.py`). Each move, defense swap and trending player says which
(`addable`): **add now** (no bid), **claim**, **can't be added today**, or, when it can't
be told, **check that the player isn't on waivers**
(the page names the added player).

A claim also says when it runs (`claimRuns`; the row reads "Runs Wed 2:00 AM") where that is sure:
on ESPN the player's own `waiverProcessDate`; on Sleeper the league's next weekly run, for a player
his team's game put on waivers. It is left out with daily waivers, and for one dropped so lately
that he is still held back at that run.

* **Sleeper.** A player whose game has kicked off since the league's last weekly run
  (`waiver_day_of_week` at 3 AM Eastern; with daily waivers, `daily_waivers_hour`,
  Pacific) is a claim; a player with no game that week (a bye) counts from the week's last
  kickoff. So is one dropped less than `waiver_clear_days` days ago,
  from this week's and last week's `/transactions`, unless he was added as a free agent
  under 24 hours before the drop. A chopped guillotine team's players still listed on it
  are unknown. With `daily_waivers`, today's (Pacific) digit of
  `daily_waivers_days` (seven base-4 digits, Monday first; undocumented, worked out from
  516 leagues): 0 free agents, 1 claims all day, 2 locked, 3 claims until the run, then
  free agents. Missing settings, unreadable transactions or no schedule: unknown.
  **Pickups switched off** (`disable_adds` 1): the answer says `addsOff` and leaves out the
  moves, the defense, the trending players and any pickup in the news; the news on the team's
  own players and the roster stay. Waivers says "Your league has pickups switched off", and no
  phone message about waivers is sent. The
  commissioner can change it any day, so it is read each time and no page says for how long.
  **Too many players** (more than the league's spots outside injured reserve and the taxi
  squad, once drafted): Sleeper locks the lineup and pickups, so the lineup and waiver
  answers carry `overRoster`: how many, whom to drop (the helper's cheapest drop one after
  another; in a dynasty league the lowest trade value; never a kept player, and nobody
  when the trade values can't be read), and who may go to a free injured-reserve or taxi
  spot instead (`waivers/roster_size.py`). Trade values cover only quarterbacks, running
  backs, receivers and tight ends: in a dynasty league a kicker or defense beyond the
  league's spots for one is named first, and one the lineup needs, or a defender, never.
  The taxi squad is offered only before week 1: leagues close it on a day of their own, and
  what Sleeper's `taxi_deadline` numbers mean isn't documented. The Lineup page waits five
  seconds for the names, then says only how many. The moves and their numbers don't change.
* **ESPN.** ESPN's own `status` for the player: `FREEAGENT` or `WAIVERS`. A
  `waiverProcessDate` that has passed since the read counts as free. A free agent whose
  game has started since the read, and any read from an older extension, is unknown.
  ESPN's rule is not rebuilt.

**Sunday and Monday.** On a Sunday or Monday (Eastern) with a game still to kick off, the helper first picks
moves from those who can be added now, or can't be told, and lists them first; claims
follow, valued on the roster those leave and from next week, and the defense swap leaves
claims out. Other days the order is unchanged (a Monday was added for the late looks, issue #747: a
claim for a player who has already played can no longer sit first and hide a move that can
be made now). Wednesday to
Saturday the page says to look again on Sunday from noon Eastern (11 AM Central), shown
in the reader's time zone.

**What the Sunday look is worth.** One confirming run, rule and pass mark written first,
2,605 teams of competitive managers in real 2022-2025 Sleeper redraft leagues no waiver
test had used (points a week, leagues and players resampled):

| | Points a week | By season |
|---|---|---|
| Wednesday, then again Sunday noon Eastern, less Wednesday only | **+2.01 [+1.65, +2.38]** | +2.07 +1.35 +1.95 +2.66 |
| The same, less the real manager | **-1.20 [-2.20, -0.18]** | -0.07 -2.06 -1.20 -1.48 |

So looking again is worth about 2 points a week, and we are still behind competitive
managers. It is the same four seasons as the tuning leagues: other leagues, not other
years. Under ESPN's rules, on the tuning leagues only (not a confirming run): +1.90
[+1.45, +2.36] over Wednesday only, or +1.13 [+0.77, +1.50] if no claim is ever lost to a
rival.

The replay left players the real manager added between Wednesday and Sunday open to us. On the explored leagues, taking that out lowers the gain by about 0.1 a week (0.3 if none of them is ever open), and it still holds in all four seasons. Against managers, read about 0.1 to 0.3 lower.

**The late looks (issue #747).** Three more looks on Sleeper leagues: Sunday 3:45 PM and
7:30 PM and Monday 7 PM Eastern (docs/ALERTS.md, "The late looks"). Replay of 2,108 teams of
competitive managers in real 2022-2025 Sleeper redraft leagues, on top of the live version
(Wednesday forecast, floor of 2, up to 4 moves, Sunday noon look); rule written first; points
a week, leagues and players resampled:

| | Points a week | 2022, 2023, 2024, 2025 |
|---|---|---|
| With the three late looks, less without | +0.32 [+0.09, +0.53] | +0.19 +0.49 +0.47 +0.12 |
| The same, no kicker or defense added in the late looks (**built**) | +0.33 [+0.15, +0.51] | +0.21 +0.50 +0.45 +0.17 |
| No weekly projection from Sleeper on either side | +0.28 [+0.09, +0.48] | +0.33 +0.21 +0.47 +0.11 |
| Only players no other team had or claimed that week | +0.28 [+0.06, +0.50] | +0.21 +0.43 +0.35 +0.14 |
| Players who have played can't be dropped (ESPN's rule) | +0.15 [-0.01, +0.30] | -0.01 +0.33 +0.29 -0.03 |
| Second replay, other leagues, built form (26 Dec 2026, 1,961 teams) | +0.11 [-0.01, +0.21] | +0.21 +0.07 +0.19 -0.03 |

*The first replay gave about +0.3 a week (the lean above touches it little: +0.33 becomes +0.30 on the explored leagues). A second replay written from scratch, on leagues the first had not used, found about +0.1: +0.07 [-0.07, +0.19] for the three looks and +0.11 for the built form. So the +0.3 is not confirmed.*

In the first replay about half the gain was dropping a **benched player whose game is over** for someone who
hasn't played; Sleeper allows it (managers did it 2,686 times in these leagues, never with
a starter), so **Sleeper only**. It is rare: about 1.6 moves a season for a team, in 10% of
weeks. Expect 0 to +0.2, most of it from scratches announced after noon: the two replays
agree on the news that arrives after noon (+0.12 and +0.08 [0.00, +0.16]), while the gain
from trying again with the same news (+0.19 in the first) did not appear in the second
(-0.01 [-0.13, +0.10]). **Not an edge:** against the competitive managers themselves the
late looks are level (+0.08 [-0.99, +1.22]). What the table does not show: the first row
used largely the same leagues as an earlier run on an older version (+0.31), so it is not a
second confirmation; 2025, the largest season, gains least, and about zero there without
its 5 best players. The page keeps saying these moves are not proven to beat competitive
managers.

**News freshness.** Acting on news a week late cost the helper about 1.3 points a
week in the backtest, so the server reads this week's projections (which carry Sleeper's
injury status) more often when news moves fast (`waivers/news.py`, US Eastern time):

* the day before the league's waiver run (Sleeper runs claims at about 3 AM on the
  league's `waiver_day_of_week`, Monday = 0; on 40 crawled 2025 leagues 80% of claims ran
  Wednesday 3 AM, and day-1 leagues ran Tuesday 3 AM), plus the six hours before each
  3 AM run in leagues with daily waivers;
* game days: Thursday, Friday and Saturday 11 AM-9 PM, Sunday 8 AM-9 PM, Monday 5-9 PM.
  The Lineup and Trades tabs read at this pace too.

In a window this week's projections are read again after 5 minutes (else 30), the
answer says which window it is (`newsWindow`, `refreshSeconds`), and the page asks
again on its own at that pace while it is open and visible (a failed check keeps
what is shown). Refresh sends `refresh=true`, which reads the news again once it is a
minute old (so tapping it costs Sleeper at most one big read a minute). If a re-read fails, the copy
kept is shown while under an hour old (its read time on the page says how old). Each suggested
player shows how old Sleeper's projection for him is (`updatedAt`, from the row's
`updated_at`), since news may have moved since. Sleeper is read directly rather than
from the hourly captures, which are only as fresh as the last hour.

Server: `GET /api/v1/sleeper/leagues/{league_id}/waivers?user=<username>` (access key
needed). It reads the league, rosters and NFL state from Sleeper's public API, and
this week's and next week's projections (with injury status) and the season
projections, each cached 30 minutes. Answers 404 (league or team not found), 409 (not
in the regular season, or a past season's league), 502/503 (Sleeper failed).
The answer also lists up to five of the players most added across Sleeper in the
last day (Sleeper's trending list, read again every 15 minutes) who are free in the
league and projected this week, each with what adding him is worth to this roster and
the best drop, from the same helper. A fast-rising add count is often the first sign of
news, so the page shows it even when the move isn't worth a claim; if the trending read
fails, the list is left empty and the advice still answers. The page credits Sleeper
for the trending data, as Sleeper's API terms ask.
The roster table has no Start/Bench column: who to start comes only from the Lineup tab, so the
two tabs can't disagree. When no move is worth a claim but a defense swap is listed, the moves
card says so ("No other pickup is worth a claim. The defense below is worth a look."), and a
trending player already suggested in a move or a defense card reads "Suggested above".
Expected points this week: Sleeper's projection; 0 for Out, IR, PUP, NA, Suspended and
Doubtful; 0.63 of the projection for Questionable until the inactive list is out ("Questionable
players on Sleeper leagues", below). The chance to play (Questionable 0.75) sets later weeks.

**Questionable players on Sleeper leagues** (issue #739). Sleeper doesn't mark one down, so
his number counts for 0.63, the share set on ESPN leagues (issue #590). The page
shows what he is counted as, and beside it his number if he plays ("10.5 (Questionable,
16.7 if he plays)"; on a move or trending card, "(8.8 this week, 14.0 if he plays)"). From 90 minutes before his team's
kickoff he counts in full, if the projections were read by then (a copy kept from before the
inactives still has the doubt). Unknown kickoff: marked down. A number of 0 stays 0 (but see issues #809 and #932: a Questionable player with ESPN at 0 and a Sleeper number counts Sleeper's number, at 0.63 of it until the inactives are out), and his
win odds use a 0.72 chance to play. The League page, Lineup tab, trade analyzer, Sunday look
and phone alerts all use this. Not the stand-in forecast (it already uses the injury report),
and not the weeks after this one in the owner's Wednesday forecast, which replaces the app's own number there. This week's number for moves is Sleeper's, marked down like this (issue #1881).

Dated copies of Sleeper's weekly projections, 2026 weeks 11 to 15, number against number:

| Players (5+ points on Tuesday) | n | Last copy 95+ minutes before kickoff, share of Tuesday's number |
|---|---|---|
| Not on the injury report | (comparison) | 101% |
| Questionable, number above 0 | 62 | 99%, or 97.5% [95.4, 99.4] of the players not on the report |
| Questionable against his own healthy weeks | 27 | 94% [89, 99] |

A Questionable player whom news rules out goes straight to 0, usually from 3 hours to 1 hour
before kickoff: in weeks 14 and 15, 7 of 30 by 95 minutes before (3 of them already tagged
Out or IR) and 5 more by kickoff. Three full Saturday copies from weeks 1 and 2 say the same
(16 readings, none at 0, together 99 to 103% of their number for another week; Out and
Doubtful always 0).

Real 2022-2025 Sleeper leagues (tune parts), rosters of the most active, competitive
managers, lineup checked before every kickoff, changed only for 1+ expected point. Points a
week, leagues and players resampled:

| | Gain over counting him in full | 2022 / 23 / 24 / 25 |
|---|---|---|
| 0.63, checked before every kickoff (main test) | +0.26 [+0.12, +0.39] | +0.30 +0.21 +0.33 +0.19 |
| 0.63, Sunday noon and 3 PM Central | +0.27 [+0.12, +0.43] | +0.40 +0.13 +0.36 +0.20 |
| 0.63, Sunday noon only | +0.39 [+0.19, +0.62] | +0.45 +0.28 +0.47 +0.38 |
| Same markdown dealt to healthy players, 10 times | -0.16 on average, best -0.07 | |

Against the manager's own lineup the app gains +0.51 [+0.25, +0.78] without the markdown and
+0.77 [+0.51, +1.03] with it. The size hardly matters (0.55, 0.72 and 0.80 give +0.24, +0.23,
+0.20; chances by practice status +0.25). If 3 of 8 scratched players are already at 0 at the
last look: +0.24 [+0.10, +0.37]. Limits: these leagues were explored before, so this is not a
fresh confirmation; only lineups were replayed, not waiver moves or trades; and the plain
lineup rule alone did not clear zero on held-out leagues (+0.39 [-0.74, +1.04]).

ESPN leagues average ESPN's number with Sleeper's before applying 0.63. Neither is marked
down, so that stays as it is.

**Byes** (Sleeper and ESPN, issue #505). The season's schedule (nflverse, the file
read for the betting lines) gives every team its bye, and a player is worth 0 in that
week wherever a later week is counted: moves, alerts and the trade analyzer. This week's numbers don't come from it. It is used only when every
team has exactly one of weeks 1 to 18 off; when it can't be read, is stale or is cut
short, only next week's byes are known (Sleeper, from next week's projections) or none
(ESPN). Where ESPN's points per game come from its total over the weeks left (team
defenses, older extensions), a known bye still to come is left out of the divisor, so
it isn't charged twice. Measured with the backtest's replay (2025 tune part, 200 leagues, 388 teams,
same helper, only the bye knowledge changed; 95% range over leagues, so the true
range is a little wider):

| Byes known | Points a week against knowing all |
|---|---|
| Next week only (live Sleeper before) | -0.51 [-0.70, -0.31] |
| None after this week (live ESPN before) | -0.37 [-0.60, -0.13] |

**Player news** (`waivers/alerts.py`, `alerts` in the answer, the first card on the
page; Sleeper and ESPN alike). Free data only: the injury status in this week's
projections (or ESPN's snapshot) and Sleeper's trending adds.

* *Injury*: every active roster player whose status keeps him from a full week. Points
  at stake = the best lineup the roster can field, summed over each regular-season week
  left (undiscounted; the league's last regular week is Sleeper's `playoff_week_start`
  less one, ESPN's `regularWeeks` when the extension sends it, else 14; in the playoffs
  this week alone; the answer's `weeks` says how many), with him healthy minus as he is (his chance of
  playing recovers week by week as in the helper's outlook, so an Out player costs the
  next few weeks, not the season; IR is treated the same and understated). Action: Out
  and he'd start healthy, with a helper move at his position: *replace* (that move,
  the same one the moves card shows); Out otherwise: *sit*; might play: *watch* (check
  inactives about 90 minutes before kickoff).
  **Issue #810.** A player whose game this week has started gets no alert when only this
  week counts; with weeks left he keeps a quiet one (*played*: "his game has started, so
  only the weeks after this one count"), never "bench him", "still starts" or "check the
  inactives", and none when the later weeks cost nothing. A Questionable player a platform
  has at 0 is healthy at his per-game number, so his stake is not 0 (as for one ruled out).
  Each alert carries `in_set_lineup` (ESPN's slots, Sleeper's starters; `null` when
  unknown) and `started`: "No effect on your lineup" stands alone only for a player known
  to be on the bench who would not start healthy; one in the set lineup is told "He's in your
  lineup. See the Lineup tab." The answer's `played` lists roster players whose game has
  started, and once any has, "Your roster this week" is ordered by the number shown and marks
  them "Locked" (the answer knows a game has started, not that it is over).
* *Rising*: a trending free player whose move clears the helper's claim floor. His
  stake is what adding him (best drop) brings over the same weeks, so both kinds rank
  on one scale.

Up to eight, biggest stake first. "New" is decided in the browser: the page keeps
the statuses it showed per league (player ids and statuses only, ten leagues at most,
key `ontheclock.league.alerts.v1`) and marks alerts whose status changed since the
visit before, plus roster players whose status cleared. The server keeps nothing per
person. It can't see depth-chart or role changes (Sleeper's projections carry none):
those show only as a rising add count.

*What is measured.* The alert itself is not yet scored: no past injury statuses exist
for a replay (the hourly captures keep them from December 2026 on, so the 2027 season
can score it). What exists: the backtest's same-week vs week-old news (above: about 1.3
points a week), and how often alerts would fire and get acted on late. On the 40
crawled 2025 leagues, a regular starter (QB/RB/WR/TE, started the two weeks before)
missed two or more straight weeks while rostered 770 times (about 19 per league
season). By the week he first missed, his manager had added a player at his position
56% of the time; 13% added only a week later, and those teams' weekly points over the
next three weeks fell 3.4 against the prior three, versus 1.7 for same-week adders and
0.8 for teams that added nobody (mostly teams with depth, which is what a small stake
says). Descriptive, not causal: the groups differ in more than timing.

**What became of your claims** (issue #1715, Sleeper only; `claims`, `waivers/claims.py`): This
week says which of your claims in the last run went through and who got the others, until 36 hours
after the run or the next kickoff. It comes from the transactions read for the lines above, so
Sleeper is asked for nothing more (for a lost claim, once a day, for the team names). In 60
finished leagues of 2025, Sleeper wrote the reason on every failed claim. Only "This player was
claimed by another owner." beside another team's completed claim in the same run is called lost
(876 of 1,282 failed claims). The rest are left out: no room on the roster, over the budget, a drop
that has started playing, or no winner to be seen. The winner's bid was never the lower one.

## ESPN leagues

ESPN needs the person's own login for a private league, so the server never reads ESPN
here; the extension does, in the person's browser, and the League page's ESPN tab shows
what the server made of it.

* **Reading** (`clients/src/extension/espn-league.ts`, shapes in
  `clients/src/core/espn-waivers.ts`): on any `fantasy.espn.com/football/` page with a
  `leagueId` that is not a draft room, the extension reads the league
  (`mSettings`, `mRoster`, `mTeam`, `mStatus`) and this scoring period's 250 most-owned
  free agents and players on waivers (`kona_player_info`, with ESPN's season and
  period projections in the league's scoring), then again every 30 minutes while the
  page stays open, and soon after the page moves to another league. The person's own
  team is the one whose owners include the account id in the page's `SWID` cookie,
  compared in the page; it never leaves it.
* **Kept up to date by itself** (`clients/src/extension/espn-background.ts`, issue #798):
  after a league page was read and the server took its waivers, the worker remembers
  six facts about the league (league number, season, the person's team number, when it
  was last sent, when its history was last sent, and why it stopped; never the SWID, a
  cookie, or a league or team name; at most 10 leagues, the one visited longest ago
  dropped first) in `chrome.storage.local`. The worker reads it again with no tab open:
  with a host permission for `lm-api-reads.fantasy.espn.com`, Chrome adds the person's
  ESPN cookies to the worker's own request, so the worker never sees one (no `cookies`
  permission). It is the same `LeagueReader` as a page, given the remembered team in
  place of the SWID lookup. An alarm wakes the worker every 5 minutes; a wake reads each
  league that is due, one league and one request at a time: waivers and lineup every 30
  minutes (every 15 on Thursday, Saturday, Sunday and Monday from 9 AM to 9 PM Eastern),
  the history, rivalries and past drafts once a day for one league per wake. A league an
  open tab sent within that time is skipped, and nothing is read while a draft page is
  connected or open. A league is read only for the season it was visited in, until its
  last scoring period is over (or 1 March after the season), so each league needs one
  visit a season. A 401 or 403, a league that is gone or a team that is no longer in it
  stops that league (its `problem` says why) until the next visit; any other failure
  waits 30 minutes, then 1, 2 and 4 hours (kept in `chrome.storage.session`). The
  settings page lists the leagues with when each was last sent, a **Stop** button for
  each, and a switch for all of it (on by default). Signing out forgets the leagues, and so does saving a different key or server address over the old one (a first sign-in or the same values again do not; a league page's send that is answered after such a change is not kept either). A
  read marks itself busy so a self-reload of a development build (`dev-reload.ts`)
  waits for it, for at most 3 minutes; a worker stopped mid-history starts that league's
  history again on the next wake, and nothing half-read is sent. **Not yet seen with real
  ESPN:** whether ESPN answers a request from the worker (no `Origin` or referrer); the
  visit-based way above keeps working either way.
* **Who it is on for** (issue #1112). The hand-installed copy has ESPN's data host from
  install, so the above is on unless switched off. In the Web Store build that host is an
  optional permission: nothing is read with no tab open until the person ticks "Keep my ESPN leagues up
  to date when ESPN isn't open" on the settings page and allows it (`espn-access.ts`).
  Until then visits are still remembered, the first "read" note of a league says it is read
  when opened on ESPN, and offers the switch once. Without it, a phone alert for an ESPN
  league works from the last visit.
* **Keeps reading with Chrome closed** (`clients/src/extension/keep-running.ts`, issue
  #802): Chrome's `background` permission makes Chrome start when the person signs in to the
  computer and keep running with no window (in the tray), so the reads above go on with every
  window closed. It is an optional permission, never asked at install: a switch on the
  settings page, off at first and shown only when at least one league is kept up to date (or
  the permission is already on), asks for it when ticked (Chrome needs the click) and gives it
  back when unticked; a "no" leaves it off with a line saying so. Switching "Keep my ESPN
  leagues up to date" off takes the switch away and gives the permission back. `tests/webstore.test.ts`
  allows `background` only as optional. **Not verified until a live check on the owner's PC:**
  that Chrome on Windows honours it for an unpacked extension (with the switch on and all
  windows closed for an hour, a league's "last sent" on the settings page moves). The
  alerts' ESPN reminder (docs/ALERTS.md) needs a read from the last 20 minutes, which is what
  the background reading gives.
* **Says when it needs something** (`clients/src/extension/freshness.ts`, issue #801): a "!"
  on the toolbar button and a line at the top of the settings page, so silence means all is
  well and nobody reloads it "just in case". Three causes. (1) A development build older
  than the server's: the dashboard build writes `/app/build-id.json`, a sha256 of
  `clients/src/**` and `package-lock.json` (sorted paths, LF line endings,
  `scripts/source-fingerprint.mjs`); the extension build bakes in the same; checked every 6
  hours and when the settings page opens, and a difference older than 24 hours (kept with the
  build it was seen on, so a merge inside the 24 hours doesn't restart the count and an update
  does) says "run the home setup command, then press Reload". A server that can't be reached
  or answers something else says nothing; a store build never asks. (2) The server refused the
  key or sign-in (`/api/v1/access` answers 401 or 403): "Sign in again."; only a 2xx (or no
  saved key at all) clears it, a 429 or 5xx keeps what was known, and saving a new key or
  server looks again at once. (3) A background ESPN league that ESPN refused the login for
  (a visit ends that): "Open league N on ESPN once." Not for a deleted league or one without
  your team (a visit can't end those), not past the season's end, and not while the
  background reading is switched off. The mark goes away by itself when the cause does and is
  put back when the worker starts. No notification, no new permission.
* **A read without a schedule**: the extension reads the schedule in a request of its own.
  When ESPN doesn't give it, the read names no opponent, so the server keeps the opponent of
  the last read of the same week and team (`waivers/last_schedule.py`). Rosters and scores
  are the new ones. A bye stays a bye, and a new week starts without an opponent.
* **How many free agents**: 250, in one request (about 0.9 MB from ESPN, at most every 30
  minutes). Replaying 218 Sleeper leagues of 2025 as a stand-in (most owned across 240
  leagues; 4,153 team-weeks with a suggested move), the helper's best pickup was outside
  the list 11.5% of the time at 100, 4.1% at 150, 2.8% at 200 and 2.1% at 250 or more; the
  points lost per move fell from 0.74 to 0.19. If ESPN doesn't answer the long list, the
  extension asks for 100 as before. Not yet tried on a live league.
* **Snapshot** (`POST /api/v1/espn/leagues/{league_id}/waivers`, at most 1 MB): season,
  period, the person's team number, lineup slot counts, FAAB budget and spend, every
  team's player ids (IR slots marked), and per player: ESPN id, name, position, NFL
  team, injury status, this period's and the season's projection (with ESPN's average
  per game for it); for the trade
  analyzer (docs/TRADES.md) also each team's name as ESPN shows it and its record, and
  the league's regular-season length, playoff teams and final scoring period. No account
  ids, no manager names, no league name.
* **Scoring rules**: the snapshot carries `scoringItems` (ESPN's stat ids and points), used
  by the weekly copy of ESPN's numbers (docs/CAPTURES.md), to score the corrected kicker
  and defense values and to score Sleeper's projections (**This week's number**); an older
  extension sends none, and then ESPN's numbers are kept.
* **Guillotine (ESPN "Knockout") leagues**: the snapshot also carries `scoringType`,
  `leagueType` (ESPN's `createdAsLeagueType`), `firstScoringPeriod`, and for every team
  `faabSpent`, `waiverRank` and `eliminatedInWeek` (0 while still in; from ESPN's
  `eliminationMatchupPeriod`, or its `eliminated` flag). `faabSpent` is ESPN's own counter
  (`acquisitionBudgetSpent`): budget traded between teams and commissioner edits are netted
  into it, so budget less the counter is ESPN's Budget column, and it can be below zero.
  League type 6 marks a Knockout league on its own. Without a type, the scoring type
  `WEEKLY_ALL_PLAY_POINTS` decides; with another type (ESPN's plain all-play leagues score
  the same way) only an all-play league that has knocked a team out counts.
  `waivers/elimination.py:elimination_state` gives the teams alive, weeks left to the final
  scoring period, and each living team's money and waiver rank. A team ESPN says nothing
  about is out only if its roster is empty after the first week; when unsure it is still
  in. The League page shows a note instead of the tabs that assume head-to-head games
  (playoff odds, luck, what-if, rivalries, power rankings, trades). A knocked out team's
  players count as free even where ESPN still lists them on it, and a person whose own team
  is out gets no lineup, move or bid. The moves for a living team are otherwise worked out
  as in any league. The elimination field names come
  from third-party readers of ESPN's answers and have not been checked against a raw
  answer of a real Knockout league. Older extensions send none of this.
  The Waivers tab shows a card with the weeks left and each living team's money and waiver
  rank. "unknown" means ESPN didn't send that number; when it is your own money, the moves
  carry no bid. A league without FAAB shows no money column.
  When your own team is out, the card says whether ESPN marked it or its roster was empty.
* **This week's number** (issue #660). For a quarterback, running back, receiver or
  tight end it is the average of ESPN's projection and Sleeper's in the league's scoring
  (ESPN's rules translated to Sleeper's stats; a rule Sleeper's stats can't express is
  only in ESPN's half). ESPN's number stands alone when there is no sure match, either
  number is 0 or missing, the NFL has moved past the league's week, the game had kicked
  off when ESPN was read (or the schedule can't be read), the player is a kicker or
  defense, Sleeper can't be read, or the extension is too old to send the scoring rules.
  Injury status applies to the average, once: a Questionable player still counts 0.63 of
  it. Later weeks are unchanged. Waivers, trades and the Lineup tab use the same number.
  `ONTHECLOCK_ESPN_PROJECTION_AVERAGE=false` turns it off.

  Measured on 2026 weeks 5 to 15, ESPN's numbers as saved before each kickoff by a public
  repository, players who played, PPR, squared error (lower is better), 95% ranges
  resampling players:

  | | Player-weeks | ESPN alone | Half and half, against ESPN alone |
  |---|---|---|---|
  | All | 2,523 | 42.70 | -0.83 [-1.22, -0.43] |
  | QB | 302 | 61.19 | -2.10 [-3.15, -1.06] |
  | RB | 648 | 43.76 | -0.90 [-1.82, +0.04] |
  | WR | 1,061 | 43.65 | -0.96 [-1.57, -0.33] |
  | TE | 502 | 28.79 | +0.32 [-0.34, +1.00] |

  Half and half was the only mix tried, and it is also better than Sleeper alone (-0.45
  [-0.85, -0.03]). One season. Sleeper's numbers are the ones at kickoff, ESPN's from
  that morning at the latest, so the gain is a little flattered. It is squared error, not
  lineup points: expect a small gain there, mostly at quarterback. Sleeper's numbers for
  Questionable players sit about as far below ESPN's as for anyone (0.95 of ESPN's in
  total against 0.975, 169 player-weeks of those who played), so applying 0.63 to the
  average does not count the doubt twice to speak of.
* **Advice**: the same engine as for Sleeper, from ESPN's projections (this week's
  averaged with Sleeper's, above; kickers' and defenses' later weeks excepted: "The floor
  on ESPN league pages" below). During the season
  ESPN's season projection covers only the games still to play, so a later week is worth the
  larger of ESPN's average per game for it and the total divided by the weeks left
  (18 - period + 1, which is at most one too many before a team's bye). The second matters
  for team defenses, whose ESPN average stays the total over 17 games all season, and is
  all an older extension, which sends no average, has; injury statuses OUT, DOUBTFUL, QUESTIONABLE, INJURY_RESERVE
  and SUSPENSION count as for Sleeper; IR players stay on the team but are never in the
  lineup or offered as a drop (Sleeper's IR and taxi players the same) unless they may no
  longer sit in IR (see **IR slots** above). The answer's
  data age is when the extension read ESPN.
* **Questionable players** (issue #590). ESPN doesn't mark one down, so his number
  counts for 0.63 (the page shows what he is counted as, and beside it ESPN's number if he
  plays), wherever the status came from.
  From 90 minutes before his kickoff (the inactive list is out; by the time of the ESPN
  read) it counts in full. A number of 0 stays 0. His win odds use a 0.72 chance to
  play. For an ESPN-listed Questionable or Doubtful player with a number this week, the
  average for later weeks is the rest-of-season total over the games his team has left,
  as ESPN's own average divides by one too few. Doubtful counts as not playing, on both
  platforms, and the pages show 0.0, as for one ruled out. Injured reserve stays 0 until
  the status changes.

  **After an old ESPN visit** (issue #759). "Out" is decided by when ESPN was read, and the
  visit is often from the day before. So for a player matched to Sleeper whose status,
  with the newer news in, is Questionable, a Sleeper read from 90 minutes before his
  kickoff, or any time after it (`news.read_at`), settles the doubt: Sleeper has a number above
  0 for him: he counts in full (no mark-down); Sleeper has a row for him this week with a
  number of 0 or none: he is not playing, counted 0 and shown Out, as one ruled out since
  the read (a hole in the Lineup tab, the alert says so). Sleeper's number can reach 0
  before his tag moves (4 of 12 scratched players in weeks 14 and 15 of 2026, up to about
  1.6 hours). Whether Sleeper has a number does not depend on the league's scoring or on
  `ONTHECLOCK_ESPN_PROJECTION_AVERAGE`. No sure match, no row, an unknown kickoff, Sleeper
  down, a Sleeper read before the inactives: as before.

  **After his kickoff** (issue #893). The same read settles the doubt once his game has
  started, so his number, and his win odds, don't drop back to ESPN's at kickoff: the
  inactive list is long out, and Sleeper keeps projecting a player whose game is under way:
  in saved copies of its 2026 projections (weeks 14 and 15) every QB, RB, WR and TE with 5+
  points before kickoff still had his number in all 786 readings within 3 hours after it,
  and the one number withdrawn later went 27 hours after kickoff, for a player tagged Out.
  So a missing number then means he was scratched. No change was seen between a read just before and just after
  kickoff, for ESPN at 0 or above 0 (a fresh visit during the game too: he has points
  left, not "final"). Sleeper leagues already counted a read after kickoff in full. The
  news alert for a Questionable player whose doubt is settled with a number above 0
  (`inactivesOut`) says "The inactives are out and he is still projected to play." and
  doesn't ask to check them; a number of 0 keeps the old wording.

  **ESPN at 0** (issue #809). ESPN sometimes projects 0 for a Questionable player who
  plays (4 of 34 among the 400 most owned, Sleeper above 10). When the read above settles
  him and ESPN's number is 0, Sleeper's number in the league's scoring is his number
  (a fresh ESPN visit after the inactives with Sleeper read after them too gives the same).
  Before the inactives (issue #932) he counts the Questionable share, 0.63, of Sleeper's
  number (and the rain share), as every Questionable player does, instead of 0: one number
  for the Lineup tab, Waivers, trades and the alerts, and he is an ordinary starter, not a
  hole. The Lineup tab keeps both numbers in view ("Questionable: ESPN projects 0, Sleeper
  16.7. Counted at 63% of Sleeper's number until the inactives are out."). The 0.63 is not
  measured for the few players ESPN has at 0: this is consistency with every other
  Questionable player, not a gain. Without scoring rules, Sleeper at 0 or
  no row, Out, Doubtful, IR: unchanged. The read time and
  the answer ride in the kept news statuses (`SleeperStatus.word_at`, `number`), so every
  page (Lineup tab, kickoff alert, waivers, trades) and a league restored after a restart
  count the same number. Without it, real 2023-24 leagues lost 0.15 points a week
  [-0.41, +0.12] (0.39 if scratched players are never noticed).

  ESPN's number next to the player's own healthy number (his other weeks), 2026:

  | Status | Read | Player-weeks | Share of his healthy number |
  |---|---|---|---|
  | Healthy | weeks 1-14, as ESPN keeps them | 1,664 | 99.5% [99.3, 99.7] |
  | Questionable, played | weeks 1-14, as ESPN keeps them | 83 | 98% [94, 101] |
  | Questionable, ESPN not at 0 | weeks 15 and 16, before kickoff | 28 | 98% [94, 103] |
  | Questionable, both rows together | | 111 | 98% [95, 101] |
  | Questionable, ESPN at 0 | weeks 15 and 16, before kickoff | 5 of 33 | 0% |

  Questionable players averaging 8 or more PPR points (final report, snap counts):

  | Seasons | Player-weeks | Played | Worth next to a healthy player |
  |---|---|---|---|
  | 2018-2023 (fit) | 977 | 70% [67, 74] | 61% [57, 66] |
  | 2024 | 138 | 69% [60, 77] | 65% [54, 76] |
  | 2025 | 120 | 73% [63, 81] | 68% [56, 82] |
  | 2026, weeks 1-15 | 103 | 74% [65, 82] | 64% [52, 77] |

  Played by last practice, 2021-2025: full 90%, limited 73%, none 53% (we have no
  practice reports live, so the factor goes by status alone). Doubtful, all players:
  1 of 265. In a replay of real 2025 lineups the factor gained +0.70 points a week
  [+0.2, +1.3] for a lineup set once, +0.33 [+0.1, +0.7] with late swaps. Sleeper
  leagues do the same: "Questionable players on Sleeper leagues" above.
* **Injury news** (`waivers/espn_news.py`): the rosters are ESPN's, from
  the last read; the injury statuses are Sleeper's where Sleeper has news about the player
  since that read (a read newer than the news wins; only Sleeper's news time counts, not a
  re-projection, and news that makes him healthier than ESPN had him counts only 24 hours
  after the read, a judgement that isn't measured). Players are matched as the draft feed
  matches them (ESPN id, then name, position and team); no sure match, no row this week,
  or a team defense: ESPN's status stays. The week's number stays too, cut
  by the chance to play when a status got worse; one that was 0 because he couldn't play
  becomes his per-game number once he has no status at all. The answer is worked out again when asked for, at most
  once per news refresh (5 minutes in a news window, 30 otherwise), waits at most 3
  seconds for Sleeper, and marks changed players. Once the NFL week has passed the week
  of the read, waivers and the Lineup tab answer 409 ("open it on ESPN again") instead of
  showing last week's moves; the trade analyzer still shows the league as read. `ONTHECLOCK_ESPN_INJURY_NEWS=false` turns all of this off.
* **Kept**: the latest advice per account and league, in memory (at most 10 leagues an
  account, dropped after 7 days), with what was sent, compressed (40 MB in all, the account holding the most gives up its oldest first), to apply newer news to. With a data key (`ONTHECLOCK_DATA_KEY`) and accounts, what
  the extension sent is also kept sealed beside the accounts file, and the first ask after a
  restart works the advice out again from it; without one a restart forgets it until the
  extension sends again. The same holds for every ESPN league page (trades, report card,
  power rankings, playoff odds, rivalries, scouting, practice leagues): `GET /api/v1/espn/leagues` and `GET /api/v1/espn/leagues/{id}/waivers`.
  "Per account" is the caller's key: an account key or Google sign-in is the account,
  but the operator's shared token (or a local server with no keys) is keyed by the
  client's address, so a phone on another network won't see what the PC's extension
  sent. Use an account on both the extension and the League page.
* **Cost**: the advice runs in a worker thread (`asyncio.to_thread`, for Sleeper too),
  and a lineup may have at most 10 starters of one slot and 40 starting seats
  (`MAX_PER_SLOT`, `MAX_SEATS`; a Sleeper lineup over 40 is bad data). The biggest
  snapshot allowed (32 teams of 60, 2,000 players, 40 seats) takes about 0.2 s.

Shapes checked read-only on two real leagues on 15 December 2026 (league settings,
rosters with projections, the free-agent filter); the first full run of the extension
on a live league is still to be checked.

### An ESPN read with something missing

The extension leaves out what ESPN's answer lacks, so a renamed field looked like a league
whose players score 0, whose lineups are empty or whose games never start.
`waivers/espn_whole.py` refuses such a read (422; the extension says nothing, as opening the
league again doesn't help): no NFL team, name, projection or season projection for nearly
everybody, no lineup on any team from week 2 on, rosters or teams cut off, the person's own
roster empty, or another that had players in a read of the last day (not in a Knockout
league). The last whole read of the week stays, and the pages say how old it is; without one
they ask to try again in a minute (502). A read without injury
statuses or without free agents is taken, and the page says so. One roster that comes back
partly is not noticed: it looks like a short bench.

### The floor on ESPN league pages (issue #671)

ESPN pages keep ESPN's numbers for this week and for every QB, RB, WR and TE, with a floor
of 6 for them. Kickers and defenses take the Sleeper pages' corrected estimate for later
weeks ("Kickers and defenses" above), from this season's games in the league's scoring
(`waivers/espn_form.py`). Kickers are matched to Sleeper as for injury news, defenses by
NFL team. A kicker or defense keeps ESPN's number with no sure match, with nothing known
about them, when ESPN gives them no points at all, or when Sleeper's weekly stats can't be
read within 3 seconds. The first read after a server start takes longer than that, so a
league worked out without the values asks for them again the next time it is looked at. A move for a kicker or defense needs 6 only when they and every one
of your own players at that position have the corrected value, else 10.
`ONTHECLOCK_ESPN_WAIVER_FORM=false` turns both the values and the lower floor off (so does
`ONTHECLOCK_IN_SEASON_FORM=false`).

Measured on made-up 12-team PPR leagues, 2026 weeks 5 to 15: every team does the same
through week 4, then one seat follows the advice on ESPN's numbers as they stood that week
(ESPN's rest-of-season projections, saved 139 times from 22 September to 22 December 2026
by a public repository). Points a week against the ESPN page before this change (floor 10),
ranges resampling leagues and players:

| Version | 170 leagues | 130 other leagues | All 300 |
|---|---|---|---|
| Floor 8 | | +1.38 [-1.3, +4.4] | |
| Floor 6 | +1.54 [-1.8, +5.4] | +2.26 [-1.1, +6.0] | **+1.85 [-1.0, +5.3]** |
| Floor 5 | | +2.51 [-2.0, +7.4] | |
| Floor 6 for QB, RB, WR, TE, 10 for K and DEF | +0.82 [-2.0, +4.0] | +1.27 [-1.4, +4.5] | +1.01 [-1.3, +4.0] |
| Floor 6 with corrected K and DEF (shipped) | +1.51 [-2.6, +6.1] | +2.23 [-1.9, +6.8] | **+1.82 [-2.0, +5.8]** |

Past weeks use each week's official injury report and roster status. Moves go from about
4.6 to 7.3 a seat. The gain is about the size of the Sleeper pages' (+1.45), and it is
**not proven**: one season, the same players in every column, 9 versions tried, and every
range includes 0 (resampling leagues alone, every row is above 0). Floor 5 is no surer than
6. Limits: the saved files had no kickers or defenses, so Sleeper's season number per game
stood in for ESPN's and the kicker and defense part is not measured on ESPN's own; this
week's numbers were Sleeper's in every version. On the one real ESPN league looked at, a
floor of 6 on ESPN's own defense numbers added defense moves promising 6 to 8
points, which is why the corrected values come with it. Issue
[#646](https://github.com/CalebM1243/OnTheClock/issues/646) checks the floor on 2027.

### Locked roster spots, and the Sunday look on ESPN (issue #725)

ESPN locks a player's roster spot, not only their lineup spot, once their game starts. So in
an ESPN league a player whose game has started, or whom ESPN marks `rosterLocked`, is never
offered as a drop, on the bench or not: not in a move, a defense swap, a trending player's
drop or the cut for a player leaving IR. The next best move that needs no locked player is
shown instead, or none. A locked player isn't moved to IR either, and while a locked player
in IR has to come out, no add is offered. When the locks are why there is no move, the tab
says so instead of saying no add is worth it. An older extension sends no flag, and the schedule decides. The
flag is still to be checked on a real page (a Sunday in September 2027).

Sleeper leagues lock the bench only where the league switches on `bench_lock` (230 of 931
real public 2025 leagues). There a bench player whose game has started is not offered as a
drop either, nor moved to IR. A claim runs after the games, so from the week's first Sunday
kickoff until Sleeper's week turns a claim for a player on waivers may still drop him. Where the lock was on, 3 of 1,670 free-agent and
claim drops in 110 leagues over four weeks hit such a player, against 108 of 1,440 where it
was off; 28 claims made on Sunday did drop one with the lock on. Whether Sleeper lets a
locked bench player move to IR isn't known, so he is left where he is.

Measured on 1,353 teams of competitive managers in real 2022 to 2025 Sleeper leagues (the
part we tune on), replayed with ESPN's standard scoring, lineup, bench, IR and waiver rules.
Points a week:

| | | by season 2022 to 2025 |
|---|---|---|
| Wednesday and again Sunday at noon Eastern, less Wednesday only | **+1.90 [+1.45, +2.36]** | +2.07 +1.66 +1.86 +2.00 |
| The same if we never lost a claim to a rival | +1.13 [+0.77, +1.50] | +1.33 +0.85 +0.98 +1.35 |
| A floor of 2 and the new Wednesday forecast (#723, #724) on top of that | +0.46 [-0.32, +1.25] | -0.13 -0.33 +0.44 +1.83 |

So looking again on Sunday is worth about 1 to 2 points a week. It is not an edge over
competitive managers. ESPN's own projections couldn't be used (none exist from before
2026), and these are not leagues held back to confirm it. The lower floor and the forecast
stay off in ESPN leagues: they passed on Sleeper leagues, but under ESPN's rules the gain is
not shown.

## ESPN look-back pages in a new season (issue #1038)

ESPN keeps a league's number from year to year, and a finished season's history is kept
for 180 days. Playoff odds, Power rankings, Rivalries, Trades and pickups (with What if,
Luck, Lineup regret, Season recap and Managers) and Draft vs reality all read that kept
history. Once the person's newest waivers read of the league is of a newer season
(`api/look_back.py`), last season's history is never shown as this one (nothing is
deleted). The answer is then:

- no history of the new season and that read is for the league's first week (a guillotine
  league's own `firstScoringPeriod`): 409 "This page starts once week N has been played."
  The pages show it as a calm notice, without Try again;
- no history and any later week: the 404 of before;
- a history of the new season (once the extension sends one): that history.

Without a waivers read of a newer season the kept history answers as it did. The order of
the checks is: the new season's 409, then the 410 and the 404. Sleeper's pages say the
same thing about weeks nobody has played (#1037).

## After the league's last week (issue #813)

Once the league's last week is behind us the waiver and lineup tabs say so in one
plain sentence ("This league's season ended after week N. The pages under More still work.",
a 409) instead of advising on week 18, and the phone alerts stay silent. ESPN leagues
are judged from the schedule (the last week in it) or, when the extension hasn't sent
one, from ESPN's own week passing the end; Sleeper leagues from `playoff_week_start`
and `playoff_teams` (a league that says neither is never judged over; guillotine
leagues keep their own rules; `playoff_week_start` 0 means no playoffs, so never over).
`GET /espn/leagues` also lists a finished league whose waivers read has expired but whose
history is still kept, and its Waivers, Lineup and Trade tabs answer with the plain
"season ended" 409. The "visit is old" mark is kept per account key. The look-back tabs (moves, power rankings, playoff odds)
keep their copy 180 days once the season is over (7 before), so they still open after
the season; a visit older than that shows "Your last ESPN visit is more than a week old".

## Guillotine leagues: bids

In an ESPN Knockout league with FAAB money and **two or more teams still in**, the Waivers
tab's moves come from a plain rule (`waivers/guillotine_bids.py`): add the free player who
lifts the best lineup most over the weeks left, bid a quarter of the money left if he adds 2
or more points a week (else $1), and repeat up to three times. Each claim's drop is
chosen as if the claims above it had lost, so no claim can leave a starting spot with nobody
for it when an earlier one fails (#666, added after the test below). Before week 18, a player averaging 10 points or
more on a club whose playoff seed is settled counts for 28% of his week-18 points (#591);
the check needs week 17's results, so earlier claims are not changed by it. Replayed on
4,000 made-up leagues of 2021-2025 that ran to week 18, the seat that reached the final won
it 71.4% of the time with this against 60.9% without (+10.5 [9.0, 12.0], 95%); the gain
came from 2023 and 2024, when stars' clubs had settled, and 2025 changed almost nothing.
By season (finals won more per 100, week-18 points): 2021 +3.2, +1.8; 2022 +4.1, +2.5;
2023 +21.4, +14.3; 2024 +31.0, +21.3; 2025 0.0, 0.0. The range resamples leagues within
these five seasons, so it says nothing about how much another season could differ.
The 72% was measured on years that include these, so this is not an independent check, and
ESPN's own projections may already mark some of these players down. Both versions also set
the last lineup without the discount, so the one without it starts resting stars a manager
who reads the news would bench: the real gain is smaller. On Sleeper, the moves are the
usual ones: nothing else is tested.

**More than six teams left (#920).** The same rule, but a free player's lift is counted over
this week and the next three only (never past the league's final week), not over all the
weeks left; that was not tested early. Up to three claims, a quarter of the money left on
each who adds 2 or more points a week, else $1. With six or fewer teams left nothing changes
(a test checks every answer). Against active managers' own bids, early part only, titles per
100 leagues (95% range): 2023-25 made-up leagues copying real bids, +5.7 [+4.3, +7.2]; 286
real 2025 Sleeper Chopped leagues replayed, +7.2 [+5.1, +9.2]; if a quarter of the rivals do
the same, +2.5 [+0.6, +4.2]. Independently rechecked with numbers known on Tuesday only: +9.1
[+6.9, +11.4] on real leagues. Limits: one season of real bids, Sleeper managers only, ESPN
managers untested, season luck is not in the ranges (2024 alone +1.9, and -0.8 with 18
teams); only +2.9 [+1.3, +4.6] without the rule from six teams down; never bid over 40% on
one player; real managers who bid 15-40% early did not win more (-4 [-9, 0]), so this is
shown in replays, not yet in real life. Other bid sizes (6% a point up to 40%) looked level
and are not used. The Waivers tab says so. The early-weeks simulation and its pre-registration
are not in the repo: they are in the project files folder for the guillotine-early test (results,
pre-registration and code), with the recheck in the edge-audit results; `guillotine_backtest`
replays only the six-teams-down half.

### The test

`python -m ontheclock.waivers.guillotine_backtest` (design and pass rule in issue #554,
written before the code): twelve made-up teams draft on preseason projections; from week 5 the
lowest score is out each week and its players go to a blind-bid run. Rivals follow made-up
habits ($1 bids, today's helper, big bids on the best released player, steady spending).
Weeks are scored with real results, dealt among similar players in each world so ranges see
that leagues share a season.

Seasons 2023-2026, late phase, 2,400 leagues, read once on 22 December 2026 (code at `c483ab23`):

| Claims by | Titles per 100 |
|---|---|
| the simple rule | 29.0 |
| a season-simulating engine | 25.2 |
| today's helper | 17.5 |
| nobody | 13.9 |

The simple rule beat today's helper by 11.5 [8.0, 15.0] and no claims by 15.1 [11.7, 18.5]
(97.5% ranges), in all four seasons. It beat the engine by 3.7 [0.6, 6.8], so the engine was
not shipped. The engine's chances of being knocked out missed by 11 points in the highest
group (said 49%, happened 38%) in the first scoring, which left the last week's forecasts
out, so none are shown from it.

### Checked again with real managers' habits

Later the same day, 352 real 2025 Sleeper guillotine leagues were collected (290 usable).
With three to six teams left, managers' top bid on an add worth 2 or more points a week was
a median 32% of their money (middle half 15% to 52%). Rivals that copy their claim lists
give, in 2,400 made-up leagues on 2020-2025 (95% ranges): the simple rule 23.4 titles per
100, today's helper 15.7, no claims 11.2; the rule beat the helper by 7.8 [5.1, 10.2] and no
claims by 12.2 [9.9, 14.7]. Bidding 10%, 25%, 40% or 60% of the money on big adds tied; 90%
lost 5.8 [3.5, 8.0]. In 220 real leagues replayed from six teams left: 27.2, 20.9 and 11.3
(one season, so support only; its projections leave out players who did not play that week,
for every arm).

**Small bids** (#666): four other bid sizes, written down first, were compared with the
25% / $1 rule. The best on 2020-2022 (5% instead of $1 while a rival has money) gained
+0.6 [-1.2, +2.2] on 2023-2025, so $1 stays.

**Safe drops** (#666): on 2,400 made-up leagues of 2023-2026 (rivals as in the first test),
the final drop rule took 29.8 titles per 100 and the old drops 30.0, -0.2 [-1.2, +0.7]: it
is there for safety, not for more titles.

**Limits**: the first test's rivals are made up and mostly bid little, and the real bids come
from one season of Sleeper leagues, not ESPN. The test had no kickers or defenses and used the backtest's projections, not
ESPN's.

## Sleeper guillotine ("Chopped") leagues

Sleeper's own format: every team plays the whole league each week, the lowest score is
out and that roster goes to waivers
([Sleeper's page](https://support.sleeper.com/en/articles/12005468-introduction-to-chopped-leagues)).

Checked on 2026-12-22 against one real 18-team 2026 league: `league.settings.type == 3`
means Chopped, `roster.settings.eliminated` is the week a team was chopped (its roster is
then empty), and `league.settings.last_chopped_leg` is the last chop. The first type 3
league the server or a crawl reads is logged once: the names and types of its settings and
roster settings, no values and no ids.

* **Who is out**: a team stamped with a week up to the current one. A team Sleeper says
  nothing about is out only if its roster is empty once the league has a scored week.
  Anything else (no counter, odd values) is unknown: the team is in and its money unknown.
* **Weeks**: one chop a week (more, if the league has chopped more than one a week) until
  one team is left, never past week 18. Moves and alerts count weeks to that week, not to a
  playoff week.
* **Advice**: a chopped team's players are free even where Sleeper still lists them. A team
  that is out, or a decided season, gets no lineup, move, alert or bid. The moves for a
  living team are otherwise worked out as in any league.
* **League page**: the Waivers tab shows the guillotine card; tabs that assume head-to-head
  games show a note (`GET /api/v1/sleeper/leagues/{id}/format`). A commissioner-run
  guillotine league set up as redraft is not detected.

## This week's numbers without Sleeper

`waivers/own_week/` is our own forecast of this week's PPR points for QB, RB, WR and TE, a
fixed linear formula per position over free data. It stands in only when Sleeper's weekly
numbers can't be read (issue #619).

**When the pages use it.** On the Sleeper League pages (waivers, lineup, trades), and only for
the server's owner (the shared token, or an account with an admin email). Set by
`ONTHECLOCK_WEEKLY_SOURCE`:

- `auto` (default): Sleeper's numbers whenever they can be read or a kept copy is under an
  hour old. The stand-in only when that read fails, or Sleeper answers with fewer than 100
  quarterbacks, backs, receivers and tight ends with points.
- `own`: always the stand-in.
- `sleeper`: never.

It also needs `ONTHECLOCK_OWN_WEEK_DIR` (the image sets `/data/own_week`, about 150 MB).

One source for the whole page: every skill player gets the forecast (in the league's scoring,
times the chance to play), and the page says so. Kickers and defenses get `FORM`. If the
forecast can't be made (files missing or behind, or no preseason ranks), everyone gets
`FORM`, and the page says that instead. Later weeks come from `FORM` without the mix with
this week's number, which was only tested with Sleeper's. Sleeper's league, roster and
player endpoints are still needed. A background thread fetches the files from August to
February; no page waits for a download.

Squared error of this week's points, for players who played (lower is better). The
constants were fitted on seasons through 2024 and the test was run once.

| | 2025 | 2026, weeks 2-13 |
|---|---|---|
| `FORM`, as the site runs it | 43.47 | 44.99 |
| Weekly expert ranks (Friday) | 41.63 | 43.27 |
| This forecast | 41.12 | 42.53 |

**Compared with Sleeper's own weekly number (#620), the two were level** on 2025 and 2026
(squared error 41.79 against 41.75), so ours stands in when Sleeper's can't be read and adds
nothing on top.

**The port.** Run from the downloaded files over 2025 weeks 2-17 (3,597 player-weeks, with
the game weather the research saw), 98.8% of players come within 0.05 points of the
research's numbers. 99.5% do when the week's players and positions are also taken from who
played, which the research knew and a live forecast can't.

**Inputs.** nflverse weekly stats, snap counts, weekly rosters, injury reports and
schedule; ffopportunity expected points; DynastyProcess player ids and FantasyPros ranks.
If stats or expected points are behind the last finished week, or there are no preseason
ranks, there is no forecast. A missing injury report, roster or line has a stand-in
(Sleeper's tags and teams, the team's own average). Weather is unknown before a game and
counts as calm.

**The preseason ranks** are only online until week 1, so `OwnWeekStore.refresh` has to run
from August to keep a copy. They are for personal use only: never committed, never
sent in a response, and the stand-in is off for every other account.

**Not yet measured:** when Friday's injury report reaches nflverse. It needs a Saturday run
during the 2027 season (issue #619).

## The Wednesday forecast of each player's next four weeks (issue #723)

`waivers/wednesday/` forecasts each QB, RB, WR and TE's PPR points in weeks N to N+3 (a
missed game counts 0) from what is known on Wednesday of week N. It corrects the app's own
number: per position, the average of a fixed linear formula and a fixed set of trees
(`model-new.json`; never refit). Kickers and defenses keep today's numbers. It shows
nothing by itself: the waiver tab uses it in issue #724.

**What was measured.** Its squared error on free agents was 12% lower than the app's own.
It is one of three parts of a version (this forecast, a floor of 2 points with up to 4
moves, a second look on Sunday) that passed one run on leagues never used before: 2,605
teams of competitive managers in real Sleeper leagues, 2022-2025.

| Points a week | | by season 2022-25 |
|---|---|---|
| The version less Wednesday-only advice | +3.24 [+2.49, +4.09] | +2.63 +2.22 +3.65 +4.45 |
| The version less today's helper used on Wednesday and Sunday | +1.23 [+0.61, +1.91] | +0.56 +0.87 +1.69 +1.80 |
| The version less the real managers | +0.03 [-0.99, +1.14] | +0.49 -1.19 +0.50 +0.32 |
| The version less the same managers' rosters under the app's lineup rule (pickups alone; rebuild of 26 Dec 2026, 1,961 teams that never traded) | -0.85 [-1.62, -0.09] | -0.59 -1.92 -0.45 -0.46 |

A second replay written from scratch on the same leagues gave +3.15, +1.21 and +0.01 for the three rows above. The row "less the real managers" compares the app's pickups and the app's lineup rule with the managers' pickups and their own lineups; that lineup rule alone is worth +0.86 [+0.56, +1.15] on the managers' own rosters in the rebuild.

*The replay behind this table left a small lean toward our side: read the figures 0.1 to 0.3 a week lower (see "What the Sunday look is worth").*

**What may be claimed:** about 3 points a week over Wednesday-only advice. Pickups and the
app's lineups together are level with competitive managers' own teams; on pickups alone the
app is still about 1 point a week behind them. It is **not** an edge over them.

**This week is Sleeper's number (issue #1881).** Until 26 December 2026 the live page
valued a forecast player's coming game from the forecast alone, which is made from last
week's games and last week's final injury report, and left Sleeper's current projection
out (only a tag that rules a player out got through). For the two days in which most claims
are made the page knew less than a manager looking at Sleeper. Now the week being decided
is today's number for everyone: Sleeper's current projection, with the Questionable
markdown. The next three weeks stay the forecast's, and later weeks and points per game
move as the forecast did. One exception: a player Sleeper lists no points for this week,
though the forecast has his team playing and no tag rules him out, keeps the forecast's
number.

Why: in a replay of 1,473 competitive teams, 2022 to 2025, pickups alone, the tested
version is 0.70 points a week behind the competitive manager [-1.50, +0.06]. With this
week's kickoff number read on Wednesday it is level (+0.22 [-0.58, +0.99]), a gain of
+0.92 [+0.39, +1.44], up in 4 of 4 seasons. The kickoff number knows later news too, so
that is a ceiling. With only news that was public by Wednesday morning the gain is +0.20
[-0.15, +0.57]. Expected on the live page: +0.2 to +0.9 a week. "Level" is the most that
may be said; nothing found puts the app ahead on pickups.

**Not known:** none of this is shown for the live page. Nobody saved Sleeper's midweek
numbers before 14 December 2026, so no past season can replay what the page reads on a
Wednesday. The 2027 season is the first that can (issue #1883). ESPN leagues were not
tested, and always read the current number.

**The port.** The live path, run from downloaded files over 2025 weeks 2-17, comes within
0.05 points of the research's answers for 98.4% of its 21,306 player-weeks-ahead. **The
issue's bar was 99%, and this misses it** because of one thing: nearly
all the rest is the order of **tied expert ranks** (about 470 ranks of players far down a
list), which the research broke in no reproducible order. With its order, 99.7%.

**Inputs.** Sleeper weekly stats (the ones the form estimate reads) and preseason
projections; nflverse injury reports, weekly rosters, schedule with lines, and play by
play ("was injured during the play"); FantasyPros ranks through DynastyProcess (the last
preseason list, and weekly and rest-of-season lists of the eight days before Wednesday).

- No forecast: week 1 or 18; before every game of week N-1 is over and in Sleeper's stats;
  no schedule, or no rosters for week N-1; a file cut off; a read that takes too long.
  The caller then keeps today's numbers.
- Filled in: no injury report (nobody listed, logged), no lines copy (the team's average,
  or 21.5), no play by play (nobody hurt), no expert lists (as the research did).
- Only players the research forecast get one: the best at each position, those high on an
  expert list, and the next in line behind a hurt starter.

**The background job** runs in the weekly stand-in's thread (every 12 hours, August to
February) and needs `ONTHECLOCK_OWN_WEEK_DIR`. Three sources are overwritten, so it keeps
copies: each Wednesday's lines, each dated rank list, and the preseason projections. **It
must be running from August**: the preseason ranks are only online until week 1.

**Cost.** About 1.5 s, once per week and data copy (not once per league). The job reads
only the roster columns it uses; reading all of them took about 100 MB more. Measured
on a cloud machine as a local server limited to 512 MB, over four refreshes: its
processes peaked at 320 MB with the job and 265 MB without it, with no draft running.
The server itself has not been measured.

**Personal use.** The expert ranks may serve the owner's account only, so the caller of
`WednesdayStore.week` asks only on the owner's behalf.


## Opening Waivers and Lineup fast (issue 784)

What a League tab waits for, in order of what it cost on a real 16-team league in week 16
(Waivers' first open after a restart: 8.2 s, after 40 minutes: 3.1 s):

- **Reads side by side.** League, rosters, users, NFL state, the user and the trending
  list (`WaiverService.advice`, `LineupService.week`, `TradeService.league`) are read
  together, as are this week's, next week's and the season's projections (`_numbers`), the
  two weeks of transactions (`_addable`) and, on Lineup, the matchups beside the players.
  `settled` waits for every read and `value` raises an answer's error where the sequential
  code would have awaited it, so the error that won before still wins (unknown league or
  user 404, out of season 409, bad data 502, Sleeper down 503) and no read is left running
  unobserved. The weekly stats read is **not** in a group: a slow or failed one must fall
  back on its own within `WEEKLY_READ_SECONDS`. At most 6 page reads run at once.
- **Season stats rebuilt only when the rows change.** After 30 minutes the season
  projections are read again. When the new rows equal the kept ones, `_rows` keeps the old
  list and its `same_since` time, and `_season_stats` is keyed on that time, so the built
  stats stay. `read_at` still shows the newest read.
- **Warm-up after a start** (`ONTHECLOCK_LEAGUE_WARM_UP`, on by default). Once the server
  is up, a background task (`WaiverService.warm`) reads this and next week's projections,
  the season's, this season's weekly stats, the schedule and ESPN's week through the stores
  the pages use. Regular season only, once, never blocks startup or `/healthz`, never
  raises, and is cancelled at shutdown. What the first page still pays is CPU: building
  the stats, the outlook and the lineup search.

## Asking about two named players (issue #1147)

Read-only routes answer questions the waiver page doesn't: "should I drop A for B?"
and "how does this player look?". They give the page's own numbers for exactly the
players asked about, and change nothing: the page's advice is built by the same code it
was before (`waivers/live.py` `prepare`, `waivers/service.py` `advice_inputs` and
`waivers/espn.py` `espn_inputs` are the parts of it that were split out to be shared),
and `tests/unit/test_waiver_answers_unchanged.py` compares every answer with what the
code gave before the split.

- `GET /api/v1/sleeper/leagues/{id}/swap?user=&add=&drop=` and
  `GET /api/v1/espn/leagues/{id}/swap?add=&drop=`: the gain from adding `add` and
  dropping `drop`, this week and over the weeks the page counts (four), priced by
  `Helper.roster_value` before and after, which is how every move on the page is priced.
  So a move the page suggests gets the gain it shows (a named test checks it on a full
  roster, an open spot and an open IR slot, on Sleeper, ESPN, and a guillotine league on
  each). The answer also has the page's own best drop for `add` (`bestDrop`, from
  `Helper.add_value`), the floor a move must clear to be suggested, whether he is free
  (`free`, `owner`, and `addable` as on the page) and why the swap can't be made when it
  can't: `allowed` is `false` with `reasons` for a player on another team, one already
  yours, a drop who is not yours, locked or frozen, in an IR slot, one we can't value in a
  league that starts defensive players, or a move over a position limit. It is still
  priced where that makes sense. `drop` can be left out: on a full roster the page's own
  drop is used (`dropChosen`), or the player to move to an open IR slot (`toIr`), and on
  a roster with a free spot nobody is dropped.
- `GET .../leagues/{id}/player?user=&name=` (Sleeper) and `.../player?name=` (ESPN): one
  player's position, team, status, who has him in this league or that he is free, what the
  waiver page shows for him this week (`projected`, `counted`, the same numbers as the
  Waivers and Lineup tabs), and his expected points for this week and each later week the
  page counts. `thisWeekSource` and `laterWeeksSource` say where each number comes from; in
  a Sleeper league the later weeks come from Sleeper alone.
- `GET .../leagues/{id}/players?user=&position=&who=&over=&sort=&page=`: every player of the
  league, fifty a page, for "All players" (`api/player_list.py`, issue #2008). `who` is `all`,
  `free`, `taken` or `mine`; `over` is `season`, `4` or `1` (the weeks behind us); `sort` is
  `points`, `per_game`, `ahead` (this week, as the Waivers page shows it) or `name`. The points
  are added up as the player view adds them. With `show=use` each row also carries `use`
  (issue #2080): snap share (his snaps over his team's in the games he played), touches,
  targets, carries, touches inside the 20, catches, yards, touchdowns and, for quarterbacks,
  passes, passing yards and touchdowns and interceptions, each a sum over the weeks asked for
  (`waivers/use_totals.py`, read as the player view reads them). `sort` takes each of those
  names too. A number the stats don't have is null, never 0, and sorts last. It gives no
  advice. One league is worked out once and kept a minute. ESPN players with no sure match are left out and counted (`hidden`).
- `GET .../leagues/{id}/free?user=&position=` (Sleeper) and `.../free?position=` (ESPN): the
  league's free players to browse, for the "Best free players" card on the Waivers tab
  (`waivers/free_list.py`). With `position` (QB, RB, WR, TE, K or DEF) the 25 free players
  expected to score most over the weeks the page counts; without it the best three of each.
  Each has his points this week and over those weeks, and what adding him would add to the
  team with the page's own drop (`gain`, `drop`, `toIr`, `clearsFloor`): the numbers the
  swap answer gives when no drop is named, and a test holds the two together. A move the
  league doesn't allow has no gain. They stand in the order of that gain, then of points.
  The list is not advice of its own and changes none: it lets a person look past the few
  moves the page names. The roster's worth and the free agents' level are read once per
  list (`_Pricer`), not once per player as `Helper.add_value` does, so a list of 25
  answers in about 0.2 seconds; the helper itself is untouched.
  On the page (`clients/src/league/FreePlayers.tsx`, #1961) each is a slim row: his points this
  week and "+0.9 for you". What the gains share (the weeks, the drop, "None is worth a claim
  yet") is said once over the list, and the figures of a player who helps open his row, one at
  a time, with the whole sentence and "Drop someone else". The look-up field stands in this
  card (Yahoo, with no list, keeps it as a card of its own). With no move to make, the moves
  card above is one calm row and its "About these numbers" fold moves to the foot of this
  card. From two columns up the card stands under the moves, in the wide column.
- Owned and started percent (#2004, `waivers/ownership.py`, `api/ownership.py`): free players and
  the player view carry `owned` and `started`, whole percents of Sleeper leagues, and the player
  view `ownedChange`, points against the week before. Sleeper's numbers in an ESPN league too
  (matched by name, and said as such on the page). Shown only: no advice, order or alert reads
  them, and they never say who has a player in this league. One read a week's list serves
  everyone for 6 hours; a failed read falls back on the last good one for up to 3 days, then on
  nothing. A player not on the list shows nothing, never 0%; under half a percent is "Under 1%".
  Regular season only. The feed is not in Sleeper's public documentation, so the page is complete
  without it and the daily outside look (`outside_ask.py`) reports when it stops.
- `GET .../leagues/{id}/drops?user=&add=` (Sleeper) and `.../drops?add=` (ESPN): what adding
  one free player is worth with each player of the roster dropped in turn, for "Drop someone
  else" under a player of that card (`waivers/drop_choices.py`). Each line is the swap
  answer's own gain for that add and that drop (a test holds the two together); the page's
  own drop is marked (`pages`) and stands first among equal gains; a player who can't go
  (locked, worth keeping, a position limit, one we can't value) has no gain and says why
  (`reason`), last. A player who can't be added at all gives `reasons` and no choices. Like
  the free list it is priced on a thread in the caller's turn.
  The page (issue #3097, `league/drop-groups.ts`) puts choices whose number prints the same
  under one head, "Any of these", the page's drop first and then the fewest points a game;
  each row has the player's points a game and, where it matters, "Out", "On a bye" (from the
  lineup the device kept) or "Starts for you".
- `GET .../leagues/{id}/owners?ids=` (Sleeper's takes `user=` too): who has these players, by
  Sleeper's id, for pages that mark them (issue #2262; `league_owners.py`, `api/owners.py`,
  `clients/src/site/owners.ts`): yours, taken and by which team, on waivers, or free. A player
  left out is not known and is never called free: on ESPN that is a read older than a day, or
  a player who can't be matched (by ESPN's number, else one name and position). Server pages
  use `espn_league_owners_of` and `sleeper_league_owners_of`.
- `GET`, `PUT` and `DELETE .../leagues/{id}/followed[/{playerId}]` (Sleeper's `GET` and `PUT`
  take `user=`): the players the caller follows in this league (issue #1980; `followed.py`,
  `api/followed.py`), at most 30 a league, sealed on disk in `followed.sqlite3`. `GET` says
  of each what the `player` answer says (status, owner, `addable`) with `thisWeek` and
  `ahead` (the weeks the page counts), in the order followed; the league is read once for
  all of them, and not at all when nobody is followed. A followed player now on your team
  leaves the list. One no longer in the league's player list stays, with `listed: false`
  and his name as last known, until removed.
- `GET .../leagues/{id}/players/{playerId}?user=` (Sleeper) and `.../players/{playerId}` (ESPN):
  what the player view shows (`api/player.py`). `ahead` is the answer above, `restPoints` its weeks
  after this one, and `games` and `season` are this season's weeks so far in the league's scoring
  (`waivers/player_games.py`). Out of season it is still a 200: `ahead` is `null`, `closed` says why
  and the games stay. It reads nothing the Waivers and Lineup pages do not read, and gives no
  advice. Once his game has started, `matchup.scored` is what he has in it: Sleeper's own matchups
  for a player somebody has, ESPN's number at the last visit (`scoredAt` says when, if his game
  was still on then). It is `null`, never 0, when nobody has told us.
- `latest`, when Sleeper says anything new about him: `depth` (his place on his club's depth
  chart, "2nd RB", from the player list read once a day), `adds` (times added across Sleeper in
  the last day, when he is among the 200 most added) and `newsAt` (when Sleeper's news about him
  last changed). Sleeper gives no headline, so the page shows none.
- The player view asks `swap` for a free player and says in a line whether he helps
  (`clients/src/player/WouldHelp.tsx`). A move the Waivers page or This week last showed is said in
  its row's own words instead, because a row's gain counts the moves above it. Nothing is said in a
  Yahoo or best ball league, where pickups are switched off, or for a team that is out.
- A player is an id or a name. A name that fits two players is a **422** with both in
  `detail.choices`; one that fits nobody is a **404**. Team names are the names the managers
  gave their teams ("Team N" when they gave none), never a username.
- **A Knockout (guillotine) league on ESPN** is valued the way its bids are
  (`waivers/guillotine_bids.py`: every week left alike, four while more than six teams are
  in), not by the helper: `basis` says which, and a team that is out gets that as the
  reason. A Sleeper "Chopped" league is priced by the helper, as its page is.
- **Access and cost.** The routes sit behind the same key, rate limit and per-account
  turns as `waivers` (Sleeper: `league_place`; ESPN: the account's own kept league, so
  another account gets the same 404). A Sleeper league is read for 30 seconds
  (`waivers/swap_sleeper.py`, `CACHE_SECONDS`) and shared by `swap` and `player`: the
  second question about it makes no call to Sleeper. The page itself still reads the league
  on every ask.
## A league that has not drafted (issue #997)

After a week away from the computer (a holiday in August), the phone used to say that no
ESPN league was ever read. Past drafts and the league's shape don't change before the draft, so:

- The extension sends ESPN's `draftDetail.drafted` with the waivers read and the scouting read
  (`drafted`, `null` when ESPN doesn't say). One answer decides the League page's "hasn't
  drafted" card, the kind kept on disk and how long the read lives (`api/waivers._drafted`):
  ESPN's flag when it is there (a keeper league has players before its draft), else the rule
  above (no player on any team in week 1; an empty read later says nothing, so a week). The
  scouting read has only the flag. A read over a week old says "hadn't happened when ESPN was
  last read".
- With `drafted: false` the waivers and scouting reads live 100 days
  (`UNDRAFTED_SECONDS`), kept on disk as the kinds `waivers_pre` and `scouting_pre`
  (`ontheclock.league_copies`). One place decides each life: `ontheclock.keep_seconds`
  (`keep_for`). The next read, with `drafted: true`, puts the week back.
- The League page lists such a league with "Last read on ESPN 9 days ago. Open the league on
  your computer to refresh it." once the read is over a week old. The advice tabs (Waivers,
  Lineup, Trades) never answer from a read over a week old that was kept for weeks: 409, "last
  read before its draft". The scouting report (past drafts) is still shown, with its age.
- A waivers or scouting read that was kept and has run out leaves a marker without data; the
  routes then answer **410** ("expired"), not 404 ("never read"): Waivers, Lineup, the trade
  routes and Scouting alike (`api.waivers.no_espn_read`). The marker lasts a year and
  goes with the account.

## A league that hasn't drafted (issue #954)

Lineup, Waivers and Trades have nothing to read before a league's draft, so the League page
asks first where the league is and shows a card instead of the tab (`DraftGate`):

- **Sleeper:** `GET /api/v1/sleeper/leagues/{id}/format` also answers `name`, `status`
  (`pre_draft`, `drafting`, `in_season`, `complete`, else null), `draftId` (digits only, else
  null) and, only before or during the draft, `hasPlayers` (any roster lists a player, so a
  dynasty league's rookie draft keeps its tabs; null when Sleeper can't say). When a league
  with players has its draft still to come, `draftStart` is its date (epoch ms, null without
  one); This week says when it is (issue #1406). The list at
  `/sleeper/users/{name}/leagues` carries `status` and `draftId` too. A league that can't be
  read gets its tabs as before: nothing is guessed.
- **ESPN keeper league before its draft** (issue #1635): `/espn/leagues` adds `kept` (the
  players on its teams, matched to our ids), `keepersUnset` (a team holds more than the league
  lets it keep) and `myPlayers` (the person's own, for the Keepers page). Worked out from the
  upload already kept; nothing new is read from ESPN. What ESPN really sends for such a league
  has not been seen, so numbers that don't fit say nothing.
- **ESPN:** `/espn/leagues` has `drafted`: true when any team had a player, false only when none
  did in scoring period 1 (before the season), else null (an empty read in season says nothing).
  Only `false` shows the card, without a follow link.
- The state read has a 3 second limit; if it fails or is slow the tab loads as before.
- Before the draft (`league/BeforeDraft.tsx`, its own chunk; #3152): the Draft page (`/app/`)
  owns the person's own draft. The first tab, "Your league", is one row, "Draft in 13 days, you
  pick 3rd", which opens it, with a small practice link; then scouting, league rules, keepers
  (when the league keeps players) and last season, and "Who picks where in round 1"
  (`league/RoundOne.tsx`, from the scouting report) once the order is set. On the day the one
  amber button is "Follow this league's draft"; from an hour before the draft (and while
  drafting) it is "Go to your draft" (`/app/`, by `isNear` in `dashboard/countdown.ts`, the
  Draft page's own rule), and the heading says "Starting now" or "Not started yet" once the time
  has come. It reads the league's settings once and keeps them as "Your league", so the Board,
  Practice and the cheat sheet open filled in. While drafting: "Draft on now". After the
  season (`complete`): "This season is over" and a button to the season recap.
  Until the morning after the Super Bowl a second card, "Still on: the NFL playoffs"
  (`league/StillOn.tsx`, #3175), lists the round's games from `GET /api/v1/nfl/playoffs`, the
  bracket page's own read; before the last regular Sunday it only says when the clubs are known.
  Right under how it ended (`league/WinterCard.tsx`, #3196): "Who to keep" in a keeper league,
  with the Keepers page's last answer when this browser has it; "Your dynasty roster" in a
  Sleeper dynasty league, from the roster page's own read (a failed one shows no card). A league
  whose kind isn't known gets neither. In a dynasty league the rows until kickoff have Rookies
  and Draft class in place of Practice draft.
  From the next visit on, the row of tabs is Off-season, Recap, Standings, History, More
  (`league/after-tabs.ts`, #3175), without a page the league hasn't got; a dynasty league that
  trades keeps Trades in place of History. What the device was last told decides
  (`league/over-leagues.ts`, the first tab's name too), so nothing changes under a thumb, and
  the first drawing has the same row (`data-row`, `site/theme-init.js`). The season's tabs are
  back with the league's next season, at the latest in week 1. Old addresses (`#lineup`,
  `#waivers`, `#trade`) keep the closed page. Until June, Prep asks a finished league for
  nothing (`site/summer-wait.ts`).
- A 409 shows the server's own words (season ended, an ESPN read a week behind) with a way to look
  again; only the server's before-the-season words ("... is for the regular season", "not playing
  this season") become the calm "Your season starts with week 1. This page opens then.", no button.
- The Draft page takes a league's link or number: a link to a Sleeper league, or a long number
  Sleeper knows as a league, follows that league's draft; any other number is a draft as before.
  A league chosen on the League page that hasn't finished drafting is offered by name above the box.
- "Update the extension to compare them." is only said for ESPN, and the rising-player alerts
  suggest no claims to a team with no players.
- Sleeper's 409 for a league past its season (the NFL postseason, or a later season) now says
  "this league's season is over" (`not_in_season` in `waivers/service.py`, used by Lineup, Waivers and
  Trades), shown as "This season is over." and not as "starts with week 1".
- **Week 1 before Sleeper's calendar turns (#1040).** `week_to_advise` in `waivers/service.py`
  (which `not_in_season` now wraps) is the one place that picks a Sleeper league's week; Lineup,
  Waivers, Trades, This week and the alerts all go through `WaiverService.week_for`. When the
  state says `pre`, its season is the league's, the league's `status` is `in_season` (drafted)
  and week 1's first kickoff is at most 21 days away (`EARLY_DAYS`), the week is 1. Otherwise
  nothing changes, undrafted leagues included, and from `regular` on the answer is the state's
  own week. The first kickoff is the schedule's (`GameLines.week(season, 1)`), else
  `season_start_date` from Sleeper's `/state/nfl` (a day, taken as the start of that day,
  Eastern). It is read only for a drafted league in `pre`.
  **Numbers:** Sleeper's week 1 and week 2 projections must read, and at least half of the
  league's rostered QB, RB, WR and TE must have points in week 1 (`pts_std` above 0). If not,
  nothing is advised and nothing is treated as a 0: the page gets its old sentence plus the day,
  "Your season starts with week 1. The first game is Thursday, September 9.", and with no day
  anywhere the sentence is the old one. The client (`notReady` in `clients/src/league/load.ts`)
  shows the dated sentence as it is, calm, no button.
  **Alerts:** the evening-before-the-run message works for such a league (its slate is week 1,
  the first run before the opener); the kickoff messages can't fire since no kickoff is near.
  Week 1's page reads no weekly stats (those are weeks 1 to the week before, none yet), and the
  stats it ever reads are regular-season rows only, so no preseason game counts in a news alert.
  If there is no schedule file or copy, the fallback slate (`current` in `api/waivers.py`) also
  calls the days before the opener week 1 (`opener_near`).
  **Untested on real data:** no backtest of ours covers these days, so the advice before week 1
  is untested; the day Sleeper's calendar turns, and whether Sleeper serves week 1 projections
  in `pre`, are checks in #244. If Sleeper serves none, the pages keep today's sentence.

## Weeks ahead (issue #1978)

`GET /api/v1/{sleeper|espn}/leagues/{league}/weeks-ahead` (and the page of that name under
More) shows every week left after this one: the best lineup by expected points, who is on a
bye, and the starting slots nobody on the roster with more than 0 expected points can fill.
It is worked out by `waivers/weeks_ahead.py` from the same `Context` the pickup pages use,
so it reads nothing new and changes no advice number.

- A later week's points are `outlook`: each player's usual game, with byes and injuries
  counted, not that week's own projection.
- Players in an injured reserve slot are not in the lineups and are named in no week.
- A slot that no player in the league's numbers could ever fill (a Sleeper league's
  defensive slots) is left out.
- A team that has been knocked out gets no weeks, with the reason.
- The page draws a tile a week. A usual week is the middle value of the weeks shown (three or
  more); a week 5 or more points under it says so. The playoff mark comes from the league's
  rules answer, and the Sunday dates are counted from the season's opening Thursday.

## The league's waiver results

`GET /api/v1/sleeper/leagues/{id}/claims?week=` (issue #2203): each run of the week, who got each
player, the other bids and why they failed, and each team's money after the run. Only finished
claims are read, so nothing waiting is shown. Free adds are left out. Sleeper only: ESPN sends no
failed claims. A report, with no advice on bids.

## Who is hurt (issue #2078)

`GET /api/v1/{sleeper|espn}/leagues/{league}/hurt` lists every player on a team of the league
with an injury status, and the hurt free players who matter. It is worked out by
`waivers/hurt.py` from the same `Context` the pickup pages use and changes no advice number.

- Order: your team, the team you play this week, other teams, free. Within a group a player
  whose game is over goes last (`played`: 4 hours after kickoff), then your starters who
  can't play, then the worse status, then the better player.
- A free player is listed when his season's points per game would put him among the league's
  best 100. Per game, not this week's number: a player who is out is expected to score 0.
- Statuses are the site's words. An ESPN league shows what its Lineup tab shows: ESPN's, or
  Sleeper's where its news is newer. The body part is Sleeper's and is often missing.
- Practice reports are not in the lists we hold, so none are shown.
- A starting running back's handcuff comes from the Handcuffs page's list.

## Earlier seasons (issue #2076)

`GET /api/v1/{sleeper|espn}/leagues/{id}/players/{player_id}/seasons` gives a player's
last five finished seasons in the league's scoring: club, games, points, points a game,
place at his position and the main stats. `GET /api/v1/players/{player_id}/seasons`
(`scoring`, `passTd`, `tePremium`) does the same without a league. The page part is not
built yet.

Each finished season is read once from Sleeper's season results, a while after a start
(`waivers/past_seasons.py`), kept packed in `kept_dir/past_seasons/` and never read again;
a file that can't be read is fetched once more. Five seasons take about 1 MB on disk and
3 MB in memory. Requests only read what is held. No advice reads it.

Sleeper's season totals count single-game bonuses (`bonus_rec_yd_100` is the number of
100-yard games, and matched the weeks for 2021 and 2025), so they are paid. A season is
marked "without bonuses" only when the league pays a `bonus_` stat no player of it has.

## All players: one table (issue #2949)

From 1,100 px of window, All players is one table: **This week** (opponent, expected), **So far**
(points, per game, games, last week), **Use** (the position's columns), **On Sleeper** (owned, started,
change in a week) and the bye. There is no Points/Use switch; the page asks for both (`show=all`). Every
column sorts, a second press turns it round (`reverse=true`), and players without the figure are last
both ways. Ownership is Sleeper's, for all Sleeper leagues, so it says "On Sleeper" for ESPN too. A
finished season has no This week, bye or On Sleeper columns. On a phone the Use view's three figures
stand under the name, and a team that has a player is its disc alone.

## My claims (issue #3123)

"My claims" in the moves card opens the waiver-night list: the suggested claims to start from,
their order, bids and drops, and "only if I don't get ..." ties. It works out the most that
could be spent and added from the lines alone, gives the steps to type into ESPN or Sleeper,
and never makes a claim. The list is kept on the device by account, league and week. The code
is `clients/src/league/claims-model.ts` and `ClaimsSheet.tsx`.

Neither site's help says what becomes of two claims with the same drop, so the sheet says to
check the order there. The roster's size and the league's smallest bid aren't sent with the
waiver answer (its bytes are frozen until January's test), so those two warnings don't show yet.

## Your bench against the free players (issue #3153)

Under "Best free players", in the same switch: your bench, least first, each beside the best
free player at his position, green where the free one has more. Starters and IR or taxi slots
are folded. It takes the place of the roster card once the free players are read. The numbers
come with the `/free` answer (`mine`, `best`), priced as the free list prices anyone, so the
waiver advice itself is unchanged. It says nothing about whom to drop.
