# The 2027 projection test

This plan (issue #426) is written before any 2027 news, projection or result exists. It asks
whether Sleeper's player numbers get better when two free things are added: **expert ranks**
and **news** read and priced by our own agents (the news layer, [PROJECTIONS.md](PROJECTIONS.md)).

|                                    | Weekly test: **the main test of 2027**                                                   | Preseason test: **first of two seasons**                                         |
| ---------------------------------- | ---------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| Question                           | Is this week's number closer to the real points when Friday's expert ranks are mixed in? | Are the season's points closer when priced news and expert ranks are both added? |
| Compared                           | Sleeper's weekly number with the 75/25 mix                                               | `sleeper` with `sleeper-news-ranks`                                              |
| Chance that 2027 finds a real gain | 74 to 89% if it is as big as on Sleeper's saved numbers of 2020 to 2024                  | 11 to 76%, depending on two things we don't know yet                             |
| Decides                            | The number behind lineups and waivers in 2028                                            | The number behind draft advice in 2028                                           |

The draft is what matters most, so the preseason test is run in full. But one season holds too
few injuries and too few players to settle it, and #426 says that in that case the weekly test
is the main one. The preseason files still can't be made later, so every step below matters.

Nothing here changes live advice before the results are in. A change with its own evidence
(the ranks mix of #670, for example) doesn't have to wait for this test.

## Still open

Filled in by a dated amendment. **From 30 June 2027 nothing changes any more**, except to
correct a date the NFL moves.

| What                                                                         | From                     | Until then                      |
| ---------------------------------------------------------------------------- | ------------------------ | ------------------------------- |
| Size of the news effect on 2026                                              | #429, January 2027       | not known                       |
| Prompt version that passed the audit                                         | #425                     | `extract_v1`                    |
| Are Sleeper's saved weekly numbers free of later news?                       | the leak check, #337     | the weekly odds are provisional |
| First kickoff of 2027                                                        | the NFL schedule, in May | assumed 8 September or later    |
| Script and SHA-256 for the combined number (amendment 5)                     | #871                     | no verdict on it                |
| Code commit and SHA-256 of `effects.json`, the prompt and the scoring script | the freeze               |                                 |

**What an answer may change, fixed now:**

- #634 finds that ranks don't help (it didn't, see amendment 1): `sleeper-news` becomes the preseason main version.
- #429 finds that the news points the wrong way: `sleeper-ranks` becomes the main version.
- Both: there is no preseason main test. All four versions are still sealed and reported.
- #634 finds a better weight: it replaces 75/25 in both tests, and the power table is redone.
- #429 or #642 drops a kind of news: it is no longer priced. No kind is added.

## The four versions

All four start from the newest saved copy of Sleeper's season projections at the cutoff.

| Version              | What it is                                                                    | Written by          |
| -------------------- | ----------------------------------------------------------------------------- | ------------------- |
| `sleeper`            | that copy, unchanged                                                          | `news arms` (#637)  |
| `sleeper-news`       | the same, cut for priced news                                                 | `news arms` (#637)  |
| `sleeper-ranks`      | 75% `sleeper`, 25% rank number                                                | `news arms --ranks` |
| `sleeper-news-ranks` | 75% `sleeper-news`, 25% rank number; a player the news leaves at 0 stays at 0 | `news arms --ranks` |

**Rank number.** At each position, take the players who have both an expert rank and Sleeper
points. The player ranked k-th gets the k-th highest of these players' Sleeper points. So the
ranks only change who gets which number. Nothing is fitted. Players without a rank, kickers
and defenses keep their line.

**Expert ranks:** the FantasyPros consensus (`ecr_type` `ro`, page `ppr-cheatsheets`) in
DynastyProcess's dated file, newest complete scrape dated on or before the cutoff's day, at
most 14 days old. Personal, non-commercial use only.

**News:**

- Items: GDELT headlines and summaries (`gdelt.gal`) and the nflverse tables in the evidence
  log, fetched by the cutoff.
- Reader: `claude-sonnet-5-5`, prompt `extract_v1`, on the plan's allowance.
- Prices: the packaged `backend/src/ontheclock/news/effects.json`. Priced are a season-ending
  injury, a retirement, a suspension, `injury:out_short` and `injury:out_long`. Everything else
  is reported and moves nothing.
- Minimum confidence: medium.
- The price is measured against what Sleeper said before the news, so news that Sleeper has
  already taken off isn't taken off again.

If the model is withdrawn before 30 June 2027, an amendment names its successor, and that
one passes the audit (#425) first.

**Players scored:** QB, RB, WR and TE with `adp_ppr` up to 200 in the sealed `sleeper` file.
In 2026 that rule gave 170 players.

## Dates

Times are UTC. In Chicago the cutoff is 6:59 PM on the Friday, the deadline 7 PM the evening
before the day shown.

|                 | Cutoff (last information) | Deadline (sealed and block committed) | Used for               |
| --------------- | ------------------------- | ------------------------------------- | ---------------------- |
| July            | Fri 2027-07-16 23:59      | Fri 2027-07-23 00:00                  | side result            |
| Mid-August      | Fri 2027-08-13 23:59      | Fri 2027-08-20 00:00                  | side result            |
| **Late August** | **Fri 2027-08-27 23:59**  | **Tue 2027-09-07 00:00**              | **the preseason test** |

27 August is the last Friday before ISO week 35, the same rule as in our other tests. The
last deadline is before any kickoff, even with a Wednesday opener on 8 September. If the
schedule has an earlier game, the deadline moves to a day before it.

News from a UTC day can be fetched once that day has been over for 6 hours, and only news
fetched by the cutoff counts. So the last usable news is Thursday's, read by the daily task on
Friday morning. **The PC has to be on by Friday 10:30 AM on each cutoff day.**

## Power

Worked out on 2019 to 2024 only. 2025 and 2026 results were not opened; numbers quoted from
those seasons were published in earlier write-ups. No dated Sleeper season projection exists from
before 2025, so ESPN's dated ones stand in for it in the preseason table.
The expert ranks are the dated ones of late August (early September in 2020); for 2019 there are
none, so average draft position stands in.

**How it was simulated.** Each made-up season takes one real season with its real results
(about 157 players). Thirteen players on average get news: 9 are out for a short time, 2 for a
long time, 2 are suspended. They keep the share of their points found when the prices were
checked against mid-July expectations (0.63 and 0.35), a suspended player 13 of 17 games. The
full pass rule below runs on 800 such seasons for each case, so a chance is good to about 3
points.

Two things decide the result, and neither is known for Sleeper:

- **How much ranks help.** On ESPN's projections the mix lowered the error by 63 of 6,219. For
  Sleeper the earlier test found 12 in 2025 and 32 in 2026, with ranges across 0. That is
  closer to the "half" rows.
- **How much news Sleeper hasn't priced yet.** 18 players who were out in week 1 of 2025 and
  2026 scored 28% less than Sleeper projected. That group was picked afterwards, so it is a
  hint.

| Ranks help Sleeper   | Share of the news not yet in Sleeper | Ranks only | News only | **Both** | **Both, 2027 and 2028 pooled** |
| -------------------- | ------------------------------------ | ---------- | --------- | -------- | ------------------------------ |
| half as much as ESPN | 1 in 10                              | 6%         | 2%        | **11%**  | 21%                            |
| half as much         | 1 in 4                               | 6%         | 14%       | **24%**  | 58%                            |
| half as much         | 1 in 2                               | 6%         | 48%       | **58%**  | 92%                            |
| as much as ESPN      | 1 in 10                              | 19%        | 2%        | **34%**  | 72%                            |
| as much              | 1 in 4                               | 19%        | 14%       | **54%**  | 91%                            |
| as much              | 1 in 2                               | 19%        | 48%       | **76%**  | 98%                            |

- **Why both together is the preseason question:** it has the best chance in every row.
- **Why it isn't the main test of 2027:** no row reaches the usual 80%. With two seasons, three
  of six do.
- **Smallest effect one season finds four times in five:** a drop of about 400 in squared error,
  6% of the total.
- **False alarms:** when the additions are worth nothing on average, the rule says "shown" 1 to
  2% of the time after one season, and 1 to 4% over both looks.

**Weekly.** Measured on Sleeper's own weekly numbers of 2020 to 2024, read on 22 December 2026.
The change is in squared error, for about 3,170 player-weeks a season:

| Season       | Sleeper alone | Change with 25% ranks | Passes the rule below |
| ------------ | ------------- | --------------------- | --------------------- |
| 2020         | 46.5          | -0.16 [-0.44, +0.10]  | no                    |
| 2021         | 48.4          | -0.71 [-1.01, -0.43]  | yes                   |
| 2022         | 44.3          | -0.30 [-0.48, -0.11]  | yes                   |
| 2023         | 40.5          | -0.42 [-0.57, -0.26]  | yes                   |
| 2024         | 41.7          | -0.16 [-0.33, +0.01]  | no                    |
| All five     |               | -0.36 [-0.47, -0.26]  |                       |
| Without 2021 |               | -0.27 [-0.37, -0.18]  |                       |

- **Chance to find a gain of that size in 2027:** 89%, or 74% without 2021, a season in which
  Sleeper's numbers were unusually weak. If the gain is half as big, 27 to 38%. The smallest gain
  found four times in five is about 0.3. These chances cover the range, part 1 of the rule, for the
  average season. Taken one by one, 3 of the 5 seasons passed all three parts.
- **Provisional until the leak check (#337).** The files were read years later. An indirect check found
  no sign of results in them, and 2026 copies saved before kickoff match today's files closely.
- **They are kickoff numbers.** They already know Sunday's inactive players, while the 2027 test uses
  Sleeper's number from around Friday. That should make the ranks look less useful here than
  they will be in 2027.
- **Already known before this was computed:** Sleeper's error minus the ranks' error in each season
  (-1.60, +4.48, +0.71, +0.07 and -0.72 from 2020 to 2024). The 75/25 mix wasn't. It was fixed
  first, and nothing was fitted. The first run counted interceptions wrongly and was repeated; the
  result is the same to 0.01.
- An earlier version of this plan used our own forecast in Sleeper's place and gave 86 to 95%.

**What changed on the way.** The first rule for the preseason was the range alone plus the
dealt check. Known-useless versions were then put through it, and Sleeper x 0.9 passed 32% of
the time, because Sleeper projects season totals too high. Two other measures (a straight line
per position, and scoring the order only) either let another useless version through or cost
much of the power. The rule below stops every version that keeps Sleeper's order. Four rules
were tried, all on 2019 to 2024. The scripts are in the shared project folder,
`swarm-1222/test-plan-2027/`.

## The weekly test

- **Weeks:** 2 to 17. A week counts if a rank scrape and a Sleeper copy were saved in time. Fewer
  than 12 such weeks: no verdict.
- **Ranks:** the week's FantasyPros consensus (`ecr_type` `wp`) from DynastyProcess's scrape of
  that week, normally Friday.
- **Sleeper:** the newest server capture ([CAPTURES.md](CAPTURES.md)) taken before 00:00 UTC of
  the day after the scrape. So Sleeper's number is never the older one. Teams that have kicked
  off by then are left out.
- **Players:** the top 36 QB, 90 RB, 110 WR and 40 TE by that scrape who also have Sleeper
  points and played that week.
- **Mix:** 75% Sleeper, 25% rank number, made as above within each week and position.
- **Measure:** squared error of PPR points that week.

**Shown** if all three hold:

1. The 95% range of mix minus Sleeper is below 0, both when players and when weeks are
   resampled.
2. The mix is also better than **the reshaped control**: the mix's own numbers, handed out at each
   position in Sleeper's order. Any change that only stretches or squeezes Sleeper scores
   exactly 0 here.
3. It is better than 97.5% of **dealt versions**, where the mix's changes are dealt at random
   among six neighbours by Sleeper's number.

10,000 draws each, seeds 4261 (ranges) and 4262 (dealt). Side results without a verdict: each
position; players with and without an injury report; the frozen own forecast and its mix (#620);
rest-of-season values (#472); news in season (#428). For in-season news nobody has an estimate
to compute power from. It gets a pass rule by amendment before 30 June 2027, or it stays a side
result.

## The preseason test

- **Main comparison:** `sleeper-news-ranks` minus `sleeper`, late-August cutoff.
- **Measure:** squared error of season PPR points, weeks 1 to 18. A player who never plays
  scores 0.
- **Shown** if the same three conditions hold, at the 2.0% level of amendment 5: the range
  resamples whole NFL teams; the control is made at each position; changes are dealt among players of the same position and draft
  position band (1 to 60, 61 to 120, 121 to 200). 10,000 draws, seeds 4263 and 4264.

**Why season points and not points per game x 17 (a change from #426).** The news prices are
games missed. Points per game leave out missed games, so a correct cut would count as a
mistake there. Points per game are still what draft value follows most, so they are the first
side result, for players with 4 or more games, weighted by games.

**Side results, never a win** (amendments 3 and 4 add two):

- `sleeper-ranks` and `sleeper-news` against `sleeper`, on both measures. This shows which half
  did the work.
- The news alone, by kind. `injury:out_long` comes first, because it is probably priced too
  mildly.
- The mid-July and mid-August versions, and how much of each event Sleeper had taken in by the
  next cutoff.
- Unpriced news (roles, camp reports, quarterback changes): actual minus projected points.
- Each position; and what happened to each event (applied, already in Sleeper, no earlier
  copy).

**Draft replay.** The advice is replayed on real 2027 drafts from after the cutoff with
`sleeper` and with `sleeper-news-ranks`, the same seats, without odds, with `--season-worlds`
([BACKTEST.md](BACKTEST.md)). It can't confirm a gain: the same kind of mix gave +34 points a
team in 2025 and -13 in 2026. It is a check for harm only.

## Decisions for 2028

| Result                                                         | What happens                                                                                                                                                                 |
| -------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Weekly: shown**                                              | The mix becomes the weekly number for lineups and waivers, in a personal setup only (the ranks' terms).                                                                      |
| Weekly: not shown                                              | Sleeper's number stays. If the range still allows a gain of 0.3, it is tested once more in 2028, with both seasons pooled. Otherwise it is closed.                           |
| Weekly: range all above 0                                      | Closed for good.                                                                                                                                                             |
| **Preseason: shown**, and the replay's range isn't all below 0 | `sleeper-news-ranks` feeds the 2028 draft advice. A half that made the error bigger by itself is left out.                                                                   |
| Preseason: shown, but the replay's range is all below 0        | Stays off. The replay is explained first.                                                                                                                                    |
| Preseason: not shown, error lower than Sleeper's               | Stays off. The same four versions are sealed again in August 2028 and both seasons are pooled for the second and last look.                                                  |
| Preseason: not shown, error higher than Sleeper's              | Stays off. Only a half that lowered the error by itself is sealed again in 2028, and judged on 2028 alone. If neither did, the news agents stop and the ranks mix is closed. |
| No valid late-August seal                                      | No preseason verdict. The other cutoffs are reported as side results.                                                                                                        |

**What the 2028 look is made of:** both seasons are pooled only if the same version was the main one
in both years. If the version was picked after seeing 2027, or a fallback changed it in either year,
2028 counts alone.

There is no third season. If the pooled look doesn't show a gain, the news layer is kept only
as text a manager can read, and the ranks mix is dropped from the draft.

Each test has its own decision, so each has its own error rate. Neither can rescue the other.

## Calendar

This is the one list for the summer. It replaces the lists in #427, #441, #238 and #408.
"By itself" needs nothing from you if the tasks are registered and the PC is on.

| When (2027)                          | What                                                                                                             | Who                             | If missed                                                                                                                                                         |
| ------------------------------------ | ---------------------------------------------------------------------------------------------------------------- | ------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| By 30 April                          | Server saves Sleeper's season projections weekly from 1 April                                                    | by itself                       | The captures check fails on GitHub and emails you                                                                                                                 |
| By 15 June                           | Turn on both PC tasks (step A)                                                                                   | **you, once**                   | Do it at once. News more than 30 days old needs `--day`                                                                                                           |
| By 30 June                           | Freeze: amendments merged, hashes filled in                                                                      | a thread                        | Nothing may change later. What isn't ready stays out                                                                                                              |
| 1 July to 6 September                | News and Sleeper copies come in daily on the PC. The server saves its own weekly in July and daily from 1 August | by itself, PC on                | A gap of a few days of news fills itself, but news fetched after a cutoff doesn't count for it. Without the PC's copies, July starts from a copy up to a week old |
| Fri 16 July, by 10:30 AM             | PC on                                                                                                            | **you**                         | News since the last run is left out                                                                                                                               |
| Sat 17 to Thu 22 July                | Seal July (step B)                                                                                               | **you**, or a thread on your PC | Skip it. Never seal late                                                                                                                                          |
| Fri 13 August, by 10:30 AM           | PC on                                                                                                            | **you**                         | As above                                                                                                                                                          |
| By 15 August                         | Scoring commands merged, hash in #428 (#653)                                                                     | a thread                        | Must be done before 7 September, or 2027 is scored with a warning                                                                                                 |
| Sat 14 to Thu 19 August              | Seal mid-August (step B)                                                                                         | **you**, or a thread on your PC | Skip it                                                                                                                                                           |
| Fri 27 August, by 10:30 AM           | PC on                                                                                                            | **you**                         | As above. This one costs the most                                                                                                                                 |
| **Sat 28 August to Mon 6 September** | **Seal late August (step B)**                                                                                    | **you**, or a thread on your PC | See "If the last seal is in danger"                                                                                                                               |
| 7 September                          | `seal --verify` over all cutoffs; result in #427                                                                 | a thread, or you                |                                                                                                                                                                   |
| August to January                    | Season projections daily (August), then weekly numbers and player status                                         | by itself (server)              | The captures check emails you (April to January)                                                                                                                  |
| By 13 September                      | Crawl 2027 drafts for the replay                                                                                 | a PC job                        | Can be done later                                                                                                                                                 |
| From 13 January 2028                 | Score both tests once (`news score-2027 weekly` and `preseason`); results in #428                                | a thread, PC job                | Waiting costs nothing                                                                                                                                             |

**Optional, not part of the test:**

- Dated FantasyPros projections (#441), only with an API key: `ontheclock fantasypros capture --out data/fantasypros --season 2027`,
  by hand on the three cutoff Fridays. They can't be fetched later. They are reported beside the
  four versions and have no verdict.
- The paid player research (#238): a ten-player check of about $3, then a full pass of about $34
  to $40. Your decision, and only for your own draft. It isn't a version in this test.
- Injury status at the draft (#408): nothing to run. Both daily copies hold every player's
  status, so it can be scored in January 2028.

### Step A: once, by 15 June

In PowerShell, in the repository folder on an up-to-date main. (Once the job runner is set
up, the news and snapshot tasks register and update themselves; this step only starts them
the first time and checks the news copy. The plan's dates and the test don't change.)

```
.\deploy\setup-pc.ps1 -Action Register
.\deploy\news-task.ps1 -Action Register
.\deploy\news-task.ps1 -Action RunNow
```

The last one should print `signature checked` for at least one time stamp.

### Step B: at each cutoff

First **turn extra usage off** in the Claude account, so the news reading can't cost anything.
CUTOFF and DEADLINE are the times of the table under "Dates", written like
`2027-08-27T23:59:00+00:00`.

1. `ontheclock news collect --out data/news`
2. `ontheclock news extract --out data/news --cutoff CUTOFF`. If it stops at the usage limit, run
   it again later. It goes on where it was.
3. `ontheclock admin captures pull --out data/server-captures`, with `--server` and the server's
   address. The daily task does this too.
4. `ontheclock news ranks --cutoff CUTOFF --out data/arms/ranks.json`
5. `ontheclock news arms --season 2027`, with `--cutoff`, `--deadline`, `--events` (every
   `events.json` of the season), `--captures` and `--snapshots` (both folders of Sleeper copies),
   `--ranks` and `--out`. It prints the next command.
6. The printed `ontheclock news seal` command, before the deadline.
7. Commit the block it prints to this repository in a small pull request, before the deadline. It
   holds hashes and no projections. Pushing the branch in time is enough.
8. `ontheclock news seal --verify --out data/news --protocol CUTOFF=DEADLINE`, with one
   `--protocol` for each cutoff sealed so far. It must print `ok`. If it says `NOT PROVEN`, run step 1
   again before the deadline and check once more.

### If the last seal is in danger

Decided now, so nobody has to choose under pressure:

- **The news can't be read in time** (usage limit, model gone): seal `sleeper` and `sleeper-ranks`
  only. `sleeper-ranks` is then the main version.
- **No complete ranks:** seal `sleeper` and `sleeper-news`. `sleeper-news` is then the main version.
- **The PC is broken:** pull the server's captures on any computer, make `sleeper` and
  `sleeper-ranks` there, and seal them in a new folder. Commit the block and say why there is a second
  folder.
- **The server has no copy:** the PC's daily one is used, and the other way round. With neither, there
  is no preseason test in 2027.

## What is lost for good

| Source                                            | Can it be fetched later?                                   | Without it                                            |
| ------------------------------------------------- | ---------------------------------------------------------- | ----------------------------------------------------- |
| Sleeper's season projections before kickoff       | **No.** Sleeper rewrites them during the season            | No preseason test. Two copies are kept: server and PC |
| Sleeper's weekly numbers before kickoff           | Not known to be safe (#337)                                | Those weeks drop out of the weekly test               |
| Players' injury status on a date                  | **No**                                                     | #408 can't be tested on 2027                          |
| Proof that our forecast existed before the season | **No**                                                     | A result nobody has to believe, us included           |
| FantasyPros projections                           | **No**                                                     | One side result                                       |
| News                                              | Yes. GDELT's files stay up, with the time they were stored | Can be read again, but not as sealed evidence         |
| Expert ranks, season and weekly                   | Yes. DynastyProcess keeps every dated scrape               | Nothing, if the source stays up                       |
| Results, rosters, schedule                        | Yes (nflverse, Sleeper)                                    | Nothing                                               |

## Known limits

- **ESPN isn't Sleeper.** The preseason power table rests on a stand-in.
- **The number of players with news, and what they keep, comes from who was out in week 1.** The
  agents read the news before that is known and will miss some.
- **The same expert opinion may sit in both.** Sleeper's projections may already follow the ranks
  more closely than ESPN's did, which would make the mix worth less.
- **The weekly test says nothing about drafts.** It shows whether the same mix works where there is
  enough data to see it.
- The plan was written by Claude Opus 5.6. The reader of the news has a listed knowledge
  cutoff of June 2026, so it can't know the 2027 season.

News data: [GDELT Project](https://www.gdeltproject.org/).

## Amendments

**1. 22 December 2026: the results of #634 and #642.** No 2027 data existed. Nothing in the four
versions, the measures or the pass rules changes.

- **Weight of the ranks (#634): stays 75/25.** In a draft replay on August projections of 2019, 2020,
  2021 and 2024, the mix gained 25 points a season on NFL.com's numbers [+6, +43], 20 on CBS's
  [-1, +41] and 2 on ESPN's [-19, +22]. It passed narrowly, and Sleeper's own numbers of those years
  don't exist. So the preseason main version stays `sleeper-news-ranks`.
- **Kinds of news (#642, 2021 to 2024): none is dropped and none is added.**
  - Players reported out for games scored 43 points less than their expert rank is worth [22, 63].
    They kept about 68% of the points expected before the news. Our price for a short absence is 66%.
  - Suspensions: 6 players, too few to judge. They stay priced.
  - Lost roles: -29 [-72, +8]. They stay unpriced and are reported as a side result.
- **Whether news adds to a projection is still open.** Against ESPN's dated projections the same
  injuries gave -19 [-59, +22], with 18 players. So the power table keeps all its rows. #642's own
  chances (51% in one season, 80% in two) are for news against the ranks, not against Sleeper.
- **Considered and not done: a cap.** #642 shows that ranks react slowly to injuries, so the mix gives
  an injured player some points back. A version in which ranks can't raise a player the news has cut
  was simulated on 800 made-up seasons for each case. Its error is lower, but it finds the gain no
  more often (for example 47% against 52% where ranks help fully and 1 in 4 news items is unpriced).
  The plain mix stays.
- **If the ranks mix is on in live advice by then (#670):**
  - The test still starts from Sleeper's raw copies, and the draft replay runs with the switch off.
  - The live mix never raises a player Sleeper lists as unavailable. `sleeper-ranks` has no such cap, so
    the test judges a slightly different mix, on the injured players above all. The capped one can be
    worked out later from the sealed files, as a side result.
  - "Stays off" under "Decisions for 2028" is about the whole version. The switch of #670 is turned
    off in two cases. First, if `sleeper-ranks` alone makes the error bigger than Sleeper's in 2027.
    Second, if a version with ranks is sealed again in 2028 and that look, pooled or 2028 alone as
    laid down there, doesn't show a gain. Without such a look only the first case counts.
  - One season judges the ranks alone poorly. In 4,000 made-up seasons a case, the first rule turns
    them off 34% of the time if they help half as much as on ESPN, 4% if as much, and 69% if they
    are worth nothing. A wrong "off" costs little, so the rule stays.

**2. 22 December 2026: what the scoring command had to settle (#653).** No 2027 data existed and no
result was opened. `news score-2027` ([PROJECTIONS.md](PROJECTIONS.md)) fixes these points:

- **A week's scrape** is the newest one that ranks all four positions, is dated after the last
  game day of the week before, and is no later than the week's main game day (the Sunday).
- **The top 36, 90, 110 and 40** are counted by the scrape first. A ranked player without Sleeper
  points, or whose team has kicked off, isn't replaced by the next one. A game with no listed time
  counts from the start of its day.
- **The weekly rank numbers** are made among the players who played, after the others are dropped.
- **"The range still allows a gain of 0.3"** means both ranges, by players and by weeks, reach
  -0.3 or lower.
- **A fallback main version** (`sleeper-ranks` or `sleeper-news` alone) reads the same table. If it
  isn't shown and its error is higher than Sleeper's, it is not sealed again, and the half that
  wasn't in it is not judged.
- **Players of the preseason test** are grouped into teams by the team in the sealed `sleeper`
  file. A player with no team there is a group of his own.
- **A player in a sealed file without PPR points** counts as projected for 0. `news arms` leaves
  such players out of its files, so this is a guard only.
- **A failed earlier seal** (July or mid-August) is left out and named in the report. A broken log,
  or anything wrong with the late-August seal, stops the run.
- **The 2028 look**, pooled or 2028 alone, is the last one. A result that isn't shown is closed:
  weekly, Sleeper's number stays; preseason, the paragraph under "Decisions for 2028" applies.
- **Weekly side results** are each position, and players with and without an injury status in the
  Sleeper copy used. The command doesn't compute the own forecast (#620), rest-of-season values
  (#472) or in-season news (#428).

**3. 23 December 2026: paid drafters' prices, as an optional side result (#695).** No 2027 data
existed. The four versions, the measures and the pass rules don't change.

- **What:** `sleeper-news-paid` is `sleeper-news-ranks` with the expert rank replaced by the order
  of paid drafters' average picks (Underdog) in the 7 days up to the late-August cutoff. It is
  sealed with the others, and only if those picks can be read legitimately and for free then.
- **Why:** in 2020 to 2024, players those drafters ranked above the experts scored 6 points per 17
  games more for each step of spread in the gap [2.7, 9.6]. Using their prices in draft replays
  gained 11 points a season [-10, +31], which is not proven.
- **Why no verdict:** against `sleeper-news-ranks` one season finds a difference of the size seen
  about 3 times in 100. A second main version with its own verdict would have to split the 2.5%
  error rate, which lowers the main version's chance by 4 to 11 points (worked out from the power
  table above, not simulated). It can't be the main version and it rescues nothing.

**4. 23 December 2026: a draft rule that trusts average draft position more, as a side result.** No
2027 data existed. The four versions, the measures and the pass rules don't change.

- **The rule (TOP5):** look at the advice's first five options. If one of them has an average draft
  position at least one full round (12 picks in a 12-team league) earlier than the first option, take
  the one of the five with the earliest. The average is `adp_ppr` in every league, scaled to the
  league first (times teams, divided by 12). A player with no average, or one that is then above
  300, counts as 300. Nothing is fitted.
- **How it is scored:** once, in January 2028, in the replay of 2027 drafts, on the same seats with and
  without the rule. Nothing extra has to be saved before the season.
  - **Inputs:** the averages of the sealed late-August `sleeper` file, and pick odds from a model that
    has seen no 2027 draft. It runs twice: on `sleeper`, and on `sleeper-ranks`, because it has never
    been tried on top of the ranks mix.
  - **Order:** the first five by the advice's own score. A planner that reorders them (PR 698) is off
    in both arms, because the past numbers have none.
  - **Seats:** competitive managers in one-QB snake redraft leagues of 8 to 14 teams: in weeks 1 to 11
    no dead starts and moves in 9 or more weeks, and no kicker or defense before the last 4 rounds.
  - **Measure:** points a week of the drafted roster over the regular season, 14 weeks at most, with
    free agents filling holes.
  - **Range:** 95%, resampling leagues and dealing whole player seasons among neighbours at a position,
    as in the past runs.
- **Why:** in replays of 2022 and 2024 drafts it gained 0.83 points a week [-0.92, +2.52], which is
  not proven. Those had no pick odds. With odds, on 2025, it gained 0.20 [-1.45, +2.03].
- **Why no verdict:** one season finds a gain of 0.83 about 10 times in 100, and one of 0.2 to 0.4
  about 4 to 5 times (worked out from the range above, not simulated).

**Ideas counted so far.** This plan has two tests with a verdict and two registered extras without
one: paid prices (amendment 3) and TOP5 (amendment 6 adds two more: advice against an ADP drafter, and half ADP). TOP5 was the best of 15 situations and 5 whole-draft rules
tried, so its past numbers flatter it. The extras don't change the main tests' error rates, because
nothing they show can switch anything on. Anyone who wants a verdict for one of them has to say so
by amendment before 30 June 2027, and the 2.5% error rate of the preseason test is then split among
all versions and rules that get a verdict.

**5. 23 December 2026: one combined draft number, with a verdict (#762).** No 2027 data existed. The
four versions and the weekly test don't change. The preseason test's level does (below).

- **The number:** the experts' value of a player, changed by what paid drafters think of him and by his
  injury status. Fitted on 2020 to 2024 and never refitted for this test:
  - `gap` = ln(expert position rank + 3) - ln(paid position rank + 3), divided by its spread over that
    season's players, less the part explained by expert rank and last season's catches a game, centred.
    Each step of spread is worth **+6.366 points** a season.
  - A **Questionable** player loses **17.72%** and a **reserve** player (PUP, NFI, IR) **52.05%** of his
    points above a free agent (QB 14, RB 8, WR 9, TE 7 points a game, over 17 games). These are the
    fitted 18% and 72% after shrinking for the few players behind them (146 and 13), as in the study.
  - All coefficients are in `backend/src/ontheclock/news/combined2027.json`, SHA-256
    `341cdd0beff9dd71255f89c167f580c91ffb953b77179277c77db520dd6c5473`.
- **Players:** the top 24 QB, 60 RB, 75 WR and 24 TE of either list.
- **Result:** PPR points of weeks 1 to 17 on 17 games, missed games filled at the free agent's level. The
  experts' value is the frozen curve, moved up or down to that season's average.
- **Inputs, all dated by the late-August cutoff:**
  - Ranks: the position pages of the redraft consensus (`ecr_type` `rp`) in DynastyProcess's file, newest
    scrape on or before 27 August.
  - Status: the last daily player status copy before the cutoff, at most 3 days older than it (an older copy stops the run).
  - Paid prices: Underdog's Best Ball Mania picks of 21 to 27 August, first round of the contest only.
    They are read from the file Underdog releases afterwards "for research and transparency
    purposes" (its page for 2025 is dated 12 September), with every result column dropped on reading.
    Fetch it in September, before the season says much, and put its hash in #762.
- **Measure: agreement,** the mean of (result - experts' value) x change. It is above 0 if the players the
  number raises beat the experts' value and the ones it cuts fall short.
- **Shown** if both hold, for 2027 and 2028 pooled:
  1. The range of the agreement is above 0, with whole NFL teams resampled inside each season.
  2. It is above the same share of dealt versions, the changes dealt among six neighbours by expert rank
     at the position. 10,000 draws each, seeds 4265 and 4266.
- **No verdict from 2027 alone.** It is reported. There is one look, in January 2029, and no third season.
- **If Underdog doesn't release the picks of both seasons:** no verdict. The status half is a side result.

**Why agreement and not the squared error, as #762 proposed.** If the true effect is half the fitted
size, the full change lowers the squared error by about nothing, so no number of seasons would show it.
Both measures were chosen between on 2020 to 2024 only, with a rule written before their power was read.
Each row is 2,000 made-up seasons, with results dealt among six players of similar rank:

| True size of the effect          | Error, 2027 | Error, both | Agreement, 2027 | **Agreement, both** |
| -------------------------------- | ----------- | ----------- | --------------- | ------------------- |
| as fitted                        | 17%         | 31%         | 32%             | **60%**             |
| gap at its six-season size (5.3) | 14%         | 21%         | 26%             | **49%**             |
| half as big                      | 4%          | 3%          | 9%              | **18%**             |
| none                             | 0.4%        | 0.1%        | 1.4%            | **1.5%**            |

- **These replace #762's 48% and 78%,** which added up two separate effects and weren't simulated.
- The row with the gap at 5.3 uses 2025's reading of the prices. It only shows the odds: the measure and the rule
  were chosen on the full and half sizes and on useless versions.
- They are at the 2.5% level. At 0.5% the last column is 34%, 24%, 6% and 0.2%.
- They leave out that teammates' seasons go together, so they may be slightly high.
- **Useless versions** (points x 0.9 and x 1.1, pulled together, pushed apart, all cut by 10%, random gaps,
  random tags, dealt changes) pass at most 1.6% of the time. On the real seasons the reshaped ones never pass.
- **The script behind this gives back the study:** error cut by 37.9 (38), prices alone 28.4 (28), status alone
  8.8 (9).

**Error rate.** The preseason test's 2.5% is split, as amendment 4 asks:

- The preseason test (its main version, both looks) is judged at **2.0%**: a 96% range, and better than 98%
  of the dealt versions. That costs it at most about 4 points of power (worked out, not simulated). An even
  split would cost up to 11.
- The combined number is judged at **0.5%**: a 99% range, and better than 99.5% of dealt versions.
- If the main version is shown in either of its looks, its share passes on and the number is judged at 2.5%.
- The weekly test keeps its own 2.5%.

**What the verdict does.** It never switches advice on by itself.

| Result                                   | What happens                                                                |
| ---------------------------------------- | --------------------------------------------------------------------------- |
| Shown, and the squared error fell too    | Part of the next frozen draft version, at this size                         |
| Shown, but the squared error didn't fall | Part of the next frozen version, with the sizes fitted again on all seasons |
| Not shown                                | Closed                                                                      |

**Side results, no verdict:** backs and receivers first, then the other positions; prices alone and status
alone; squared error; points per game x 17. Backs come first because better numbers are worth most there and
the past price signal was largest there. That was seen afterwards, so it decides nothing.

**Known when this was written:**

- In 2025 the prices alone had shown nothing (-0.3 points a step) and Questionable players had again fallen
  short.
- After the freeze the number was scored once on 2025, as background: agreement +26 [-30, +85], about a
  quarter of what 2020 to 2024 would suggest. Prices -1, status +27; backs -39, receivers +41. The squared
  error didn't move (-2). Nothing was changed because of it.
- 2025's average result was seen by mistake before the freeze (a script loaded the wrong seasons). No score
  was computed.
- 2026 was not opened.

**No live version for now.** Underdog's terms (version 8.1, in force since 23 November 2026) don't allow programs to
read its site, so its August prices can't feed the panel. Without them the number is the ranks mix, which has
its own switch (#670), plus the status cut, which didn't show a draft gain (#408). There is nothing new to build.

**Amendment 3, corrected.** `sleeper-news-paid` doesn't need prices in August. It is made and scored from the same
released file, whose picks carry their own times. So it isn't sealed with the others, and #695 needs no reader of
Underdog's site.

**Built (#871).** `ontheclock news score-2027 combined` scores this number and
`ontheclock news combined-prices` makes its price files ([PROJECTIONS.md](PROJECTIONS.md)). The preseason
test's level in `news score-2027` is now 2.0%; the weekly test keeps 2.5%. The script runs only
with the packaged coefficients file whose SHA-256 is named above. Run on the study's table rebuilt
from public files for 2020 to 2024 only, `combined-fit` gives the error cuts 28.4 (prices alone), 8.8
(status alone) and 37.9 (both), and its refit gives back +6.366, 17.72% and 52.05%.

**Fixed by review of the script (#871).** The verdict is made for exactly 2027 and 2028 pooled and for
no other pair of seasons; one season is reported without a verdict. A status copy more than 3 days
older than the cutoff stops the run. A name that fits several players in the status copy takes the one
on that position's expert list, else one with a team, else the first, and the report names such cases.
The script uses `load_week` of `news/score2027.py` and `parquet_rows` and `MAX_AGE` of `news/ranks.py` as
they are, so the hashes of all three files are named below and each report prints them.

**Script hashes (#871),** filled in after review, last. A test fails if any of these files changes
without a new amendment (the two others are used by other work too):

- `news/combined2027.py`: `827f053605cda8a2b2135f8bc648404ce4644afbccdfe6c0d04b2d4d66fca8ec`
- `news/score2027.py`: `9a8b7d1d54db5f2638878e49f5d562bcf8c979cbe199eda14a05afd58f82deb9`
- `news/ranks.py`: `ab0cd39e5568e2c3e70fbdb582d3c945c1c77983148110b83434504f84e9cc0e`

**6. 23 December 2026: our draft against an ADP drafter, and a half-ADP version, as side results
(#891).** No 2027 data existed. The four versions, the measures, the pass rules and amendment 5
don't change, and neither row below can switch anything on.

- **Why:** the owner's goal for the draft is to beat a drafter who follows average draft position
  (ADP) season after season, and the plan had no row for it. A replay of seven past seasons (2019 to
  2025, private research files) had the advice ahead of a careful ADP drafter in 5 of 7 seasons on
  expert ranks, by 20 points a season [-15, +56], and in 5 of 5 on one site's points mixed with 25%
  expert ranks (+56 [+21, +91]). Only one of those seasons used Sleeper's real preseason points, so
  2027 is the first clean new season. A version valuing players half by the experts and half by ADP
  was steadier: ahead in 6 of 7 seasons and +14 over the experts' version [0, +28]. That is a lead,
  not proof. On one site's points mixed with 25% expert ranks (2019, 2020, 2021, 2024, 2025) the gain
  did not repeat: both versions were ahead of ADP in 5 of 5 seasons, and half ADP scored 5 points a
  season less [-48, +39].
- **Scored once, in January 2028,** in the same draft replay as amendment 4: the same seats, the
  same inputs from the sealed late-August files, the same points measure (points a week of the
  drafted roster over the regular season, 14 weeks at most, free agents filling holes) and the same
  95% range (leagues resampled, whole player seasons dealt among neighbours at a position). Nothing
  extra has to be saved before the season. No verdict is given for either row.

**Row 1: advice minus the ADP drafter.** The existing strategies `advice` and `adp` of
`ontheclock backtest run` ([BACKTEST.md](BACKTEST.md)), each on the `sleeper` and the
`sleeper-ranks` numbers. The main row is on `sleeper-ranks`.

**Row 2: half ADP.** The same advice on a version of `sleeper-ranks` in which each quarterback, back,
receiver and tight end counts the mean of two numbers:

1. his own `sleeper-ranks` season points; and
2. the `sleeper-ranks` season points of the k-th player at his position, where k is his place at the
   position by `adp_ppr` in the same sealed file: k is 1 plus the number of players at his position
   with a smaller `adp_ppr` (equal averages: the lower player id first), and "the k-th player" is the
   one with the k-th highest `sleeper-ranks` points at the position (equal points: the lower player
   id first).

Kickers and defenses stay as they are. A player with no average, or one above 300, keeps his own
points and takes no place in k. Row 2 is compared with `advice` on `sleeper-ranks` (does the
half-ADP version beat the plain one?) and with `adp` (does it beat the ADP drafter?). The arm's code
is written with the January 2028 scoring, next to TOP5; this paragraph is the whole rule.

**Read these rows with care:**

- **ADP is a weaker opponent than competitive managers.** A good result here is not an edge over
  them, and the plan's tests against competitive managers are unchanged.
- **One season can't settle it.** Player luck alone moves the lead over ADP by about 58 points a
  season (one standard deviation), so a true lead of 20 wins about 63% of seasons and one of 60 about
  85%. "Ahead in 2027" and "behind in 2027" both say little.
- **Row 2 is the steadier version that was tried on expert ranks alone.** A 25% ADP version was also
  tried on one site's points mixed with 25% expert ranks (+3 points a season [-21, +27] over that
  mix alone), and neither clearly beat that mix there. A close relative (half ADP mixed in,
  other seasons and inputs) had failed its own rule before, at +1.07 points a week [-1.20, +3.34].
  Its past numbers flatter it.
- **The count of registered extras goes up by two,** from two (paid prices, TOP5) to four. They can't
  switch anything on, so the main tests' error rates stay as they are. Anyone who wants a verdict for
  either row has to say so by amendment before 30 June 2027, and the preseason test's error rate is
  then split among everything that gets one, as "Ideas counted so far" says.
