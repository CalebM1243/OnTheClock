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

## Entering the picks by hand

`practice/drafts.py` (`HandDraft`). The backup for a draft room the page can't read, or a draft
held in person (see [DRAFT_DAY.md](DRAFT_DAY.md)). `POST /api/v1/practice` with `mode: "byHand"`
(snake only; the person's own `slot` is required unless a league gives the order). There are no
computer seats: `POST .../pick` puts the player on whichever team is on the clock, and the panel
on the page is the live one, fed by the same `PracticeSource`.

- **Undo**: `POST .../undo` takes back the last pick (by-hand drafts only; refused at pick 1 and
  once the draft is full). It sends `PicksInvalidated` through the source, so the hub rebuilds the
  pick model from the board; the source's `fetch_picks` follows it for a reader that joins later.
- **Start again**: the state's `entered` lists the player ids in order. The page keeps them in
  local storage with its setup; if the server no longer has the draft, "Start again from your N
  picks" posts the setup with `picks` (at most 600, all checked like single picks, all or nothing,
  before any other draft of the account is touched).
- **Safety**: every pick carries the pick number the page believes is next (undo: the last), and a
  mismatch changes nothing (409), so a lost answer or a second tab can't skip or double a pick;
  `unlisted` fills a pick with someone the list lacks (kept in `entered` as `unlisted`); a league
  whose draft order isn't set is refused by hand instead of shuffled; traded picks and keepers
  aren't read (said in the draft's notes).
- **Registry**: a practice draft never ends a by-hand draft of the same account (it is refused
  with a message if only by-hand drafts are left to make room); a finished by-hand draft makes room like a practice draft; a new by-hand draft ends the oldest
  practice draft first, then the oldest by-hand one.
- **Same advice**: with the same board, a by-hand draft's advice is equal to a practice draft's,
  and after pick, undo, other pick equal to a draft that never had the first pick
  (`tests/unit/test_practice_by_hand.py`; the odds' seed is pinned there, since it includes the
  draft's id and the board's version). The page is checked in a browser at 1280 px (typing and
  Enter only, 60 picks) and 390 px (touch) in `clients/tests/e2e/practice-hand.e2e.mjs`.
- Not covered: auctions, keepers, changing a pick in the middle (undo back to it), switching a
  live draft over by itself.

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
players, no league to read past drafts from), so every computer seat starts from the
average drafter: past ESPN seasons are not used here yet. Deleting the account forgets
its leagues. The extension must be rebuilt for the new message.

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
- The practice route takes a bench up to 20, up to 3 flex spots, a budget from $50 to $1000 and
  a TE premium up to 2 (`PracticeSettings`; `clients/src/practice/fit.ts`, kept equal by a test).
  "Your league" can hold more, so the settings are brought inside those limits and a line says
  so. The budget is sent for an auction only. The route always starts 2 RB, 2 WR, 1 TE and
  1 DEF and counts 4-point passing touchdowns; a line says so when the league differs.
- By hand ("I enter every pick") needs the draft spot: with it unknown the page says to set it in
  "Your league", since by hand it is a fact about the real room.
