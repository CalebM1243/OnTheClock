# Practice drafts

`/app/practice/` runs a whole draft against computer leaguemates, on the server.

- **The league**: the one in "Your league" at the top of the page (the same record the
  other four Prep pages use, `ontheclock.setup.v1`; the page has no settings form of its
  own): its settings (4 to 16 teams, the lineup, bench, scoring, TE premium, snake or
  auction and its budget, and the draft spot, which can stay unknown and is then drawn at
  random), or, with a Sleeper league chosen there, that league read by its id: its draft
  settings and its teams, with the person choosing which team is theirs. "Your league's
  settings" practices with the league's numbers without its managers. Snake drafts and auctions (a
  league's own draft says which); dynasty and linear drafts are refused with a reason.
- **The computer seats** draft as the pick model expects people to: each pick is one draw
  from the simulation the availability odds come from (one run, one pick), with each
  seat's style belief updated pick by pick. With a Sleeper league, every leaguemate
  starts from the style their own past drafts show (the same starting points the live
  predictions use, exclusion list and caps included). Without one, everyone starts from
  the population.
- **The person** picks from the player list; the panel on the page is the live one on the
  draft's channel (`WS /api/v1/practice/drafts/{id}/channel`): advice, who lasts,
  opponents, and the draft report when the board is full.
- **The room's own taste** (`practice/market.py`): real rooms don't draft to the public
  ADP, so each practice draft shifts every player's ADP once, by 0.25 times the spread
  of his real picks, and the computer seats draft from that board. The person's list and
  panel still use the public table. Without the shift the model was less surprised by the
  seats than by real drafters (12 teams, 12 drafts: log-loss 3.03, top-1 0.21, against
  3.195 and 0.167 on held-out real drafts); with 0.25 it is about as surprised (3.19,
  0.18). 10 teams with 0.25: 3.36, 0.16. Knob: `PracticeLimits.room_shift`.

## The pick clock

Snake drafts against computer teams only, all of it on the page (`practice/clock.ts` holds the
rules, `use-room.ts` keeps them going, `PickClock.tsx` draws them). The setup offers Off, 30, 60,
90 or 120 seconds, a league's own time first (`pickSeconds` in the setup's two league answers), and
whether the other teams pick at once or one at a time. The choice is kept in this browser and holds
for "Draft again".

- **The server still makes every other pick at once.** One at a time is only how they are shown:
  `as-shown.ts` cuts the board, the lists, the teams and the turn off at the last pick shown, and
  puts players back in the list whose pick is still to come. The advice waits for the last one.
- **The count is an end time**, never ticks. It stops by itself when the tab is hidden, the page is
  left, the connection is lost, or nothing looked at the time for five seconds (a phone that
  slept), and then waits for "Go on".
- **Time up** (`time-out.ts`): the first player left on the person's own list, else the next by
  usual pick who fits the team. Never the panel's advice. It counts neither as "your own choice"
  nor against the advice in the report.
- **One pick, never two**: every pick carries its number. One for a turn that is over changes
  nothing (409), and the page then shows the draft as it stands, without an error.

## Entering the picks by hand

`practice/drafts.py` (`HandDraft`). The backup for a draft room the page can't read, or a draft
held in person (see [DRAFT_DAY.md](DRAFT_DAY.md)). `POST /api/v1/practice` with `mode: "byHand"`
(a snake draft here; auctions are below; the person's own `slot` is required unless a league gives
the order). There are no
computer seats: `POST .../pick` puts the player on whichever team is on the clock, and the panel
on the page is the live one, fed by the same `PracticeSource`.

- **Undo**: `POST .../undo` takes back the last pick (against
  computer teams: see "Taking a pick back" below; refused at pick 1 and
  once the draft is full). It sends `PicksInvalidated` through the source, so the hub rebuilds the
  pick model from the board; the source's `fetch_picks` follows it for a reader that joins later.
- **Start again**: the state's `entered` lists the player ids in order. The page keeps them in
  local storage with its setup; if the server no longer has the draft, "Start again from your N
  picks" posts the setup with `picks` (at most 600, all checked like single picks, all or nothing,
  before any other draft of the account is touched).
