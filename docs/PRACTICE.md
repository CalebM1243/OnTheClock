# Practice drafts

`/app/practice/` runs a whole draft against computer leaguemates, on the server.

- **The league**: settings chosen on the page (8 to 16 teams, the range the pick models
  were fitted on), or a Sleeper league read by its id: its draft settings and its
  teams, with the person choosing which team is theirs. Snake only for now; dynasty and
  auction leagues are refused with a reason.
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

Limits (`practice/drafts.py`): 60 drafts held, 2 per account (a third replaces the
oldest), ended after 3 h idle or 12 h in all; one draft's work runs under its own lock and
a run of computer picks longer than 20 s finishes on best-by-ADP. Memory only: nothing
is written, and deleting the account ends its drafts. A league's id and names never
leave the person's own draft.
