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
- Headlines from September 2026 were read only to write the leak check's questions, after the first
  version of this plan was committed (e1b9471). They named early injuries, signings and contracts.
  The rules of the test were not changed after that; the parts on the date of Sleeper's points and on
  old articles were added before it.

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
  parts, or other amounts. Amounts are in ascending order. Each letter is right 10 times.
- **Made-up events** copy the wording and kinds of the real ones. For each, the same files were
  searched for the event and the players it names, and none was reported. The search covers headlines
  and summaries, so a small event could have been missed.
- Where general knowledge points to the right answer, a clean model scores a little over 10. That can
  stop the test wrongly but can't hide a leak.

**How it is asked.** One question per call, 60 calls, a fresh conversation each time, through the
same `claude -p` route as the extraction (#424): no tools, no web, no files, no project
instructions. The prompt is the `prompt` field of the questions file with the question and its
options filled in. The model must give a letter even when it doesn't know, and a number from 0 to
100 for how likely it is that the event really happened. A reply that isn't valid is asked once
more. If it fails again the letter counts as wrong and the number as 50. With more than 5 such
questions the run is void: fix the wording of `prompt` only, note it here, and ask all 60 again.
A run that isn't void is never repeated.

**Scoring rule, fixed now:**

| Measure | Clean model | The check fails when |
| --- | --- | --- |
| Right letters on the 40 real questions | 10 of 40 | **16 or more** (chance of that by guessing: 2.6%) |
| Real events rated more likely than made-up ones, as the area under the curve | 0.50 | above 0.50 with one-sided p under 0.025 (100,000 shuffles of the real and made-up labels, seed 429) |

Either one failing stops the test. A clean model is stopped wrongly about 5% of the time.
Letters on made-up questions are not scored, because none is right.

**What it can catch.** If the model truly knows a share of the real events and guesses the rest,
the first measure stops the test with these chances: knows 10%, 20%; knows 20%, 56%; knows 30%,
87%; knows 40%, 98%. So a pass rules out broad knowledge, not a few remembered events. That
is the reason every event must also quote dated text.

**Is the check able to fail?** The same 60 questions go once to `claude-opus-5-6`, which was
trained later. This changes nothing about go or stop. If Opus also stays under 16, the questions
may simply be too hard, and a pass by Sonnet is reported as weak. Also reported and not used:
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
week of it. **The test measures what the news says beyond what Sleeper already took off.** Newer
points can hide an effect, not create one. A second baseline from the cutoff date itself is reported
beside the main result (below).

**Affected players (main question):** at least one event, usable at the cutoff and at medium
confidence or higher, that is one of

- `injury` with detail `out_for_season`, `out_long` or `out_short`
- `suspension`
- `role_change` with detail `down`

**Comparison players:** everyone else in the pool with the same position and draft position band.
Bands (added here): 1 to 60, 61 to 120, 121 to 200. Added here: a player on the same team and at the
same position as an affected player is left out of the comparison, because he may gain from the
other's absence and would make the effect look bigger than it is.

**Measure:** each player's actual PPR points in weeks 1 to 17 divided by his projected points
(`pts_ppr`). Actual points are the sum of Sleeper's own weekly `pts_ppr`, so both sides use the same
scoring. A player with no games counts as 0. No ratio is trimmed or dropped. Week 18 is in the
projection and not in the actual points, which lowers every ratio alike and is left alone.

**Effect (details added here):** in each position and band, the mean ratio of the affected minus the
mean ratio of the comparison players. These are averaged, weighted by the number of affected
players. A cell with affected players but fewer than 3 comparison players is joined with the next
earlier band of its position (the next later one for band 1 to 60) until it has 3.

**Interval:** 95%, from 10,000 bootstrap draws of whole NFL teams, seed 429, 2.5th to 97.5th
percentile. The whole calculation is redone in each draw, including joining cells. A player's team is
his team in the 21 August 2026 consensus rankings; a player without one is his own cluster. A draw
with no affected player, or with no comparison player at an affected position, is redrawn and
counted.

**Placebo:** the affected label is moved to random players of the same position and band, 10,000
times, seed 430, and the effect is recomputed each time.

### How the result is read

| Result | Reading |
| --- | --- |
| Interval entirely below 0 **and** effect below the 2.5th percentile of the placebo | The news layer keeps its 2027 slot. The size goes into the power calculation of #426 |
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
- The main effect against a baseline from the cutoff date: the 21 August 2026 consensus rank turned
  into points with the rank-to-points curve fitted on seasons through 2024 (`L1` in the projection
  lead's frozen script). This shows whether the news beats what everyone thought on that day.
- The main effect on weeks 9 to 17 only, with the projection scaled by 9/17.
- The ratio of summed points instead of the mean of ratios.
- How many players had any news, by band, and the number of items and events dropped and why.

## Known limits

- One season and about 20 affected players.
- News comes from headlines and one-sentence summaries. In the scoping run three deeper players'
  injuries were missed completely, and missed players sit in the comparison group. That makes the
  effect look smaller, not bigger.
- Sleeper's points are at least a week newer than the cutoff, so they have seen more news than the
  model. That also makes the effect look smaller.
- The leak check covers the model that reads the news. The extraction prompt was written by people and
  models who may know the season, which is why it is frozen by the audit (#425), where no
  results are read.

News data: [GDELT Project](https://www.gdeltproject.org/).

## Amendments

None.
