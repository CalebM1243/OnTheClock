# ESPN's own ranking as an ESPN room's list

An ESPN draft room lists players in ESPN's order, and its autodraft takes the best of
them that fits the team. Until now an ESPN draft had no room list: its predictions used
only the models' ADP table (Sleeper drafts). The extension now reads ESPN's public
draft rankings when it starts a feed and sends each player's ranks with the player
list; the server keeps the ranking for the league's kind and hands it to the
predictions as the room's list (`adapters/espn/rankings.py`, `sessions/room_list.py`
`EspnRoomList`), the same way Sleeper's list is used.

If the ranking or ESPN's player list can't be read (or comes back empty), the
extension starts the feed without it, says so in the panel, and keeps asking: after
10, 20 and 40 s, then every 60 s, 20 times in all. When one arrives it starts the feed
again with it, but not within 5 s of the person's own turn starting
(`clients/src/extension/espn-capture.ts`).

## The source

`https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/<season>/segments/0/leaguedefaults/3?view=kona_player_info`
with `X-Fantasy-Filter: {"players": {"limit": 500, "sortDraftRanks": {..., "value":
"PPR"}, "filterStatsForSourceIds": {"value": [99]}}}`. Read on 12 December 2026:

- it needs no login (200 signed out);
- each player has `draftRanksByRankType` with `STANDARD`, `PPR`, `SUPERFLEX` (and
  `ELIMINATION`) ranks and auction values;
- `ownership.averageDraftPosition` is 170 for everyone in December (ESPN's ADP resets
  between seasons), so ADP is not used;
- the next season's endpoint (2027) answered 404 in December: a December mock reads
  the season being played, as the room does;
- without the stats filter the answer is about 25 MB for 1,000 players; with it, about
  4 MB for 500.

Which ranking a league gets (`rank_type`): `SUPERFLEX` if it can start two
quarterbacks, `PPR` if a reception pays half a point or more, else `STANDARD`. ESPN has
no half-PPR ranking; which one a half-PPR room shows is unverified.

## Measured

The recorded ESPN mock (12-team PPR, `backend/tests/fixtures/espn/mock-12-team-ppr-2026-12.json`,
drafted on 12 December 2026) against ESPN's PPR ranking read the same day (191 of 192
drafted players are in its top 254). Scratch scripts and the ranks are in project files
`espn-rankings/`.

How often the player taken was the first one left on each order:

| Order                                        | Best left taken | In the best 3 left | In the best 10 left | Mean place |
| -------------------------------------------- | --------------- | ------------------ | ------------------- | ---------- |
| ESPN's PPR ranking                           | **36.5%**       | **63.0%**          | **82.3%**           | 6.8        |
| Sleeper's PPR ADP (what the models stand in) | 9.9%            | 30.7%              | 56.2%               | 17.0       |

Through the pick model (`models-train2025`, the 2026 PPR table, every pick predicted
with the posterior so far; log-loss change per pick on the 188 picks every variant
knows, 95% bootstrap over picks; availability Brier on the next 60 players at 15
points, 11 picks ahead):

| Variant                                                                                      | Top-1     | Top-5     | Log-loss change             | Availability Brier |
| -------------------------------------------------------------------------------------------- | --------- | --------- | --------------------------- | ------------------ |
| No list (before)                                                                             | 15.6%     | 46.4%     |                             | 0.101              |
| ESPN's ranking as the room's list, autopick style only                                       | 24.5%     | 62.0%     | -0.649 [-0.867, -0.437]     | 0.069              |
| **The same, and the table refreshed half way (what a draft of the table's own season gets)** | **23.4%** | **67.7%** | **-0.670 [-0.847, -0.504]** | **0.068**          |
| **The same, refreshed all the way (what a 2027 draft on the 2026 table gets)**               | **32.3%** | **73.4%** | **-0.822 [-1.022, -0.621]** | **0.066**          |

The list is a `RoomList` (players named), so ESPN drafts get the table refresh and the
rookie fill of `prediction.adp.fill_from_list` as Sleeper drafts do; the last two rows
are what the server does (`LivePredictor.table_for` picks the share by season).

Caveats: one draft, mostly computer teams (who draft from ESPN's list), so the gain in
a league of people is likely smaller; the interval is over picks, not drafts.
`fill_from_list` reads places up to 240 (`FILL_MAX_PLACE`, where Sleeper's list turns
into filler); ESPN's ranking is ordered to about 1,000, so for boards past 240 picks
that cap is worth revisiting.