- **Safety**: every pick carries the pick number the page believes is next (undo: the last), and a
  mismatch changes nothing (409), so a lost answer or a second tab can't skip or double a pick;
  `unlisted` fills a pick with someone the list lacks (kept in `entered` as `unlisted`); a league
  whose draft order isn't set is refused by hand instead of shuffled.
- **By hand, keepers and traded picks**: read as for a practice draft (typed ones too; "Practice
  without them" does not apply). Kept players who cost a pick are on the board from the start and
  the clock skips those picks; `entered` and Undo hold only the picks the person entered. A list
  saved before this that names a kept player has him dropped on Start again.
- **Paste picks** (`practice/paste-picks.ts`, `PastePicks.tsx`): one pick a line (bare name,
  "4.07 Name, WR, DAL", "12. Name RB ATL", a team name before or after, sheet columns, "J.
  Jefferson"). The text stays in the browser: `GET /{id}/entry` gives every player (taken ones
  marked) and the open picks, and only ids are sent, to `POST /{id}/picks` (all or nothing,
  checked against the next pick). Lines with pick numbers are sorted by them and a missing number
  goes in as someone not on the list; without numbers **Newest first** turns the list round.
  Players already on the board are skipped. One press takes the paste back (`undo` with `count`),
  except once it has filled the board. What ESPN's or Sleeper's pages put on the clipboard is not
  known to us: no real room's copy was tried.
- **Kept players and traded picks** (`practice/kept.py`, `read_sleeper_league`,
  `espn_practice_context`): a computer snake draft of a league keeps them while the draft is
  still to be held. Sleeper's kept players are each team's list plus the keeper picks already on
  the draft's board (which give the round). A kept player with a round is on the board on that
  pick from the start; one without is on the team and costs no pick. The computer seats skip
  those picks, count him on the team and can't take him; Undo and "Try it differently" keep
  them. The setup lists a Sleeper league's kept players (`GET /practice/leagues/{id}`,
  `practice/Kept.tsx`), and "Practice without them" (`withoutKept`) leaves them in the draft.
  ESPN's kept players are those its league page lists on the draft board as kept
  (`GET /practice/espn-leagues` lists them), matched to Sleeper's players by ESPN id. How ESPN
  lists them before a real keeper draft is unverified. Players can be typed in over the league's list (`kept`: player, team, round; a team of
  `null` leaves a listed player in the draft), up to 6 a team. A wrong entry (unknown player,
  twice, no such team or round, no pick left in the round) starts nothing and says which. The
  typed list stays in this browser for that league and is cleared on sign-out.
- **Your own, from the Keepers page** (`site/keepers-mine.ts`). A snake comparison there saves
  the advised players and their rounds for the league, in this browser. The setup of a keeper
  league fills them in as your own, once for each new advice, so one removed stays out. It
  fills nothing where the league already lists your kept players.
- **What a league practice leaves out**: ESPN keepers its board doesn't list, and in an auction or after the league's
  draft was held, any keepers; the draft's notes say so. A league auction with less than $1 a
  roster spot is refused when practice starts (422).
