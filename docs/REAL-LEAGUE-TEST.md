# Real-league test (ESPN League page features)

Synthetic tests let the first ESPN trades tab ship broken: ESPN team defenses have negative
player ids, and the server refused the whole history with a 422 on the first real league
(PR 283, fixed in PR 290). Every ESPN League page feature is now checked on a real league's
data before merge.

## What it is

- `backend/tests/fixtures/espn/league/espn-league-fixture.json.gz`: every ESPN answer the
  extension and the League page read (league views, free agents, each week's rosters and
  moves, the schedule, matchups, the Recent Activity feed, the draft, standings) from a
  real 12-team snake league, week 15 of the 2026 season. Sanitized in the page by
  `clients/scripts/espn-league-capture.mjs`: teams are "Team N", managers "managerN", the
  league id is 11111111, ESPN account ids are made-up (`00000000-0000-4000-8000-...`;
  the owner's is `...000000000001`), logos are a placeholder, and the script refuses to
  save if a name, the league id or a real account id is left. ESPN's editorial text and
  expert rankings are dropped (size and copyright), and weeks 2+ keep each stat line's
  totals but not its raw stat tables.
- `clients/tests/espn-league-real.test.ts` runs the extension's real `LeagueReader` on the
  capture (same URLs and filter headers as on ESPN) and checks what it would send against
  `backend/tests/fixtures/espn/league/snapshots/{waivers,history}.json`. It fails if the
  reader asks for a view the capture lacks, or if what it sends changed and the snapshots
  were not rebuilt.
- `backend/tests/unit/test_espn_league_real.py` posts those snapshots to the real server
  endpoints, then calls EVERY `GET /api/v1/espn/leagues/{league_id}/...` route and requires
  a 200 with no NaN or infinity. A new League page route is covered as soon as it exists.

Both run in the normal `backend` and `clients` CI jobs, so a PR that breaks a feature on
the real league fails CI.

## When you change a League page feature

- **The extension sends something new** (a new field or view in `core/espn-history.ts` or
  `core/espn-waivers.ts`): run `npm run fixture:espn-league` in `clients/` and commit the
  rebuilt snapshots. Read the diff: it is what the real league now sends.
- **It reads a new ESPN view**: add the view to `scripts/espn-league-capture.mjs` and capture
  again (below). The clients test names the missing URL.
- **A new server route with another path parameter** (say `{week}`): give it a real value in
  `EXAMPLE_PARAMS` in the backend test.
- Assert what the feature shows on the real league (counts, no empty tables) in the backend
  test, not just a 200.

## The last copy of a finished season

The same script keeps the owner's own leagues before ESPN rolls them over: every week's
rosters, moves with their bids, and the 500 most-owned players with that week's projection
and result, on a team or not. It reads only a league the signed-in account owns a team in,
one request at a time with a pause between (about two minutes a league).

**When:** after the league's last week is over. A 17-week league: from 5 January 2027. A
guillotine league that plays week 18: from 12 January. Run earlier and it says which weeks
are missing; run it again later.

**Once:** make a bookmark with this as its address. It names one reviewed commit, so a later
change to the script can't run in your ESPN page; a new version needs a new bookmark (put
that commit's full hash here).

```text
javascript:void fetch("https://raw.githubusercontent.com/CalebM1243/OnTheClock/7b62298cf12011dc9b1f16c0051882df629c8d27ba80485e67a7af9f921cafa8/clients/scripts/espn-league-capture.mjs",{cache:"no-store"}).then(r=>r.text()).then(eval)
```

The script has only run on stand-ins made from the captured league: **the first run on real
ESPN is the test**. If it says INCOMPLETE, keep the saved file and say what the box says.

**Then, for each league:**

1. Open the league's home page on fantasy.espn.com, signed in.
2. Click the bookmark and leave the tab open until the box says **COMPLETE** or
   **INCOMPLETE** (with what is missing).
3. Click **Save the file**. It lands in Downloads, named
   `ontheclock-espn-<season>-<league or guillotine>-<teams>-teams.json.gz`.

Then add both files to the OnTheClock project chat. They go in the project's shared files,
not in this repository.

If the bookmark does nothing, the page blocked it: open the console (F12), paste the whole
of `clients/scripts/espn-league-capture.mjs` and press Enter.

## Odd answers

`clients/tests/espn-odd-answers.test.ts` reads the same recording thousands of times with one
place changed each time (left out, empty, a text), and `backend/tests/unit/test_espn_odd_copies.py`
does the same to what the server reads. To try all seven kinds of change, run by hand:
`ODD=all npx vitest run tests/espn-odd-answers.test.ts` in `clients/`. The copies the reader
sends are left in the system's temporary folder, under `espn-odd-answers`.

## Capturing again

For a new test fixture. Read-only on ESPN; needs a signed-in ESPN tab on a league page you
have a team in. Paste `clients/scripts/espn-league-capture.mjs` into the tab's console (or
use the bookmark above). **Save the file** downloads it; **Copy as text** puts the same
gzipped file (base64) on the clipboard, for a browser where downloading is off. From the
clipboard on Windows, at the repo root:

```powershell
New-Item -ItemType Directory -Force data\captures | Out-Null
[IO.File]::WriteAllBytes("$PWD\data\captures\espn-league-fixture.json.gz",
  [Convert]::FromBase64String((Get-Clipboard -Raw).Trim()))
Set-Clipboard -Value ' '
```

Copy it to `backend/tests/fixtures/espn/league/` as `espn-league-fixture.json.gz`, run `npm run fixture:espn-league`, run the
backend test, and commit. Never commit an unsanitized capture, and never put a real league
id, team name or manager name in the repo, a log or a PR.
