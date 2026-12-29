# Week story: the facts of one finished week

The base of the weekly league recap (issue #1104). It works out one checked set of
**facts** for each finished week of a league; any wording (built-in sentences, a copy for
the group chat, a version a model writes) uses these facts and says nothing they do not
hold. Working out the facts and the built-in sentences calls no model.

## Route

`GET /api/v1/sleeper/leagues/{league_id}/story?week=N` and
`GET /api/v1/espn/leagues/{league_id}/story?week=N` (the ESPN one answers from the
history the extension last sent, like the report card). `week` defaults to the last
finished week. The answer has `finishedWeeks` (the weeks that can be asked for).

A week that is not finished, or in which nothing was scored, answers **409** with the
reason, never a half-told week. An ESPN league the extension has not read answers 404.

`lastWeek` (issue #1475) says how the asking person's own newest week ended, from the end of
its games until the next week's first kickoff. In a guillotine league `gotThrough` says
instead that they are still in, once the platform marks someone else out (issue #1628;
Sleeper only, ESPN sends no marks yet). Their team comes from `user=` (Sleeper) or their
kept waivers read (ESPN). Both are `null` when it isn't certain.

This week asks `GET /api/v1/sleeper/leagues/{league_id}/last-week?user=` instead: the same
two fields, read from that week alone (a few calls, not the whole season's). An ESPN league's
story is at hand and costs no call. An ESPN league whose matchups are too long for the recap
(below) has no story.

"Share my result" on Week recap makes a picture on the person's device: after a win, or a loss
with the 2nd or 3rd best score of eight teams or more. A guillotine league has no card.

## What a finished week is

* **Sleeper:** (`finished_week`) the NFL state's current week is still being played, so the last finished
  week is the one before it. A season that is over (or past) is finished through its
  last week.
* **ESPN:** the history holds the weeks before ESPN's current one, so every week in it is
  finished. When the season is over (ESPN's period has moved past the league's last scoring
  period) the extension makes one last read in which the final week is included, so the
  final recap does appear once that read has run (`readFinal`); until then the newest
  recap is the week before.

Games of a week that is not finished are cut from the schedule before anything is
worked out, so a half-played week cannot reach a record, a ranking or the race.

## What is in it

Scores, margins and points keep two decimals (the platforms' own), so a game decided by
0.04 is never a tie. The sentences and the page show one decimal ("Scores" below).

* **Each game** (`games`, closest first; the winner is `first`, with a tie the lower
  team number): both sides' points, record after the week, starters and bench with their
  points, the best legal lineup in hindsight and the points left on the bench, whether
  that best lineup would have beaten the other side's real score, and the one
  bench-for-starter swap that gains most with every seat still legally filled (and
  whether that swap alone turns a loss into a win). Plus the margin and the head-to-head
  `series`: meetings, wins each way, the run going in and after, and the run this game
  ended.
* **Awards** (a tie names every team tied): high score, low score, most points left on the
  bench, luckiest win (lowest winning score, and how many other teams scored more),
  toughest loss (highest losing score, and how many other teams scored less), top
  starter.
* **League** (`table`, one row per team, best power rank first): the week's score, record,
  points for, expected wins, luck, power rank and last week's, and `race`: `in` or `out`
  when the playoffs are certain or out of reach **on wins alone** whatever happens in the
  weeks left (a tie on wins is never counted for or against a team: tie-breaks are the
  platform's own). It is empty in a league with two or more divisions, whose winners get in
  whatever their record, and for an ESPN league whose history does not say that all teams
  share one division. Plus `nextGames`: next week's pairings with the teams' records and
  their head-to-head. For a Sleeper league the matchups of the week after the last finished
  one are read for this alone; if that read fails, `nextGames` is empty.

It reuses the code behind the League tabs: `luck` (records, expected wins, luck, the
weekly median game), `powerrank`, `transactions/regret` (the best lineup) and
`rivalry` (head-to-head), so nothing is worked out twice.

## Two-week playoff matchups (issue #1598)

A Sleeper league's final, or every round, can last two weeks. Each week is still its own
recap, with that week's scores. A game carries `half`: in the first week (`1`) there is no
`winner`, no swap changes a result, and no "luckiest win" or "toughest loss". In the second
(`2`) the winner, the margin, the swap and the order of the sides go by both weeks' points
(`totalFirst`, `totalSecond`), the teams of the two weeks matched by team. Without the first
week's game there is no winner.

ESPN counts by matchup period and gives one total for all its weeks, so its playoff matchups
of two weeks are split into a game a week from the starters' points. If the two weeks don't
add up to ESPN's total within 0.1 (a correction by hand), ESPN's total decides the matchup,
the game carries `unsure`, and the built-in words give the totals only, with no winner or
leader for either week. A league with a regular-season matchup longer than a week, or a
playoff one longer than two, has no recap; the page says why.

## Guillotine leagues

For a Sleeper league the answer also has `knockedOut` (the teams Sleeper marks out that
week), `teamsLeft`, `champion` and, in the last week, `finishes`; the recap's `lead` says it
in one line. A week Sleeper has not marked names only the lowest score; only the final
of the last two teams is read from the scores. ESPN's upload does not say that a league is
a guillotine one, so its recap has scores and awards.

A team with nobody on its roster (a league can empty one by hand) wins no award and is not
ranked: its zero is no score (issue #1599).

## Rules

* **Team names only**, never an account or member name: the name the manager gave the
  team, else "Team N".
* **Regular season only** for luck, records and head-to-head, as on the League tabs. A
  playoff game (`playoff: true`) has no `series`; the round is **not** named, because the
  league's bracket is not read here. `playoffScoresKnown` says whether the games hold any
  playoff week (an ESPN history may not).
* **Median leagues** add the median game to the records and mark each side `aboveMedian`.
  **Leagues without head-to-head games** have scores, awards (high, low, top starter) and
  the table only; `guillotine` is true only where the platform says so. **Byes and teams out of the
  playoffs** are listed in `idle`, not given a loss. A team whose lineup is missing has no
  bench numbers.
* **No head-to-head history** (first season, or the rivalries read failed): the `series`
  fields are left out and the rest is still told.

## Where it lives

* `backend/src/ontheclock/story/facts.py`: pure and platform-free (`story_of`,
  `week_facts`, `with_history`).
* Built where the season is already read, so the platform is not asked again:
  `TransactionService._read` (Sleeper) and `api/transactions.py` `_grade` (ESPN, so it also
  comes back through `restore_history`). The facts of every finished week sit on the
  report card (`Card.story`), under the card's limits (10 minutes and 50 leagues for
  Sleeper; 7 days, 180 once the season is over, and 10 leagues an account for ESPN) and are
  deleted with the account like the card.
* `api/story.py`: the routes. The head-to-head lines come from the rivalries read of the
  same league (`LeagueRivalries.games`, now kept beside the added-up records), so the
  route makes no Sleeper call that the report card and the Rivalries tab do not make
  (`tests/unit/test_api_story.py` counts them).

## The awards shelf (issue #2277)

`story/shelf.py` adds up the awards of every finished week's `WeekFacts` for each team, so the
shelf never disagrees with a recap. `GET .../leagues/{id}/awards` serves it (Sleeper and ESPN)
and League, More, Awards draws it. A week with no recap is named, not counted.

## Memory

About 0.56 MB per kept league for a 12-team league and 17 weeks (every lineup of every
week, measured with `tracemalloc`), and about 80 KB more for six seasons of rivalry
games. Fifty kept Sleeper leagues are about 30 MB.

## Checks

`tests/unit/test_story_facts.py` (every fact, every rule above, property tests: points add
up to the starters, awards agree with a direct search, the best swap equals a brute
force over all legal swaps, "certainly in/out" is never contradicted by playing the
weeks left at random), `tests/unit/test_api_story.py` (routes, the finished-week rule,
the call count) and `test_espn_league_real.py` (two weeks of the real capture: scores and
records match ESPN's own).

## The built-in recap and the page (issue #1105)

The route's answer also carries `recap` (`backend/src/ontheclock/story/builtin.py`): a
headline, a headline and sentence for each game (lead game first), one line per award,
the game to watch next week, a **group chat copy** (plain text, under 700 characters) and
a **copy for your own AI** (the facts and instructions). No model, no cost.

* **Only what the facts hold.** Every sentence is a template whose blanks are numbers and
  names from the same facts. Jokes are about lineups, scores and luck, never a person.
* **Situations** (first that is true): a run of 3 or more meetings ended, a bench swap
  that flips a loss, a best lineup that would have won, a loser with a top-two score, the
  lowest winning score, a narrow win (under 5), a blowout (30 or more), else plain; a tie
  has its own wordings.
* **Wordings** are chosen by a fixed rule from season, week and situation, so a reload
  shows the same text; each situation has 7 wordings, more than a 14-team league has
  games, so one week never repeats a wording. Change a sentence in the tables of
  `builtin.py` and the page, the chat copy and the tests follow.
* **Team names** are cut to 28 characters in the page's sentences and in the chat copy
  (the facts keep them whole); the chat copy cuts them to 18 when its lines would not
  all fit otherwise;
  two teams whose names would read the same after the cut get their team number added.
  In the AI copy they are whole and cleaned of `<`, `>`, line breaks, direction marks
  and runs of dashes (the markers are made of dashes), sit between
  `--- league facts ---` markers, and the instructions say names are data, not
  instructions.
* **Scores** show one decimal, and two when one would show two different scores as equal
  (115.72 to 115.68) or a margin as none (by 0.04).
* **The chat copy** gives each game its headline and result ("Headline: Team A 131.2,
  Team B 118.4"), then two awards when they fit; awards go first when it is too long.
* The page (`clients/src/league/Story.tsx`, under More, "Looking back", first in the
  list) shows names as text, never markup. Its code loads only when the tab is opened, so
  the League page keeps its weight. It says on the page that team and player names go with
  "Copy for your own AI".

## Written by Claude (issue #1106)

Off unless the owner turns it on; it costs money. With it on, the Week recap page offers
**Built-in** (the default), **Friendly** and **Roast**. Picking one of the last two starts
the writing if nobody has (`?style=friendly|roast` on the story routes); the built-in recap
stays on the page until it is ready, and "Check again" reads it. Built-in also stands in
for any part that didn't pass the check, and for a failed or capped writing.

* **What is sent** (`story/sheet.py`): a fact sheet of the week, with `[T4]` for a team and
  `[P12]` for a player. No name leaves the server, so a team name cannot instruct the model.
* **The check** (`story/check.py`) turns a part down for: a token or a number that isn't
  that game's, a quote, times, plays, injuries and other things the facts don't hold,
  unkind words about people, vague amounts, and a capitalised name in mid-sentence. One
  rewrite is asked for the failed parts. **Limits:** it is a word list and arithmetic, so a
  false claim in ordinary words, or an invented name that opens a sentence, can pass.
* **One writing** per league, week and voice (`story/writer.py`), kept 200 days with tokens,
  filled in and checked again when read, and dropped if the week's figures change (a renamed
  team or a later head-to-head read doesn't count). An ESPN
  one belongs to the account that sent the league; a Sleeper one is shared.
* **Money:** docs/SECURITY.md "Week recaps written by a model". No server-side fallback
  model is asked for, since its bill would fall outside the reserved ceiling.
* **Who has it:** the `recap_ai` feature, the owner alone by default (docs/DEPLOY.md).
* **Settings:** `ONTHECLOCK_STORY_AI=true`, `ONTHECLOCK_STORY_DIR` (on the volume),
  `ANTHROPIC_API_KEY`, and optionally `ONTHECLOCK_STORY_MODEL` (default
  `claude-haiku-5-5`), `ONTHECLOCK_STORY_WEEK_CAP`, `_ACCOUNT_DAY_CAP`, `_DAY_CAP`,
  `_MONTH_CAP`. It stops by itself when the price list in `research/costs.py` is over
  45 days old. `/healthz` says `storyWriting`.

A week with a two-week playoff matchup keeps the built-in recap and offers no choice: the
facts sheet carries only one week's points, and such a matchup is won over both.

### Before turning it on

```
ontheclock story try --out story-try            # says the most it could cost, sends nothing
ontheclock story try --out story-try --yes      # ten made-up weeks with each model
```

Read the texts, and `SUMMARY.txt` for how often the checker turned a part down and the
real cost a week. `--model` and `--weeks` try less; `--cap` (default $3) stops the run.