- **Registry**: a practice draft never ends a by-hand draft of the same account (it is refused
  with a 409 and a message if only by-hand drafts are left to make room, and the page offers to end
  them after asking: `DELETE .../by-hand` ends the account's by-hand drafts, 200 `{ended: n}`); a finished by-hand draft makes room like a practice draft; a new by-hand draft ends the oldest
  practice draft first, then the oldest by-hand one.
- **Same advice**: with the same board, a by-hand draft's advice is equal to a practice draft's,
  and after pick, undo, other pick equal to a draft that never had the first pick
  (`tests/unit/test_practice_by_hand.py`; the odds' seed is pinned there, since it includes the
  draft's id and the board's version). The page is checked in a browser at 1280 px (typing and
  Enter only, 60 picks) and 390 px (touch) in `clients/tests/e2e/practice-hand.e2e.mjs`.
- **Go on from a followed draft**: `POST /api/v1/practice/from-draft` with `{draftId, slot}` (a
  Sleeper draft id or an ESPN feed id, and the person's board column) copies the board the server
  already follows into a new by-hand draft: settings, teams, order, traded picks, scoring and every
  pick so far, in one request. A pick the list doesn't have goes in as someone not on the list.
  Same ownership as the live channel: another account's feed, or a draft the server isn't
  following, is a 404 (the same answer); an order not set, a snake
  board with a missing pick, or a draft that is over is a 422. An auction goes on as an auction by
  hand: every sale with its team and price, kept players as the league has them (they can't be
  changed or undone), and the same advice as the followed draft. The followed draft keeps running
  (`PracticeDrafts.from_board`, `tests/unit/test_practice_from_board.py`). The panel offers it as
  **Go on by hand** on the phone page and in the extension once the board has been behind for 20
  seconds (`useBehindFor` in `ui/LivePanel.tsx`): it opens `/app/practice/?from=<draft>&slot=<n>`
  in a new tab, which makes the request and takes the ask out of the address. Nothing is kept in
  the browser for that draft, so after a server restart press the button again. The browser test is
  `clients/tests/e2e/by-hand-carry.e2e.mjs`.
- Not covered in a snake draft: changing a pick in the middle (undo back to it), joining the
  hand-entered picks back into the live draft.

## An auction by hand

`practice/drafts.py` (`HandAuction`), `clients/src/practice/HandSales.tsx`. The same `mode:
"byHand"` with an auction. No bidding is simulated: the person types who is up (`POST
.../block`, so the panel says what he is worth and the most to pay), then who won him and for
how much (`POST .../sale {playerId, slot, price, saleNo}`). Enter moves from box to box, a team
can be tapped, and every team's money and most it can bid stay on the page. Nobody says who
nominated.

- **Same advice** as a practice auction after the same sales
  (`tests/unit/test_practice_hand_auction.py`).
- **A price a team can't pay** is refused (409) with what it can pay; $1 is kept for each other
  open spot.
- **Fixing**: `saleNo` is the next number for a new sale; an earlier one corrects that sale where
  it stands. **Undo** takes the last sale back. Neither works once every spot is sold.
- **Start again**: the browser keeps the sales, and "Start again from your N sales" posts the
  setup with `sales` (all or nothing).
- Not covered: reading kept players into an auction started by hand from a league (a followed
  auction carries them), and the bidding in progress when you go on.

## ESPN leagues

`practice/espn.py`. A private ESPN league can only be read with its member's own login,
which only their browser has. So the extension, on any ESPN league page, also sends
`POST /api/v1/espn/leagues/{id}/practice`: the cut-down league JSON a live ESPN draft
sends (settings and teams, no account ids or owner keys) and which team is the
person's. The server keeps it in memory per account for two weeks (10 leagues per
account); `GET /api/v1/practice/espn-leagues` lists them on the page's "My ESPN league"
mode, and a draft started with `espnLeague` takes the league's draft type, teams,
roster, scoring, draft order (random where none is set yet; an offline draft practices
as a snake) and team names. It is then held like a chosen-settings draft (Sleeper's
players, no league to read past drafts from). The computer teams start from their own past
seasons when the extension has sent the league for Scouting: the report also works out each
team's starting style (`scouting/styles.py`: numbers per team id, with the pick model's mark),
kept beside the report and in its saved copy. Without them, or after a new pick model, they
pick like average managers and the note says to open the league on ESPN. "Your first rounds" plays against the same styles. Deleting the account forgets
its leagues. The extension must be rebuilt for the new message.

