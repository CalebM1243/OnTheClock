# ESPN test data

## `mock-12-team-ppr-2026-12.json`

A real ESPN draft room, recorded on 12 December 2026 in a public 12-team PPR snake mock
(16 rounds) with the extension loaded: the lines the extension forwarded after the tab
was reloaded at pick 57, to the end of the draft, and the picks the room's `INIT` listed
on that reload. `tests/unit/test_espn_recorded_mock.py` replays it.

What it holds and what it doesn't:

- only the lines the extension forwards (`SELECTED`, `SELECTING`, `CLOCK`, `STATE`,
  `AUTODRAFT`, `INIT`); the extension had already cut the account id (SWID) from the
  user's own `SELECTED` lines, and `TOKEN`, `JOINED` and `LEFT` never leave the page;
- the `INIT`'s picks as numbers, not its bytes: the tests encode them back in the
  layout the room used (see `frames.decode_init`);
- the mock room's league id is replaced by `424242` (ESPN deleted that league when the
  draft ended).

## `replay/`

What `tests/unit/test_replay_real_espn_mock.py` needs to replay the recorded mock
through the whole server, and `test_replay_espn_keeper_superflex.py` to draft a made-up
superflex keeper league around the same players, as slices of three public lists read
on 12 December 2026:

- `espn_players.json`: ESPN's player list (`players_wl`, the one the extension sends
  with the league): id, name, position id and team id of the 192 drafted players and
  of anyone in Sleeper's top 330 by PPR ADP or top 200 by superflex ADP;
- `sleeper_players.json`: Sleeper's `/players/nfl` entries for those players (id, name,
  position, team, `espn_id`) and for every namesake, so that matching by name is no
  surer than against the whole list;
- `projections_2026.json`: Sleeper's 2026 season projections for the same players and
  every defense, cut to the stats ESPN's standard scoring pays for, `pts_std` and the
  ADP lists `adp_ppr`, `adp_half_ppr` and `adp_2qb`.

Against these slices every ESPN id matches the same Sleeper player as against the whole
lists (checked when they were cut). Sleeper's own `espn_id` covers only 56 of the 180
drafted players who are not defenses; the rest match by name and position, and one
(Travis Hunter: a WR at ESPN, a CB at Sleeper) does not match at all.

## Everything else

The other ESPN tests build their leagues and players in code (`tests/espn_helpers.py`),
following ESPN's read API (`mSettings`, `mTeam`, `mDraftDetail`, `players_wl`). The
same mock confirmed those shapes: the league read with the page's login (CORS with
credentials works from the room's page), teams named by `name` (no `location` /
`nickname`), and `players_wl` with `X-Fantasy-Filter: {"filterActive":{"value":true}}`
returning about 2,700 players (all 32 D/STs, plus IDP, punters and head coaches).
Without that filter it returns only 50.

A private league (December 2026, after its draft) was read the same way: ESPN refused
the read without a login (401) and answered it with the page's login. Its
`draftDetail.picks` listed every pick with `teamId`, `playerId`, `keeper`,
`reservedForKeeper`, `bidAmount`, `lineupSlotId` and `tradeLocked`; its draft settings
had `orderType: "DRAFT_START"` and `keeperOrderType: "TRADITIONAL"`. Nothing of that
league is kept here.

This repository is public: check any new recording for personal details (SWID, member
ids, names of private leagues) before committing it.
