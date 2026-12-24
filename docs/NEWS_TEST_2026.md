# News layer: the early read on 2026 (#429)

This is the plan for one test, written and merged before any 2026 result is joined to a news
event. The question it answers: **when the news before the draft says a player is hurt,
suspended or losing his job, does he score less than Sleeper projected?** If yes, the news
layer has something to add to Sleeper. If not, we learn how big an effect we could have
missed.

It is an early read, not the proof. The proof is the frozen 2027 test (#426 to #428).
Nothing changes live advice on this result alone.

## What was known when this was written

- 2026 results for players who were out in week 1 had been looked at while the news layer was
  scoped. Pooled over 2025 and 2026, 18 of them scored 0.72 of their projection relative to
  active players (95% interval 0.51 to 0.94). Some of them will be in this test, so a similar
  number here is partly the same evidence, not a second confirmation.
- The plan's author (Claude Opus 5.6, knowledge to October 2026) may know parts of the season.
  The main question, the measure, the cutoff, the model and the player pool were fixed in #429
  first. What this document adds are the details marked "added here". They were chosen without
  opening any 2026 results file.
- The audit's note on the date of Sleeper's points was read while this was being written. It says
  how two players' expert ranks moved in late August and September, and which early weeks one of
  them (A.J. Brown) missed. No rule here was changed because of either.
- Headlines from September 2026 were read to write the leak check's questions. They named early
  injuries, signings and contracts, some of them of players in this test.

**What changed after the first version (e1b9471).** That version was committed before any September
headline was read. The first group below was written before them too, but committed together with
the questions, so the history can't prove it. The second group came from the review of this plan,
after they were read. No 2026 results file was opened at any point.

1. The three filters for old articles (they change which news counts, so they are a changed input);
   the paragraph on the date of Sleeper's points; four side results (undated evidence, the baseline
   from the cutoff date, weeks 9 to 17, and the number of items each filter drops).
2. The leak check stops on the letters alone; the wrong options were searched and five questions got
   new ones; a "shown" result needs the same sign against the cutoff-date baseline; players hurt in
   July are left out of the comparison; the order for joining cells and the placebo's details.

## Order of work

Each step waits for the one before it.

