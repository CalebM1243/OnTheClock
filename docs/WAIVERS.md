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
public ids. Times are kept to the minute. Logs and summaries have ids redacted.
Forgotten accounts and leagues are never kept, and `sleeper forget ... --corpus
data\sleeper-seasons --out data\sleeper-seasons-v2` writes a copy without them (it
recognises season shards by name). Format: `ontheclock.inseason.seasons`.

**What it can't see.** Sleeper keeps no old injury news and rewrites old projections,
so replays of 2025 and 2026 see news only through what happened (who played, and how
much). The server's in-season captures (docs/CAPTURES.md) keep real dated projections
and injury status from December 2026 on, for later replays.

## The backtest

```powershell
ontheclock backtest waivers --seasons data\sleeper-seasons --season 2025 `
    --weekly-stats weekly-stats --projections 4-com-projections-2025-season.body.json `
    --part tune [--news inactives] [--strategies nothing,simple] [--seats 4] [--out report.json] `
    [--exclude data\sleeper-seasons-test2]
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

**No future knowledge.** A strategy decides week `w` from the preseason projections
(a payload taken before week 1), the games of weeks before `w`, and the schedule
(which teams play). Its expected points for a player are his points per game times
his chance to play, both from the fitted in-season estimate (`form`, see "In-season
projections" below; `--estimate simple` replays the first one: the projection worth 4
games plus real points, 0.92 / 0.25 to play by his last game). Two news modes:

* `results` (default): the chance to play comes only from games (the run of team
  games he missed, the share he played, how far ahead; 0 on a bye).
* `inactives`: the strategy knows who plays this week, as if all injury and role news
  were read at once. Real news is noisier, so `inactives - results` is an upper bound
  on what reacting fast to news is worth.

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
four free agents per position against the four players the roster misses least) by
how much they raise the roster's value: expected best-lineup points over this week and
the next three, later weeks weighed 0.85 per week, from what was known when the week
was decided (a player who missed his last game is taken to return step by step).
Claims the best pair worth at least 10 points, then the next on the new roster (two at
most a week). FAAB bid: $1 per point gained, at most half the budget left.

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
points a week, so it stays off until the full crawl's tune part shows a gain (and goes
if it doesn't). Scripts and numbers: `/mnt/project-files/waivers/backtest-1215/`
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

**Handcuff experiment (`--handcuff`, off by default).** When a team's lead running back
(most points in games before the decision week, two games or more) may be out, the
second back's estimate rises by a share of the lead's points per game:

* `HANDCUFF_SHARE` (0.27) when the lead's absence is known (same-day news). Fitted on
  2021-2024 (0.26 PPR, 0.27 half, 0.28 standard); held on 2025 and 2026 (backups whose
  lead was out: under-estimated by 6.3 and 3.0 PPR points a game, 2.7 and -0.1 with it).
* `HANDCUFF_PREDICTED_SHARE` (0.09) per the lead's chance to miss, scaled so a lead who
  missed his team's last game gives 0.09, when it is only predicted (`results` news, and
  later weeks in either mode). Fitted the same way on games after a lead missed his last
  game (0.084 / 0.088 / 0.101): many leads come back.

Tune part: helper 122.13 -> 122.46 (`inactives`, playoffs +1.9 pp), 108.89 -> 108.84
(`results`). Too small on 14 leagues to switch on; the full crawl's tune part decides,
and it goes if it doesn't help. Scripts: `handcuff_fit.py`, `news_bt.py`,
`news_bt-1215.txt` in `/mnt/project-files/waivers/backtest-1215/`.

**Fairness rules** (as the draft backtest): leagues split by a hash of the league into
tune and test parts, the sealed share never read; settings tried on tune, reported
once on test. Two seasons at least (2025, 2026) before any claim of a gain.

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
  and the share of team games played. The first estimate was far off both ways: a
  player who played last week plays the next 82-88% of the time (not 92%), one who
  missed one game plays 66% (not 25%), and four or more in a row 19-31%.
