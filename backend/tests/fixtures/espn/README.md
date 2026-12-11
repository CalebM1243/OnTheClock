# ESPN test data

There are no ESPN recordings here yet. The cloud machines that build OnTheClock can't
reach ESPN, and no ESPN draft has been captured. The ESPN tests build their leagues,
players and draft-room lines in code (`tests/espn_helpers.py` and the tests
themselves), following what open-source projects document:

- the read API's JSON (`mSettings`, `mTeam`, `mDraftDetail`, `players_wl`) and ESPN's
  id tables (lineup slots, positions, NFL teams, scoring stat ids), as the `espn-api`
  Python package uses them;
- the draft room's socket lines (`SELECTED`, `SELECTING`, `CLOCK`, `INIT` ...), as
  projects that follow ESPN's draft room read them.

To replace them with the real thing: in a mock draft in your own league, save what the
extension sees (the league JSON it reads, and the draft room's lines) with every
account id (`SWID`, member ids, names) removed, and add them here with tests that
replay them. This repository is public: check a recording for personal details
before committing it.