**Over the winter (#3044).** Once a season is over the server makes one small copy of the
league from the reads it already has (`practice/last_season.py`, `api/last_season.py`): the
settings, the teams' names, the draft, the final places and each team's last roster, kept
sealed for 400 days. When the practice read has run out, a practice draft, "Your first rounds"
and Scouting use that copy and say its date. `GET /api/v1/practice/last-season` lists such
leagues (`lastSeason: true`); `/practice/espn-leagues` leaves them out, so no other page takes
last year's league for this year's. The draft order is not carried over. The teams' starting
styles are worked out from that one draft, with the pick model of the day, so a new model
never leaves them out. The server does it in the background after a start and within ten minutes
of a new model, one league at a time and none while a live draft is followed; a page that asks
before that works them out itself. A copy made only from the season-history read has no
auction budget (ESPN's usual 200 is used), position limits or pick timer. The league's new season,
once opened on ESPN, takes over by itself. A team whose owner changed starts as average.

**One league on every page (#993).** The same read also gives the prep pages their league.
`GET /api/v1/practice/espn-leagues` carries, besides the name and teams, the person's
real first-round draft spot (`draftSlot`: `null` until ESPN has set a whole order, and
always `null` for an auction, never the practice draft's random one), the scoring
(`ppr`, `half` or `std`, only when the league scores exactly that per reception; else
`null`: "check this"), the tight end bonus, passing touchdown (4 or 6), the lineup and
bench in the cheat sheet's slots, an auction's budget, when ESPN says the draft starts
(`draftDate`, epoch milliseconds, `null` when none is set) and how long ago the extension
sent the league (`readAgeSeconds`) and whether ESPN says the draft has started (`drafted`; all three feed the Prep board's "Get ready" list, #998)
(`practice/espn.py:espn_facts`,
which maps the league with the same code a practice draft uses). "Your league"
(`clients/src/site/espn-known.ts`) merges this with the waivers read
(`GET /api/v1/espn/leagues`) by league id and fills the setup from it, so Board, Cheat
sheet, Keepers, Scouting and the practice draft show one spot, size and scoring.

## Auctions

`practice/auction.py`. The player pool and its draft positions come from the pick models'
ADP table for the same league as a snake draft; the pick model itself is not used (it
doesn't predict auctions).

- **The room** bids like the sanity check's simulated auctions (`sanity/auction.py`): a
  seat values the player up at the room's price (the live advice's price model, over the
  room's own shifted board) times a heat the whole room shares this draft and a factor of
  its own, and bids only on a player its roster has a use for. A seat puts up the best
  player on the room's board that fits its roster.
- **The person** is asked at every sale: on their turn, whom to put up and the most
  they'll pay (they open at $1); otherwise their most for the player the room put up (0
  passes). Every bid is a most-to-pay: the highest wins at $1 over the next (as an open
  auction stops there), ties go to the nominator, then in seat order. The room's bids
  are never shown. While the person chooses, the player is on the block on the draft's
  channel, so the panel's auction card shows his worth and the most to bid.
- **Fitted to real prices.** Paid over what the price model said (on the public board, at
  the moment of sale, players it priced at $10 or more): 25 practice auctions of 12 teams
  give 0.62 / 1.04 / 1.77 at the 5th / 50th / 95th percentiles, against 0.63 and 1.79 at
  the 5th and 95th over 2,724 real Sleeper rooms (the room-heat check of PR 161: rooms on the whole pay a little
  over the model, median room heat 1.15). Grid tried: seat spread 0.3 / 0.45 / 0.6, room
  heat 0.15 / 0.25, centre -0.35 / -0.25 / -0.15; chosen 0.45, 0.25, -0.30
  (`VALUE_SPREAD`, `HEAT_SPREAD`, `VALUE_SHIFT`). Without the room's shifted board the
  spread is a little narrower (0.66 / 1.02 / 1.68).

Routes: `POST /api/v1/practice/{id}/nominate {playerId, maxBid}` and
`POST /api/v1/practice/{id}/bid {maxBid}`; the state's `auction` holds the money, the
phase (`nominate` / `bid` / none), the player up and the last sale.

On the page: a bid or the live channel finding no such draft (a server restart) shows the
"ended" card below, not the bid form and the panel's Sleeper/ESPN hint. "New draft" in the
middle of an auction asks first ("Leave this auction? Your N players and $X left are
lost"); a snake draft or a finished auction goes straight on. "0" typed in the bid box is
refused like any other number that can't be a bid (the Pass button is the pass). A player the
pick models' table lists with no fantasy position (a two-way player Sleeper calls a
defensive back) gets the position the projections read for him, when they name him.

Limits (`practice/drafts.py`): 60 drafts held, 2 per account (a third replaces the
oldest), ended after 3 h idle or 12 h in all; one draft's work runs under its own lock and
a run of computer picks longer than 20 s finishes on best-by-ADP. Memory only: nothing
is written, and deleting the account ends its drafts. A league's id and names never
leave the person's own draft.

A restart ends every practice draft, so an automatic deploy waits for them: `/healthz`
`liveDrafts` counts a draft used in the last 10 minutes (30 for a by-hand board), not
one left open (`PracticeLimits.active_seconds`, `by_hand_active_seconds`).

## Opening on a league

- `/app/practice/?league=<sleeper id>` practices in that Sleeper league for this visit (what
  "Your league" holds is not changed) and reads its teams.
- `/app/practice/?espn=<digits>` practices in that ESPN league (the League page's "Practice in
  this league" card sends it). If the league isn't among `GET /practice/espn-leagues` the page
  says to open it on ESPN on the computer once and starts nothing. Anything that isn't digits is
  ignored.
- With neither in the address, a Sleeper or ESPN league in "Your league" is the one practiced in.
  An ESPN league the extension has not sent is not swapped for another: the page says so and
  practices with that league's settings as "Your league" holds them. Until the list of ESPN
  leagues is read, Start waits.
- A league in the address is for that visit and can be left: "Your league's settings" practices with
  the bar's numbers instead (an unsent ESPN league or an unreadable Sleeper one never blocks the
  page), and choosing another league in the bar replaces the address's.
- The practice route takes the league's own lineup and bench slot by slot (`slots`, the names
  "Your league" uses) and its passing touchdown value (`passTd`, 4 or 6). Limits
  (`PracticeSettings`; `clients/src/practice/fit.ts`, kept equal by a test): 1 to 20 starting
  slots, at most 10 of one, a bench up to 20, 36 starting and bench slots together, a budget
  from $50 to $1000 and a TE premium up to 2. "Your league" can hold more, so the settings are
  brought inside those limits and a line says so. The budget is sent for an auction only.
  Without `slots` the route starts the usual lineup built from `lineup`, `flex`, `bench` and
  `kicker`.
- By hand ("I enter every pick") needs the draft spot, a fact about the real room. The same buttons
  ask for it, without "Random spot"; Start waits and says "Choose your draft spot" until one is
  chosen, and the choice is saved in "Your league". In a league its own draft order names the spot:
  that one is shown as chosen and the others can't be pressed (#3096).
- **The draft spot above Start** (`practice/Spot.tsx`, #1370) is for this draft only: it opens on the
  spot in "Your league" and, against computer teams, never changes it. With none saved it is
  "Random spot", or in a league's own snake draft the league's spot (no random one there). It is
  not there in an auction or for a Sleeper league only the address names (the page doesn't know whether that one is an auction).
  On a computer the drawn board shows the chosen spot, and a click on a column chooses it. The
  choice survives the trip to sign in (`kept-settings.ts`).

## Starting in a later round

Under the Start button (which stays on a phone's first screen), **Start in round** offers 1, 4, 7 and 10, up to the draft's own rounds
(snake and linear drafts against computer teams; `practice/start-round.tsx`). The server picks
the rounds before (`FirstRounds.fill`, `practice/many.py`): the computer teams as always, the
person's seat by the advice's first choice, or in a league by **My plan** (its first player of
that round still there, else the advice). It runs on the one low-priority thread the first-rounds
runs use, so a live draft goes first; past the draft's time limit the rest take the best player
left. The page asks `GET /api/v1/practice/filling` for the round it is in. None of those picks
can be taken back or gone back to. A draft started later is compared only with drafts from the
same round, and is left out of the habits.

## The end of a draft, and the next one

- **The card at the end** (`practice/Finished.tsx`): the grade, the place in the power ranking and
  the playoff odds from the report, against the person's other drafts of the same kind (the same
  league, or the same settings: `kindOf` in `practice/past-list.ts`; the draft spot doesn't count), and
  **Draft again** with the same settings from the same spot, another one, or a random one. In a
  league's snake draft, "no spot asked" is the league's own order; another spot swaps the
  person with the team that has it, for this practice only (a note says so, and nothing is
  written to the league). A spot the league doesn't have is refused (422), and so is one with
  a draft entered by hand. Auctions have no spots (by hand the number only says which team is yours).
- **Past drafts** (`practice/past-list.ts`, `practice/Past.tsx`): the last 30 finished drafts are kept
  in this browser only (`ontheclock.practice.past.v1`) and listed under the Start button. What the
  draft on the screen was started with is in `ontheclock.practice.last.v1`, so Draft again also
  works after a reload. Signing out clears both; the server stores nothing.
- **Draft board** (`practice/DraftBoard.tsx`): teams across, rounds down (in an auction, each
  team's players in the order bought). It is drawn from the board the live channel already sends.
- **Taking a pick back** (`PracticeDraft.undo`, the Undo button by "New draft"): in a snake draft
  against computer teams, `POST .../undo` takes the person's own last pick back with every pick
  made after it, up to 20 times a draft. The draft keeps the pick model's state from just before
  each of the person's picks, so nothing is worked out again and the room keeps its taste; the
  other teams then draw afresh and may pick differently, and the page says so. Not in an auction,
  and not once the draft is over.
- **Try it differently** (`practice/TryDifferently.tsx`, `PracticeDrafts.again`): on the end card
  of a snake draft against computer teams, the person's picks; a tap calls
  `POST .../again {pickNo}`, which makes a new draft with the same league, the picks before that
  one as they were, the same room taste (the state kept for Undo) and the person on the clock.
  The finished draft stays, and it is never the one that makes room for the new one. The other
  teams draw afresh, and the page says so. At the end the card sets the new draft beside the old
  one (grade, place, the players that differ), and the list of past drafts says "from round 4".
  A draft the server no longer has (a restart, or its age) can't be gone back into.
- **Finish for me** (`practice/Autopilot.tsx`): the page presses the panel's own first choice on
  every turn (in an auction: bids what the panel says, or passes), one call at a time and at most
  one every 0.4 s, which keeps an auction of 180 sales under the server's 240 requests a minute;
  the list of players isn't read again while it runs. It stops on Stop, on any refusal, and after
  30 s without advice. The number of players it took is kept with the draft and shown.
- **The auction on the page**: the bid sits under the advice (`Bidding`,
  `practice/Auction.tsx`); when the advice is to let him go, Pass is the amber button. The end
  card says where the money went, by position (`Spent`, `practice/Finished.tsx`).
- **Skip ahead** (the same file, auctions, while a player is up): the page passes on this player and
  on the ones after him, and stops at the first one within reach, meaning the most to bid on him
  is at least his likely price, or when it is the person's turn to put a player up. It never bids.
  Having a number to bid is no reason to stop: the panel names one for most players (about 145 of
  180 sales in two measured auctions), nearly always under the likely price. A player with no
  likely price is worth a look, so it stops there too.
- **Hide advice** (`practice/alone.ts`, `practice/Covered.tsx`, snake drafts): the panel keeps
  running, the page covers it and takes the advised player's button away. Each pick made that way
  is kept beside the panel's first choice for that turn, in the browser with the draft, and the
  end card says "you and the advice agreed on N of M picks" with the picks that
  differed; Past drafts gives the count. Picks by "Finish for me" don't count. The choice to hide holds for the next draft.
- **One-tap bid**: with nothing typed, the Bid button bids the panel's number and says it
  ("Bid up to $45": a ceiling, he goes for $1 over the next team's most). With no number, or a player to let go, it asks for one as before.

## When a draft has ended, and where a new one opens

- A practice draft the server no longer has (a restart, three idle hours, the same account
  starting others elsewhere) answers 404. The page then shows one card, "This practice draft has
  ended", with one "Start a new one" button that starts with the same settings (the settings
  screen when the page never had them, after a reload). No clock line, Draft buttons or report
  line stay.
- A new draft opens at the top of the page, once per draft and never on a pick, so the panel's
  best pick is on the first screen of a phone (browser test `practice-top.e2e.mjs`).

## Trying a draft without an account

A stranger will be able to make four picks before signing up (issues #1184 to #1188).
The server does not work anything out for them: it plays every path once, in quiet time,
and saves the answers, the "pack" (`backend/src/ontheclock/trydraft/`). 12 teams, PPR,
one QB and one flex, spot 6, four choices a turn (our first three and the best player
left by ADP), so 85 boards and 256 endings. After the fourth pick the other rounds are
filled by ADP and the finished team gets the ordinary draft report.

A pack holds only names, positions, NFL teams and our own worked-out numbers: no
projections, ADP, injury status, research findings or news (`trydraft/pack.py` lists
every field). Expert ranks and live news are never asked. It is made once a day from
1 July to 15 September and once a week otherwise, and when the season or the pick
models change; only while no draft is in use, at about half a CPU. A try that fails or
takes over three hours keeps the last pack and waits a day. `ONTHECLOCK_TRY_DRAFT_PACK=true`
turns the making on, and `/healthz` says when the pack was made (`tryDraftPack`).

A pack takes from half an hour to a few hours, and every deploy restarts the server, so
what is made so far is saved each minute (`trydraft-part.json.gz` beside the pack) and the
server goes on from it after a restart, for a day, with the same seed. Every replay checks
that the room still stands where each kept board was made; if it does not (new code or new
numbers changed how the computer teams pick), the part is dropped and the pack begun again
at the next look. The part is never sent to anyone and is removed when the pack is made.

The page is `/app/try/` (`clients/src/try/`). Its place is in the address
(`?d=<pack>.<path>`), so reload and Back work, and it stores nothing in the browser. It
says the reasons with the live panel's own words (`reasonsFor`). It fills stand-ins for
projected points, which a pack leaves out and the page never shows.

After signing in, the Practice page (`?try=<pack>.<path>`) offers to go on with the same
draft. `POST /api/v1/practice/from-try` takes `{pack, path}` only: the picks and the room's
seed come from the server's own pack, placed one by one on an empty board, so the room is
the one that was tried. It counts as one of the account's practice drafts, answers 404
with `try_draft` off and 410 when the pack is gone or a player on it can't be taken.

## Your first six rounds, many times

`POST /api/v1/practice/first-rounds` takes the same settings as a new practice draft and
plays the first six rounds 40 times (`ontheclock/practice/many.py`). The computer seats
draft as they do in practice, and your seat takes the first advice each time, without the
whole-draft planner. It answers only your picks in each run, with your own kept player in the
round he costs. Nothing is kept as a draft.

- The first ask starts the work and answers `working` with how many runs are done. Ask
  again every second and a half for the first half minute, then less often. Once 5 runs are in, each answer carries all of them so
  far, and the card shows them, says how many are in, and sharpens as more finish.
- A live draft goes first. One run plays at a time for the whole server, on one thread at
  the lowest priority with a pause after each draft, and none while a live draft is
  followed. A run that was interrupted is played again, the same.
- The seeds come from the settings, the season and the day, so the numbers hold for a day.
  Results are in memory: a restart plays them again and gets the same ones, as long as the
  projections have not changed.
- `DELETE /api/v1/practice/first-rounds` stops your own: the pick being worked out is
  finished, the rest is dropped.
- On one processor with the real pick model 40 runs took 223 s (29 Dec 2026). A followed
  live draft held them still, and they carried on once it was left.
- One draft of yours is played out at a time; other settings get a 429 until it is done. So
  does anyone past twelve people waiting.
- Snake and linear drafts only. Without a league it needs your draft spot.

In the app this is the card "Your first six rounds" on the League page before a draft
(`clients/src/league/FirstRounds.tsx`), for redraft snake and linear drafts on Sleeper and
ESPN. It asks only after "Play it out" is pressed, and stops asking after five minutes.
The page counts the three players most often taken in each round, and pressing one narrows
the later rounds to the drafts with him.

### Ways to start, compared

`POST /api/v1/practice/starts` takes `{settings, player, after}` and answers what opening
with a running back, a receiver, a tight end or a quarterback comes to from your spot
(`ontheclock/practice/starts.py`), in the same line as the first rounds: one at a time, after
a live draft, stopped by the same `DELETE`, the same numbers all day.

- The picks before yours are drawn as in practice, 24 times. From each of those beginnings the
  whole-draft planner's own playthrough finishes the draft 16 times for every opening, against
  the same other teams and the same drawn weeks. An opening takes the best player of its
  position still there.
- `player` adds one player as a fifth opening. He is compared only over the beginnings he was
  still there in, and `there` says how many. `after` fixes the first pick (a position, or
  `player`) and compares the second.
- `behind` is season points behind the best opening. Asked with six seeds, the gap between two
  level openings moved by about 4 points (one standard deviation, spot 5 of 12, 30 Dec 2026),
  so the page calls anything under 10 "About the same".
- About 20 s on a four-processor machine with the real pick model.
- One-year snake drafts without kept players only: the planner was tested on nothing else. The
  page shows the choice only for those.

## The Monday mock

`PUT /api/v1/practice/monday` switches it on for one league (`platform`, `league`, and the
person's `team` or chosen `slot`), at most two an account, signed in only. From then on
the server plays that league's whole draft once a week, from Monday 5 AM Eastern
(`ontheclock/practice/monday.py`). `GET` answers a week's draft, what changed since the
one before, and the weeks kept; `player=` adds where one player went each week. `DELETE`
switches it off and deletes everything of it.

- **The same luck every week.** Every random number belongs to the season, the league, the
  seat, the round and the player (`practice/luck.py`), never to the date or to the order
  of the list. An equal list gives an equal draft, pick for pick, and a player who moves
  in round 9 changes nothing before round 7.
- **What changed** is worked out on the server: the players whose place on the list moved
  two places or more, the biggest moves first, and each of the person's picks that is
  another player now with the move behind it.
- A new pick model, a new team in the league or another number of teams or rounds would
  look like news. So last week's list is drafted again with today's setup first, and the
  comparison is made with that (`replayed`).
- The draft order is the league's own once it is set, else last season's, else the spot
  the person chose, else a drawn one. The answer says which (`order`).
- The drafts use the queue of "Your first six rounds": one at a time, after anything a
  person is waiting for, and none while a live draft is followed. The server looks every
  ten minutes, so a missed Monday is played once, later. One that fails is tried again
  after an hour.
- One whole draft of 12 teams and 15 rounds takes 18 to 22 seconds of one processor (29
  Dec 2026). With more than 60 leagues the drafts stop after ten rounds.
- When the league's real draft is over, no more are played and the last one stays.
- Snake and linear redraft leagues only. An ESPN league is read from the account's own
  copy, last season's over the winter.

The page is `/app/monday/` (`clients/src/monday/`): the person's team by round with last
week's name struck through where it changed, who moved, the whole board, the weeks kept, and
one player's pick week by week. It asks again with growing pauses while a draft is played,
and stops after ten minutes.

## Draft a past year

`/app/past-year/` (`clients/src/past-year/`, `backend/src/ontheclock/past_year/`): a year from
2015 to 2025 drafted against computer teams, then its season week by week. It is a game: no
advice reads it, and it says nothing about our advice.

- **The year** (`data.py`): average picks and their spread from Fantasy Football Calculator, and
  every week's stats from nflverse, joined by name and position. Read when a year is first asked
  for (about ten seconds) and kept beside the accounts file; it is not in the repository. A year
  with more than ten names without a game, or too few for twelve teams, isn't opened.
  `python -m ontheclock.past_year.data` reads and prints them all.
- **The draft** (`play.py`, `rules.ts`): the seed shuffles the average picks once, each player by
  his own spread, and every computer team takes the first one it still has a spot for. The page
  plays the draft and the server plays it again; `past-year-draft.json` holds the two together.
- **Lineups** are set for all teams by points a game so far, or by what the average pick promised
  until a player has three games. Nobody starts on a bye. A player without a line in the weekly
  file counts as known to be out only if he missed the game before as well, so the first game he
  misses can count as 0.
- **No hint before the end:** the board's answer holds no points, and for "Surprise me" no year.
