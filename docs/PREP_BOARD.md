# Prep board

The pre-draft page at `/app/board/` (`clients/src/board/`, `backend/src/ontheclock/board/`,
route `api/board.py`). It answers "who do I want, and when?" before the draft starts.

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
* **Sleepers and overvalued.** `gap = ADP - value rank` on Sleeper's draft list for the
  format (`LIST_FIELDS`). A label needs a gap of at least 10 picks *and* at least 20% of
  the ADP, so 10 picks counts at pick 30 but not at pick 120.
* **ADP movers.** The server keeps one dated copy of the list a day (top 400 of each ADP
  field, 45 days, `adp_history.json` beside the accounts file). A background job
  (`board/snapshots.py`) checks once an hour and keeps today's copy from the projections
  advice already holds, so no page visit is needed and no extra Sleeper reads are made;
  serving a board also keeps one. The board compares the newest copy with the one about a week older. Public data,
  nothing about any account. Empty until there are two days.
* **My notes.** A tag (Target, Avoid, My sleeper, Watch) and a line of text per player,
  per account (`notes.sqlite3`, sealed with the data key when set, at most 400 players,
  500 characters). Deleted with the account (`board-notes` holder). The live panel
  (extension and phone page) reads them once when a draft opens and shows the tag next
  to the player.
  The practice page and the printed cheat sheet read them the same way: the sheet marks a
  target with a star and a player to avoid with a cross (readable in black and white, with a
  one-line key, and in the pick table too), and adds a line "Your targets who are out"
  when a target is listed IR, out or PUP. The board adds one line above the tiers and at the
  top of My notes when a target is listed out ("1 of your 6 targets is out: Name (IR)").
  Questionable and doubtful don't count, and an injured player who isn't a target causes no
  notice. Tags are only shown: they never change the advice, values or order, a failed read
  leaves every page as it was, and tags are matched by `sleeper:<id>` or the bare id.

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
