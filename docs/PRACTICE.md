# Practice drafts

`/app/practice/` runs a whole draft against computer leaguemates, on the server.

- **The league**: settings chosen on the page (8 to 16 teams, the range the pick models
  were fitted on), or a Sleeper league read by its id: its draft settings and its
  teams, with the person choosing which team is theirs. Snake drafts and auctions (a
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

Limits (`practice/drafts.py`): 60 drafts held, 2 per account (a third replaces the
oldest), ended after 3 h idle or 12 h in all; one draft's work runs under its own lock and
a run of computer picks longer than 20 s finishes on best-by-ADP. Memory only: nothing
is written, and deleting the account ends its drafts. A league's id and names never
leave the person's own draft.
