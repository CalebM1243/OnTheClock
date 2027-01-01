# Prep board

The pre-draft page at `/app/board/` (`clients/src/board/`, `backend/src/ontheclock/board/`,
route `api/board.py`). It answers "who do I want, and when?" before the draft starts.

## What the three prep pages send

The tier list, the cheat sheet and Keepers use all of "Your league" (#1290). Every field
is optional; without it the answer is as before.

* Tier list (`GET /api/v1/board`): `te_premium` (0 to 2) and `slots` (spots by name, comma
  separated, the cheat sheet's names and limits; anything else is a 422). `slots` is sent only
  when the starters are not the usual ones, so most leagues share one kept list. `superflex`
  still picks the draft list, and there is no two-quarterback list (the page says so).
* Cheat sheet (`POST /api/v1/sheet`): `budget` (1 to 1000, an auction only) and `passTd`.
  At their usual values neither is part of the draft id.
* Keepers (`POST /api/v1/keepers`): `league.slots` and `league.passTd`. A visit from a
  draft's link uses that draft's settings, not the league's spots.

## Where the league comes from

"Your league" (one record in this browser, read by every prep page) is filled from the
ESPN league the extension read, never from a guess (#993; `docs/PRACTICE.md`, "One league
on every page"): the name, team count, scoring, lineup and the person's own draft spot
from ESPN's draft order. On a first visit, with one ESPN league and nothing saved, that
league is used without a press and the page says so; once settings are saved it is only
offered. Every prep page that names an ESPN league reads the list once on opening and
compares every field the fill-in sets (draft spot, size, scoring, draft type, lineup, tight
end bonus, passing touchdown, budget) with what ESPN itself said last time (kept in
`ontheclock.espn.seen.v1`, and only from a read that had the practice copy, so a failed read
never counts as ESPN changing its mind). A change is taken and said once ("Your draft spot
changed on ESPN: was 5, now 10."; when ESPN had said nothing before it reads "ESPN has your
draft spot: 10. It was 3 here."); a value the person typed after ESPN's last word is kept,
and a withdrawn order or a scoring that fits none of the three is said too. A league named on
the League page whose settings were never read is filled in whole. A failed read changes
nothing. A spot past the size the pages use is "not known". An unknown draft spot is never
pick 1 unsaid: the bar shows no "pick N", and the cheat sheet says before it is made, and on
the printed sheet, that it is for pick 1 (an auction has no spot, so nothing is said).

## Get ready (#998)

Every Prep page has "Your league" in one row: the league by name (never its number), its
settings, one tag ("3 to do", or "All set") and Change. There is one "Get ready" list, on the
Draft page (`/app/#get-ready`, `clients/src/site/LeftToDo.tsx`): before a draft the tag leads
there, and so does the list's old address, `/app/board/#get-ready`. For settings that were
only typed, a league nothing was read of yet, and a league that has drafted, the tag opens
what is lacking under the row instead. A line of the list that is fixed in the league's form
leads to `/app/board/#set-scoring` (or `fill`, `league`, `slot`), which opens Change at that
box. `clients/src/site/GetReady.tsx` draws the tag and `clients/src/site/ready.ts`
holds the facts and the words. Every line comes from something this browser already holds
and nothing is asked of ESPN or Sleeper for it:

* **The draft date**, in the reader's time zone ("Your draft: Fri, Aug 27, 7:00 PM CDT (in
  8 days)"). ESPN: `draftDate` on `GET /api/v1/practice/espn-leagues` (ESPN's kept
  `draftSettings.date`; 0, a past-of-2020 or a far-off placeholder is "no date"). Sleeper:
  `draftDate` on the league read the Keepers/League bar already makes when a Sleeper league
  is filled in (the coming draft's `start_time`). No date: "No date set on ESPN yet". Days are
  calendar days in the reader's time zone ("today", "tomorrow", "in 3 days").
* **Gone once the draft has started.** ESPN's `draftDetail.drafted` or `inProgress`, or a
  Sleeper draft of the league that is drafting, paused or complete, send `drafted: true` and
  the list is not shown (a Sleeper league with no draft at all has not drafted). A date more
  than a day past also removes it.
* **League read**, with its age (`readAgeSeconds` for ESPN, the time of the fill-in for
  Sleeper); after a week it says to read it again.
* **Scoring and lineup** (ticked once the settings were read and the scoring confirmed) and
  **draft spot** (not shown for an auction). While the league has no draft order it is a note,
  "Your league hasn't set the draft order yet", and is not counted.
* **Practice**: ticked when a practice draft started for this league in this browser has
  finished (the Practice page keeps the league each draft was started for); one older than 60
  days is last season's and not counted.
* **Cheat sheet**: ticked when it was printed for this league. The Print button keeps the
  spot, size, scoring and date the sheet was made for; if any of them differs now the line
  says what changed ("draft spot was 5, now 10"; also teams, scoring, draft type, lineup and
  date) and links to print again. The values are those of the sheet that was made, not the
  setup when Print was pressed. A sheet printed 7 or more days ago is not ticked either (the
  player numbers move: "print it again close to the draft"), and one older than 60 days is
  "not printed".

All of it is kept in `ontheclock.ready.v1` (the newest ten leagues and five unfinished
practice drafts, every field checked on the way in). The league bar keeps the ESPN and
Sleeper facts itself, so it is the same on every Prep page; a Sleeper league saved before
this says its read's age and date aren't known and to fill it in again. The count is what
can be done now, and a league never read here gets none. Each page reads the marks again when
it comes back into view. "Remind me before my drafts" and, in the week before, the way to set
up a draft you will miss are under the list on the Draft page.

## What it shows

* **Tiers.** Every projected player valued the way the live advice values him before any
  pick (`value_board` with `Demand.before_the_draft`: points over replacement, minus risk,
  plus upside; checked research findings applied when the server has them). A new tier
  starts where value drops by more than 8% of the list's range (at least 3 points), and a
  tier holds at most 10 players. Overall tiers when every position shows, a position's own
  tiers when one is picked. The top 220 players by value, plus anyone the room drafts
  inside 220 picks however low we value him (so the most overvalued players are on it).
  A player whose projections list him `IR`, `Out` or `PUP` is not tiered with the healthy
  (tier 0, listed last as "Injured, not tiered", no sleeper/overvalued label) and the
  cheat sheet lists him apart (any letter case); `Questionable`, `Doubtful` and `Sus`
  (suspended, back on a known date) stay in the tiers, with a badge. This is the
  platform's status when the projections were read. Before a season the board stands in
  with the season being played; those statuses are about a season that is over, so then
  nobody is moved: the badge says "as of 2026" and the player keeps his rank (the cheat sheet too). Players are
  moved only on the draft's own season's projections.
* **Which list the average pick is from.** The drafted season's own list when it can be read
  and places at least 50 players, else the season before's
  (`sessions/room_list.py`, `listed_payload`): the same one practice drafts and pick odds read.
  So in winter the Board shows early picks for the new season beside last season's points, and
  says so. Keepers still reads the list of the season its points are from, because it works
  advice out from it (#2459).
* **Sleepers and overvalued.** `gap = ADP - value rank` on Sleeper's draft list for the
  format (`LIST_FIELDS`). Nobody is labelled while the list is a newer season's than the points. A label needs a gap of at least 10 picks *and* at least 20% of
  the ADP, so 10 picks counts at pick 30 but not at pick 120.
* **Moving up & down** (ADP movers). The server keeps one dated copy of the list a day (top 400 of each ADP
  field, 45 days, `adp_history.json` beside the accounts file). A background job
  (`board/snapshots.py`) checks once an hour and keeps today's copy from the projections
  advice already holds, so no page visit is needed and no extra Sleeper reads are made;
  serving a board also keeps one. The board compares the newest copy with the one about a week older. Public data,
  nothing about any account. Empty until there are two days.
* **Dynasty values, kept daily.** The same job keeps one dated copy of the dynasty trade
  value chart for both formats (top 300, value and place, with the list's season and what
  the curves were fitted on), 120 days in `dynasty_values.json` beside the accounts file
  (`dynasty/value_history.py`). It is for showing who rose and fell: a day that isn't kept
  can't be shown later. Public data, nothing about any account.
* **Who changed clubs, kept daily.** The same job looks once a day at which players changed
  clubs (`club_changes.py`, `club_changes.json` beside it, kept all year; #2209), so that a
  page can list the off-season's moves later.
* **Depth chart moves, kept daily.** The same job also looks once a day at the first four
  at QB, RB, WR and TE on each club's chart (`depth_changes.py`, `depth_changes.json`
  beside it; #2707). A move is written once two days' copies agree, dated to the first.
  Changes of a player's injury word are kept the same way (`injury_changes.py`; #2708).
* **My list.** A tag (On my list, Avoid, My bargain, Watch; the extension still says Target) and a line of text per player,
  per account (`notes.sqlite3`, sealed with the data key when set, at most 400 players,
  500 characters). Deleted with the account (`board-notes` holder). The live panel
  (extension and phone page) reads them once when a draft opens and shows the tag next
  to the player.
  The practice page and the printed cheat sheet read them the same way: the sheet marks a
  target with a star and a player to avoid with a cross (readable in black and white, with a
  one-line key, and in the pick table too), and adds a line "Out on your list"
  when a target is listed IR, out or PUP. The board adds one line above the tiers and at the
  top of My list when a player on it is out ("1 of the 6 players on your list is out: Name
  (IR)").
  Questionable and doubtful don't count, and an injured player who isn't a target causes no
  notice. Tags are only shown: they never change the advice, values or order, a failed read
  leaves every page as it was, and tags are matched by `sleeper:<id>` or the bare id.
* **My list, during a draft.** On the website's Draft page and in a practice draft, the
  players tagged Target, My bargain or Watch are "My list" (`clients/src/core/my-list.ts`):
  a line on Advice names the ones most likely to be taken before the next pick, and a
  "My list" filter in Who lasts shows only them, with the ones already taken underneath
  ("Gone: Team 4, 3.07"). A star beside every player in Who lasts puts him on the list or
  takes him off, by writing the Target tag through the same `PUT /board/notes/{id}`
  (`core/save-tag.ts`, `ui/useStars.ts`): the star turns at once and turns back if the
  save fails. No star shows until the tags have been read. The star sends only the tag, and
  a save without `note` keeps the stored one, so it never writes over a note. In the panel
  beside ESPN or Sleeper (the extension) the star asks the background worker to make the
  same write with the person's key (`saveTag` / `tagSaved` in
  `clients/src/extension/protocol.ts`; the worker checks the id, tag and note before sending
  anything). Like the tags, the list is only shown: it changes no advice, value or order.

Next season's list is kept apart (`board/early_picks.py`, `early_picks.json`): one copy a
week of the top 300 of each list, all year, for the early picks page (#2260).

## Format, not league

The page reads the format from "Your league", the one record every draft prep page
shares (`ontheclock.setup.v1`, `clients/src/site/league-setup.ts`, edited in the bar
`LeagueBar.tsx`): scoring (PPR, half, standard), one QB or superflex (a 2-QB league uses
the superflex list, and the bar says so), teams, 4 or 6 points per passing touchdown. The
request carries only those four values. No league link, id or name is sent to the board;
a league filled in from Sleeper or ESPN only sets the record. A person who has used the
cheat sheet, keepers or board before starts from what they last saved there (those old
keys are read, never deleted). Seasons follow the advice: the season being played or the next,
and next season stands in with this season's projections until its own are out.

## Since you last looked (issue #2708)

A card on the Draft page and in the Board's My list: the players on the person's list
(Target, My bargain, Watch) who have a new club, injury word or depth chart place since
they last pressed Got it, or else since their last visit before today, at most 45 days
back. `GET /api/v1/board/since` answers it from the daily keeps; `POST .../since/got-it`
notes it was read. Only those days are kept (`board-notes`, deleted with the account).
No average picks or ranks. Off while the NFL regular season runs.

On the Board (#3093) the card also stands over the players, in one line, when it has a change
to show and the window is 900 px or wider. That is decided once, as the list is drawn
(`board/use-since.ts`): on a phone, and when the answer comes later than the list, My list
gets the number of changes instead, so the players never move.

## What stands over the players (#3093)

The Board opens on players: the Prep tabs, the views, the league in a quiet line, what the
list rests on (a season that stands in, an auction's prices, keepers), the positions, then
the first tier. At 390 by 760 three players are whole on the screen, also for one position,
and at 1440 by 860 two rows; `tests/e2e/board-top.e2e.mjs` measures it. Anything new about
the page goes under the list or into that line. On a phone the bars of the tiers follow the
second tier when they would take a line of their own.

## Your own call on a player (issue #3111)

In a player's view on the Board a person can say how many games he will miss (0 to 17) and
how good he is when he plays (a lot worse to a lot better: 0.8, 0.9, 1, 1.1 or 1.2 times his
points a game). It is an opinion, never called a forecast of ours. `board/own_calls.py` holds
the rules, `api/own_calls.py` the routes, `clients/src/calls/` the pages' part.

- It changes his season's points before the players are valued, so value, tiers, bargain or
  overpriced and the most to bid follow. What others will likely pay does not.
- It counts only where a page asks with `own_calls=true`: the Board (with its auction
  prices) and the cheat sheet, for the signed-in person. Draft advice, Rankings and the
  season pages never ask. With no call every answer is the same to the byte.
- A called number is never written alone: the row, the view's tile, the hover card, the
  comparison, the tier picture, the printed sheet, the kept page and the spreadsheet carry
  the mark and, where there is room, both numbers ("184 (listed 241)").
- A line over the list says how many count, with "Show without" for this look.
- At most 40 for an account. They are for one season: closed once it starts, gone the next
  year, and the Board says so in a line.

## Since last season (issue #3121)

`GET /api/v1/players/{id}/since-last-season` answers at most five facts about a player,
from the end of a season (11 January) to week 1 (9 September): what he did, then the
unusual ones. It reads only what the server holds (finished seasons, last season's weekly
file, the draft class, the injury history file, the kept average picks); a source that is
missing, slow or broken only drops its line. Facts only, never advice.

The limits are a table at the top of `api/since_last_season.py`, in the order said:

| Fact | Said when |
|---|---|
| No club now, or a new club | He finished last season with another |
| A new quarterback | Last season's most-used passer is no longer on his club |
| Work at the end | His last 8 games against the ones before: a quarter and at least 2 a game |
| Average pick | Moved 12 places in 30 days (at least 14 kept, newest within 7) |
| Work left at his club | 20% of its targets or carries |
| A rookie added | At his position, round 1 or 2 |
| Games missed | 3 or more hurt |
| Age | 28 for a back, 31 for a receiver or tight end |

A rookie has his college, round and pick, and the work open at his club. The place at his
position is worked out as "Earlier seasons" does, in the scoring asked for.
