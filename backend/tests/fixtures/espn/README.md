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

## Everything else

The other ESPN tests build their leagues and players in code (`tests/espn_helpers.py`),
following ESPN's read API (`mSettings`, `mTeam`, `mDraftDetail`, `players_wl`). The
same mock confirmed those shapes: the league read with the page's login (CORS with
credentials works from the room's page), teams named by `name` (no `location` /
`nickname`), and `players_wl` with `X-Fantasy-Filter: {"filterActive":{"value":true}}`
returning about 2,700 players (all 32 D/STs, plus IDP, punters and head coaches).
Without that filter it returns only 50.

This repository is public: check any new recording for personal details (SWID, member
ids, names of private leagues) before committing it.