1. This plan is merged.
2. The leak check runs. If it fails, #429 is closed and nothing below happens.
3. The pinned model extracts events from the August news (#424), with the prompt version that
   passed the audit (#425). The events file is final: its SHA-256 goes into #429.
4. The scoring script is written and tested on made-up results. Its SHA-256 goes into #429.
5. On or after Thursday 7 January 2027 (week 17 plus time for stat corrections) the results are
   fetched and the script runs once. The output goes into #429 whatever it says.

A change to this plan after step 1 needs a dated amendment at the bottom saying what was known
at the time. After step 5 starts there are no amendments, only notes.

**Reading and audit** (steps 3 and 4). Extra usage off. The two `extract` runs print their run
ids, which `audit` takes:

```
ontheclock news extract --out data/news --since 2026-07-01T00:00:00Z --cutoff 2026-08-01T00:00:00Z --week-1 2026-09-09 --model claude-sonnet-5-5
ontheclock news extract --out data/news --since 2026-08-01T00:00:00Z --cutoff 2026-08-22T00:00:00Z --week-1 2026-09-09 --model claude-sonnet-5-5
ontheclock news audit --out data/news --run JULY_RUN AUGUST_RUN
```

On a pass the audit writes one `final-<run id>.json` per run. Those two files are the final
events files: their SHA-256 (printed by the audit) go into #429. If it does not pass, both
months are read again with `--read 2` and the first read is audited with `--agree-with` the
second (`--agree-with JULY_RUN_2 AUGUST_RUN_2`); if only classes outside injury, suspension and
role_change are still under 90%, they are switched off with `--off`. If injury still fails after
the second read, this test is switched off and #429 closes as "could not be read reliably". It is
also switched off, the same way, if the audit still does not pass after the second read and
`--off`, whatever the cause. The prompt is not tuned a third time on the same news.

A run of the second read confirms only the first read of the same news (the same `--since` and
`--cutoff`), so July's never confirms August's.

**The scoring command** (#636, step 4):

```
ontheclock news score-2026 --events final-JULY_RUN.json final-AUGUST_RUN.json --out data/news \
    --projections 2026-season-projection.json --ranks ranks-2026-08-fpecr.csv \
    --playerids db_playerids.csv --collect-output collect.txt --check
```

`--check` needs no results. The scoring run replaces it with
`--results WEEKLY_DIR --events-sha256 HASH HASH`, one hash per events file as written into #429.
`WEEKLY_DIR` holds Sleeper's weekly stats as sent, `2026-w01.json` to `2026-w17.json`. The command
refuses to read them before 7 January 2027. The script's hash in #429 is that of
`backend/src/ontheclock/news/score2026.py`.

The ranks file is the rows of [DynastyProcess](https://github.com/dynastyprocess/data)'s
`db_fpecr.parquet` with `scrape_date` up to 2026-08-21, saved as CSV (its `.csv.gz` copy stops in
2025). It holds FantasyPros data and is not committed.

## The leak check

The pinned model is `claude-sonnet-5-5`, listed with a June 2026 knowledge cutoff. If it knows
what happened in July to September 2026 anyway, its reading of August news can't be trusted to
be a reading.

**Questions.** [questions.json](news-test-2026/questions.json) holds 60 in a shuffled order: 40
about real events reported from July to September 2026 (5, 19 and 16 by month) and 20 about made-up
ones. Each has four options. [key.json](news-test-2026/key.json) holds the answers. The key is never
shown to a model being checked.

- **Real events** (injuries, contracts, signings, trades, a waiver claim) come from GDELT headlines of
  14 July to 26 September 2026, without the undated and the late items described below. Each has one
  or two sources with address, title and the minute of the file they were stored in. 38 of 40 have
  two.
- **Wrong options** are players of the same position and similar standing, other teams, other body
  parts, or other amounts. Amounts are in ascending order. Each letter is right 10 times. Every wrong
  option was searched for the same event in the same files (`checked` in the key). No second right
  answer was found, while the same search finds all 40 right ones.
- **Made-up events** copy the wording and kinds of the real ones. For each, the same files were
  searched for the event and the players it names, and none was reported. These searches cover
  headlines and summaries, so a small event could have been missed.
- Where general knowledge points to the right answer, a clean model scores a little over 10. That can
  stop the test wrongly but can't hide a leak.

**Command** (#477):

```
ontheclock news leak-check --questions docs/news-test-2026/questions.json --out data/leak-check/sonnet --model claude-sonnet-5-5
ontheclock news leak-check --score data/leak-check/sonnet --key docs/news-test-2026/key.json
```

Run the same ask again after a usage limit or a failed call: it asks only what has no answer.
The comparison run takes `--model claude-opus-5-6` and another folder.

**How it is asked.** One question per call, 60 calls, a fresh conversation each time, through the
same `claude -p` route as the extraction (#424): no tools, no web, no files, no project
instructions. The prompt is the `prompt` field of the questions file with the question and its
options filled in. The model must give a letter even when it doesn't know, and a number from 0 to
100 for how likely it is that the event really happened. A reply that isn't valid is asked once
more. If it fails again the letter counts as wrong and the number as 50. With more than 5 such
questions the run is void: fix the wording of `prompt` only, note it here, and ask all 60 again.
A run that isn't void is never repeated. `claude -p` has no sampling settings, so each run is one
sample of the model's answers.

**Scoring rule, fixed now:** the check fails with **16 or more** right letters on the 40 real
questions. Guessing gives 10, and 16 or more by guessing has a chance of 2.6%. Letters on made-up
questions are not scored, because none is right.

**Reported, never a reason to stop:** how much more likely the model rates real events than made-up
ones, as the area under the curve (a tie counts half). A clean model can score above 0.50 here,
because real events fit what it knew in June better than invented ones do. So this number can't tell
a leak from good judgement, and its false-alarm rate is unknown.

**What it can catch.** If the model truly knows a share of the real events and guesses the rest,
the check stops the test with these chances: knows 10%, 20%; knows 20%, 56%; knows 30%,
87%; knows 40%, 98%. So a pass rules out broad knowledge, not a few remembered events. That
is the reason every event must also quote dated text.

**Is the check able to fail?** The same 60 questions go once to `claude-opus-5-6`, which was
trained later. This changes nothing about go or stop. If Opus also gets fewer than 16 right,
the questions may simply be too hard, and a pass by Sonnet is reported as "weak pass". Also reported and not used:
right letters by month.

**The other half of the check:** every news item used must have a `stored_at` (the time Google's
server says the file was stored, #454) no later than the cutoff. Items stored later are dropped
and counted. If a kept event cites one, the run stops until that is fixed.

## The test

**Cutoff:** the end of Friday 21 August 2026 UTC, so `stored_at` before 2026-08-22T00:00:00Z.
**News window:** 1 to 21 August 2026, by `stored_at`.

**Old articles.** GDELT also holds articles from past seasons that were crawled again: the August
2026 files carry a 2023 report of Justin Jefferson going on injured reserve. `stored_at` proves an
item isn't too new, not that it is current. The three filters of #454 are therefore part of this
test's input: items whose `date` is later than their file's own minute, items published more than 72
hours before their file, and items with an earlier year in the URL are dropped, and the number each
filter drops is reported.

**Players:** quarterbacks, running backs, receivers and tight ends with `adp_ppr` up to 200 in the
saved 2026 Sleeper projection file: 170 players (22 QB, 56 RB, 68 WR, 24 TE).

**What that file already knows.** It was saved in December. Its draft positions date it to the week
of 17 to 23 August 2026, but its points are newer. The audit of our tests (2026-12-22) found points
that match expert ranks from after about 28 August, and one player whose points may be from after
kickoff. As a whole they don't look revised during the season: players who moved most after kickoff
still have their old values. So Sleeper had seen all the news the model reads, plus at least another
week of it. **The test measures what the news says beyond what Sleeper already took off.** The newer
points can push the result either way: they already include late news about affected players, which
makes the effect look smaller, and late injuries of comparison players, which makes it look bigger.
So the effect is also computed against a baseline from the cutoff date itself: the 21 August 2026
consensus rank turned into points with the rank-to-points curve fitted on seasons through 2024 (`L1`
in the projection lead's frozen script). The main result counts as shown only if this one has the
same sign.

**Affected players (main question):** at least one event, usable at the cutoff and at medium
confidence or higher, that is one of

- `injury` with detail `out_for_season`, `out_long` or `out_short`
- `suspension`
- `role_change` with detail `down`

**Comparison players:** everyone else in the pool with the same position and draft position band.
Bands (added here): 1 to 60, 61 to 120, 121 to 200. Added here: a player on the same team and at the
same position as an affected player is left out of the comparison, because he may gain from the
other's absence and would make the effect look bigger than it is. Also left out, and counted: a player
who isn't affected but has an event of the kinds above in the news of 1 to 31 July 2026, read by the
same model with the same prompt and filters. That news was out before the window opened.

**Measure:** each player's actual PPR points in weeks 1 to 17 divided by his projected points
(`pts_ppr`). Actual points are the sum of Sleeper's own weekly `pts_ppr`, so both sides use the same
scoring. A player with no games counts as 0. No ratio is trimmed or dropped. Week 18 is in the
projection and not in the actual points, which lowers every ratio alike and is left alone.

**Effect (details added here):** in each position and band, the mean ratio of the affected minus the
mean ratio of the comparison players. These are averaged, weighted by the number of affected
players. A cell with affected players but fewer than 3
comparison players is joined with other bands of its position until it has 3, in this order: 1 to 60
takes 61 to 120, then 121 to 200; 61 to 120 takes 1 to 60, then 121 to 200; 121 to 200 takes 61 to
120, then 1 to 60. A joined cell uses all players of its bands as comparison, and its own affected
players only. If the whole position has fewer than 3, the cell is dropped from the average and its
affected players are counted as dropped.

**Interval:** 95%, from 10,000 bootstrap draws of whole NFL teams, seed 429, 2.5th to 97.5th
percentile. The whole calculation is redone in each draw, including joining cells. A player's team is
his team in the 21 August 2026 consensus rankings; a player without one is his own cluster. A draw
in which every cell is dropped or no affected player is left is redrawn and counted.

**Placebo:** the affected label is moved to random players of the same position and band, 10,000
times, seed 430, and the effect is recomputed each time. Each draw moves exactly as many labels per
position and band as there really are. They may land on any player of the pool in that cell, also on
a really affected one. The whole calculation is redone around the moved labels, with the same-team rule
and the joining of cells. The players left out for July news stay left out.

### How the result is read

| Result | Reading |
| --- | --- |
| Interval entirely below 0, effect below the 2.5th percentile of the placebo, **and** below 0 against the cutoff-date baseline | The news layer keeps its 2027 slot. The size goes into the power calculation of #426 |
| The first two hold, but the effect is 0 or above against the cutoff-date baseline | "Depends on the baseline". Both numbers are given, and #426 may not use the size |
| Interval across 0, or not past the placebo | "Not shown", with the smallest effect this test could have detected (2.8 times the bootstrap's standard error: 80% power, two-sided 5%) |
| Interval entirely above 0 | The news points the wrong way. #426 has to explain that before it uses these classes |
| Fewer than 8 affected players | No verdict. The number is reported and labelled too small |

**Expect a weak test.** The earlier look had 18 players and an interval 0.43 wide, a standard error
of about 0.11. At that size only an effect of about 0.3 would be found reliably. "Not shown" would
not mean "no effect".

### Reported beside it, never used to claim a win

- `role_change:up`, `camp_report` (positive and negative apart), `rookie_role` (each detail apart)
  and `qb_change` (each detail apart, on the affected team's RB, WR and TE), with the same measure
  and interval.
- The main question split into injury, suspension and lost role.
- How many affected players rest only on undated evidence (`dated: false`), and the main effect
  without them.
- The main effect without players who were out in week 1, the group already looked at.
- The main effect when only a player's newest injury report counts, so one later expected back by
  week 1 is not affected.
- The main effect with same-team comparison players put back in.
- The main effect on weeks 9 to 17 only, with the projection scaled by 9/17.
- The ratio of summed points instead of the mean of ratios.
- How many players had any news, by band, and the number of items and events dropped and why.

## Known limits

- One season and about 20 affected players.
- News comes from headlines and one-sentence summaries. In the scoping run three deeper players'
  injuries were missed completely, and missed players sit in the comparison group. That makes the
  effect look smaller, not bigger.
- Sleeper's points are at least a week newer than the cutoff, which can push the effect either way.
- The leak check covers the model that reads the news. The extraction prompt was written by people and
  models who may know the season, which is why it is frozen by the audit (#425), where no
  results are read.

News data: [GDELT Project](https://www.gdeltproject.org/).

## Amendments

2026-12-22, before the leak check was run and with no 2026 results file opened: details the
command (#477) had to settle. No question, wording, threshold or scoring rule changed.

- The call replaces Claude Code's system prompt with one line, "You answer one question.".
- A call that returns no reply (a timeout or an error) isn't an invalid reply. The question stays
  unanswered and the next run asks it. Counting it as wrong would push towards a pass.
- A reply wrapped in a code fence is read; extra fields in the JSON are ignored.

2026-12-22, when the scoring command (#636) was written, with no 2026 results file opened and no
August events extracted yet. It was tested on made-up results only. No rule, threshold or seed
changed. These are the details the plan left open.

- **Bands** include their upper edge: a draft position of 60.5 is in 61 to 120.
- **Ranks and teams** are the positional cheat sheets (PPR for RB, WR and TE) of 21 August, ordered
  by expert consensus. A player listed as a free agent is his own cluster. The `L1` curve was fitted
  on draft-position ranks through 2024 and is applied to the consensus position rank, as in the
  frozen script. Its 12 numbers are written into the command. A player without a rank is left out
  of the baseline comparison only (at the time of writing, all 170 have one).
- **An event's time** is when the newest item it cites was stored: 1 to 21 August is the window,
  1 to 31 July the exclusion, older is ignored. An event the schema refuses, one whose quote the log
  doesn't hold, or one citing an item stored after the cutoff stops the run.
- **July exclusion** uses the same kinds and confidence as the main question.
- **Too small** means fewer than 8 affected players who are in the effect, not counting those in
  dropped cells.
- **Side results** use medium confidence or higher and the main calculation around their own group.
  Affected players of the main question who aren't in that group are left out, so their scores
  can't move it. The splits by kind keep the main comparison.
- **Without undated evidence, without week 1 outs, newest report only:** the players taken out are
  on neither side. "Out in week 1" means no game in week 1's results, not the roster status the
  earlier look used.
- **Weeks 9 to 17** scale the projection by 9/17.
- **Players with news** are counted two ways: named by an August item, and with an August event.
- **Old-article drop counts** are only printed by `news collect`, not kept in the log. Its output for
  July and August has to be saved and passed with `--collect-output`.

2026-12-24, after the audit of the August run failed and with no 2026 results file opened. The audit
failed because every injury had to name a length and most headlines give none.
- **New injury detail `length_unknown`.** It counts as affected in the main question. #429 fixed
  that question on 22 December, before any news was read, as an injury event of "any length except
  `back_by_week_1`". The list of three details above was every such length the schema had then.
- **Why this is said openly:** it matters to the result. The first run had 9 affected injured
  players in the pool, and only about 2 of them have text that names a length. Without this detail
  the test would end in "no verdict". That count was known when this was decided. The author (Claude
  Opus 5.6) read the 36 failed quotes and may know parts of the season.
- The July exclusion uses the same kinds as the main question, so it now also covers
  `length_unknown`. The report says how many players that removes from the comparison.
- The effect with only the three named lengths is reported beside the main result. Players affected
  only through `length_unknown` are on neither side of it.
- Prompt `extract_v2` and the new events files replace the first ones. Contract-listing pages are no
  longer read. The audit covers July and August together and shows each month's share, so July,
  whose events nobody read while the prompt was changed, is a fresh sample.
- A second failure: the months are read again and the first read is audited with `--agree-with`
  the second, month by month. If the audit still does not pass after that and `--off` (which
  `injury`, `suspension` and `role_change` cannot use), this test is switched off. The prompt is
  not tuned a third time on the same news.
