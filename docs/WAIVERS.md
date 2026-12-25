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
out". A week-old ESPN read (409) is plain text with a quiet "Look again" button, not an error.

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
| Last week's games all in, this week's first game not started, forecast available | the Wednesday forecast (#723) | 2 | up to 4 |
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

*The replay behind this table left a small lean toward our side: read the figures 0.1 to 0.3 a week lower (see "What the Sunday look is worth").*

So it is about 3 points a week over Wednesday-only advice and level with competitive
managers: **not an edge over them**. The floor alone is not confirmed. The test had no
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

**What became of your claims** (issue #1715, Sleeper only; `claims`, `waivers/claims.py`): This
week says which of your claims in the last run went through and who got the others, until 36 hours
after the run or the next kickoff. It comes from the transactions read for the lines above, so
Sleeper is asked for nothing more (for a lost claim, once a day, for the team names). In 60
finished leagues of 2025, Sleeper wrote the reason on every failed claim. Only "This player was
claimed by another owner." beside another team's completed claim in the same run is called lost
(876 of 1,282 failed claims). The rest are left out: no room on the roster, over the budget, a drop
that has started playing, or no winner to be seen. The winner's bid was never the lower one.

### Who can be added now

Everyone on no roster counts as free for valuing players, but not all of them can simply
be added (`waivers/addable.py`). Each move, defense swap and trending player says which
(`addable`): **add now** (no bid), **claim**, **can't be added today**, or, when it can't
be told, **check that the player isn't on waivers**
(the page names the added player).
