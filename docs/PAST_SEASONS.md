# Turning the past-season pages over to a new season

**When:** once a year, after the regular season and after nflverse's late stat
corrections (the middle of January). For 2026, not before January's test of that season
has run (#247): its results stay sealed until then.

**The command,** from `backend/`:

    python -m ontheclock.seasons_past.turn_over 2026

It downloads nflverse's files and Fantasy Football Calculator's usual picks, stops if the
season isn't whole (18 weeks, 1,000 players), and writes nothing unless every file could
be made. It prints the files it changed. Run it again later for the same season to take in
corrections. The usual picks stay out of the repository.

**Then:** note in the pull request the day you built it, run the tests, and look at
Draft a past year, Season leaders, Best seasons, What each round gives, By age, Who is it,
Scoring and a player's page. The daily puzzle's order is not touched, so no day already
played changes its answer.

Each 1 February `deploy/reminders.json` opens an issue as a reminder (docs/MONITORING.md).