* *Points per game*: each game counts as a mix of his real points and his
  opportunity points (targets, air yards, carries, red-zone looks and passes, priced by
  a least-squares fit on 2021-2024: standard points plus expected catches times the
  league's reception points; leagues with their own table are scaled per position by
  what their table pays on the preseason projections). Recent games count more, and the
  preseason projection per game is scaled up (projections spread a season over more
  games than are played). Weights per position (`FORM_WEIGHTS`): QB 2 games for the
  projection / 0.8 per week of age / 25% real points / x1.1; RB 1.5 / 0.8 / 25% / x1.2;
  WR 4 / 0.9 / 50% / x1.05; TE 6 / 1.0 / 25% / x1.1. K and DEF keep the old estimate.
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
outputs and commands: `/mnt/project-files/waivers/projections-344/`. The helper's claim floor (10 points)
was tuned on the old estimate and is worth re-tuning on the tune part. Trade replay (76
test trades): analyzer correlation with real +0.23 -> +0.27, winner right 55.2% ->
58.2%; too few trades to call.

### The form estimate on a live league (issue #353, not switched on yet)

The live page still reads Sleeper's weekly projections (`LiveKnowledge`). The form
estimate above can now be built live, in `waivers/live_form.py`, so the live numbers
can be made the way they were tested:

- **Weeks played**: `SleeperClient.get_week_stats` reads
  `api.sleeper.com/stats/nfl/<season>/<week>?season_type=regular` (the rows the weekly
  stats files hold). `WeeklyStatsStore` keeps each week: weeks before the latest are
  final and read once (about 17 reads a season); the latest is read again every 6
  hours, past Sleeper's edge cache, for stat corrections. One season is kept.
- **Prior**: the season projection Sleeper gives now, standing in for a preseason copy,
  which the server doesn't have for 2026 (captures began 12-14). It already knows part
  of the season; the measurement must judge it.
- **`LiveForm`** is an `Outlook` (the same three calls as `LiveKnowledge`, so trades and
  the waiver helper can swap it in). This week: Sleeper's injury tag is a hard override
  (Out, IR, PUP, suspended, not active: 0; doubtful 0.25, questionable 0.75); without a
  tag the fitted chance from the player's run of games decides; a team with no player
  projected to score this week is on a bye. `sleeper_weight` blends Sleeper's weekly
  projection in (0 = form only, 1 = `LiveKnowledge`'s number). Later weeks: the fitted
  chance, with an out tag counted as a missed game.
- **Backtests**: `live_form(week=..., weekly=..., season=..., players=..., this_week=...)`
  is pure and reads only weeks before `week`, so it rebuilds the same outlook for a past
  week from crawl stats plus the captured weekly projections.

With no tags and weight 0 it gives exactly the backtest's form numbers (checked on
2026 weeks 5-13: same per-game error, 5.485 PPR points, top 200 scorers a week). Build
cost: under 0.3 s for 12 weeks of stats. Before any feature switches over, issue #353
piece 4 scores `LiveKnowledge`, `LiveForm` and blends on the late 2026 weeks the server
captured (weeks 15+, results after 12-22).

## The waiver page

`/app/league/` on the dashboard (works on a phone): paste a Sleeper league link or ID
and your Sleeper username; the page remembers both in this browser and uses the
dashboard's access key. It shows this week's best moves from the helper above (add,
drop, FAAB bid in FAAB leagues, points gained over the next four weeks), the roster
with this week's projected points and expected lineup, players' injury status, and
how old the projections are (with a Refresh button). It is read-only: it never makes
a claim. The moves are not yet shown to beat real managers; the page says so until
the backtest does.

**News freshness.** Acting on news a week late cost the helper about 1.3 points a
week in the backtest, so the server reads this week's projections (which carry Sleeper's
injury status) more often when news moves fast (`waivers/news.py`, US Eastern time):

* the day before the league's waiver run (Sleeper runs claims at about 3 AM on the
  league's `waiver_day_of_week`, Monday = 0; on 40 crawled 2025 leagues 80% of claims ran
  Wednesday 3 AM, and day-1 leagues ran Tuesday 3 AM), plus the six hours before each
  3 AM run in leagues with daily waivers;
* game days: Thursday and Monday 5-9 PM, Sunday 8 AM-9 PM.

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
Expected points: projection x chance of playing from the injury status (Out, IR, PUP, NA,
Suspended 0; Doubtful 0.25; Questionable 0.75).

## ESPN leagues

ESPN needs the person's own login for a private league, so the server never reads ESPN
here; the extension does, in the person's browser, and the League page's ESPN tab shows
what the server made of it.

* **Reading** (`clients/src/extension/espn-league.ts`, shapes in
  `clients/src/core/espn-waivers.ts`): on any `fantasy.espn.com/football/` page with a
  `leagueId` that is not a draft room, the extension reads the league
  (`mSettings`, `mRoster`, `mTeam`, `mStatus`) and this scoring period's 100 most-owned
  free agents and players on waivers (`kona_player_info`, with ESPN's season and
  period projections in the league's scoring), then again every 30 minutes while the
  page stays open, and soon after the page moves to another league. The person's own
  team is the one whose owners include the account id in the page's `SWID` cookie,
  compared in the page; it never leaves it.
* **Snapshot** (`POST /api/v1/espn/leagues/{league_id}/waivers`, at most 1 MB): season,
  period, the person's team number, lineup slot counts, FAAB budget and spend, every
  team's player ids (IR slots marked), and per player: ESPN id, name, position, NFL
  team, injury status, this period's and the season's projection. No account ids, no
  team or manager names, no league name.
* **Advice**: the same engine as for Sleeper, from ESPN's projections (per game = the
  season projection / 17); injury statuses OUT, DOUBTFUL, QUESTIONABLE, INJURY_RESERVE
  and SUSPENSION count as for Sleeper; IR players stay on the team but are never in the
  lineup or offered as a drop (Sleeper's IR and taxi players the same). The answer's
  data age is when the extension read ESPN.
* **Kept**: the latest advice per account and league, in memory only (at most 10
  leagues an account, dropped after 7 days, forgotten on a restart until the extension
  sends again): `GET /api/v1/espn/leagues` and `GET /api/v1/espn/leagues/{id}/waivers`.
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

## Sell high / buy low (issue #315)

League page tab "Sell high / buy low" (`GET /api/v1/sleeper/leagues/{id}/regression?user=`,
Sleeper only for now). Code: `waivers/regression.py` (the flag rule),
`waivers/regression_check.py` (the measurement), `waivers/regression_service.py` and
`api/regression.py` (the live card), `clients/src/league/SellHigh.tsx`.

**Rule.** A QB/RB/WR/TE with at least 4 games whose form estimate (PR 344) differs from his
points per game so far by 2 or more: **sell high** on your roster (form below points so
far), **buy low** on rivals' (form above). The market is assumed to price on points so far.

**Measured** (`ontheclock backtest regression --season Y --weekly-stats DIR --projections
FILE --last-week N --cuts 6,8,10`; weekly stats 2025 weeks 1-17, 2026 weeks 1-13; each
season scored with form weights fitted on the other season only). Edge = rest-of-season
points per game gained against a same-position player priced the same on points so far
(within 1.5), bootstrap over players:

| | 2025 | 2026 |
|---|---|---|
| Rest-of-season RMSE, points so far / form | 3.67 / 3.20 | 3.59 / 3.26 |
| Sell high edge | +2.56 [+1.55, +3.61], 62 players | +2.64 [+1.15, +4.08], 50 players |
| Buy low edge | +3.28 [+1.79, +4.83], 39 players | +0.77 [-0.83, +2.28], 33 players |

The page cites exactly these (`regression.MEASURED`: edges per season, hit rates sell 88% / 80%, buy 65% / 69%).
Raw output: project files `waivers/regression-389/`. Sell-high holds in both seasons; buy-low is
weaker (2026 interval includes zero).

**Prior.** The live card uses the server's captured preseason season projection when there
is one, else Sleeper's current one, and the page says which. The 2026 season has no
preseason capture (captures began in week 15), so 2026 leagues show the stand-in notice.
**Caveat.** Against a reputation-aware price (preseason projection plus games) there are
few flags and the result is noisy; real trades are not priced on form (PR 329 check).
