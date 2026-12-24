# The nightly Sleeper mock draft test

The Sleeper twin of the [nightly ESPN mock draft test](ESPN_MOCK_TEST.md). On Sleeper
the extension does three things a change on Sleeper's side could quietly break: it
reads the draft's picks from Sleeper's public API in the person's browser and feeds
them to our server (PR 267), it listens to the draft page's own socket for news of a
pick and, in an auction, for the player on the block (`clients/src/extension/sleeper-tap.ts`),
and it shows the panel on Sleeper's draft page. This test finds a break the next morning,
and proves on every pull request that it would (workflow
[`sleeper-mock.yml`](../.github/workflows/sleeper-mock.yml)).

## What it does

Every night at 09:47 UTC (3:47 AM Central in winter), and on every pull request that
touches the pieces involved, a GitHub runner starts **this commit's server** on the
runner (`backend/tests/sleeper_live/serve.py`) and loads **this commit's built
extension** in a real Chromium, set to that server. Then:

### 1. Rehearsals: two real Sleeper drafts on a stand-in Sleeper

A stand-in Sleeper (`clients/tests/sleeper-live/standin.mjs`) plays a recorded draft: it
serves the draft page, the page's socket (Phoenix frames as recorded from Sleeper in
December 2026) and Sleeper's public API, to the browser and to our server alike, from
the same draft as it goes on (`backend/tests/sleeper_live/bundle.py` writes both drafts):

- **snake**: the real 10-team, 15-round mock in
  `backend/tests/fixtures/sleeper/mock_real_10x15` (we are team 3), all 150 picks, the
  computer picking every 0.7 s;
- **auction**: a real 10-team PPR $200 league auction from the anonymized crawl
  (`backend/tests/fixtures/sleeper/auction_real_10x15`, we are team 1), its first 40
  sales, 2.4 s a lot: the nomination, the winning bid halfway, then the sale.

The real extension and server run unchanged, and `rehearsal.mjs` checks, writing
`result.json`:

| Line starts with     | Fails when                                                                                                                                                                                                                                        |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Board:`             | a pick Sleeper made is missing from our board, is another player, or (auction) sold at another price                                                                                                                                              |
| `Lag:`               | a pick reached our board more than 6 s after Sleeper made it, or never. The page's socket tells the extension at once (worst lag 0.9 s in a snake, 2.6 s in an auction, locally); without it the extension's next routine read is up to 10 s away |
| `Clock:` / `Advice:` | on our turn the panel did not say "You're on the clock", or showed no best pick, within 20 s (auction: on our nominations, the panel's budget and sheet)                                                                                          |
| `Socket:`            | the extension's page tap noticed under 90% of the picks (or auction nominations) the page's socket announced                                                                                                                                      |
| `Feed:`              | the extension never read Sleeper's picks, or our server read Sleeper itself more than a fed draft does (about once a minute): the extension's feed is not reaching it                                                                             |
| `Block:`             | (auction) the panel's "On the block" card did not show the player put up within 8 s, showed most players as "Not on your sheet", or gave no bid advice                                                                                            |
| `Panel:` / `Server:` | the panel never appeared, offered no teams, or says the server is busy or to sign in; the server never answered for the board                                                                                                                     |
| `Harness:`           | the test itself broke, or ran past 12 minutes                                                                                                                                                                                                     |

Both must pass. Then three injected breakages must fail it, with the right line:

- `OTC_SLEEPER_BREAK=api`: Sleeper's API renames each pick's `player_id` (Sleeper
  changes its API). Expected: `Board:` (every pick missing), `Lag:`, `Clock:`.
- `OTC_SLEEPER_BREAK=socket`: the page's socket names neither the draft nor its picks
  (Sleeper changes its draft page). Expected: `Socket:` (snake and auction), and `Lag:`.
- `OTC_SLEEPER_BREAK=feed`: the extension's feed can't reach our server. Expected:
  `Feed:` (the server read Sleeper itself 20 times in half a minute, locally).

Rehearsals keep everything they saw for 7 days (artifact `sleeper-mock`): the result,
both boards and the panel at each turn and lot (`boards.json`), screenshots, the panel's
text and the server's log. Their teams are made up.

### 2. Live, on Sleeper itself, with no account

Signed out, Sleeper's API answers and its draft page shows any draft's board (checked
from a GitHub runner on 2026-12-16). So `live.mjs` opens a real public Sleeper draft
(the finished 2018 drafts Sleeper's own API docs use as examples) on sleeper.com, with
our server reading Sleeper itself, and checks:

| Line starts with     | Fails when                                                                                                                                                                                                      |
| -------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `API:`               | Sleeper's API doesn't serve the draft, or its picks lack a field the extension and our server read (`pick_no`, `player_id`, `draft_slot`, `round`, names, position). Read by the test itself, never by our code |
| `Panel:`             | the panel doesn't appear on Sleeper's real draft page, or the page moved to an address the extension doesn't run on                                                                                             |
| `Feed:`              | the extension can't read the picks from Sleeper in the browser (an error, or Sleeper's CORS stopped allowing it), or never fed them to our server                                                               |
| `Server:` / `Board:` | our server can't show the draft's board, or its board differs from Sleeper's                                                                                                                                    |

**Skipped**, which changes nothing: Sleeper no longer has the example drafts (set
`OTC_SLEEPER_LIVE_DRAFTS` to other public draft ids). A live run keeps only
`result.json` and `problems.txt`, as a real draft's page names real accounts.

**What it can't check**: a draft under way. A signed-out page of a finished draft opens
no draft socket, and joining or starting a mock draft needs a signed-in Sleeper account.
The socket, timings and advice on our turns are rehearsed every run instead (above). If
that ever isn't enough, a free throwaway Sleeper account's session in two repository
secrets would let this join a mock as the ESPN test does; not set up.

On a pull request the live check runs as information only (`continue-on-error`), so
Sleeper's own hiccups never block a merge.

## Alerts

`deploy/server_alert.py sleeper-mock` keeps **one** issue labelled
`sleeper-mock-alert` (see [MONITORING.md](MONITORING.md)), for the nightly live check: a
failure opens it only if the last nightly run failed too, and a pass closes it, as for
ESPN. A rehearsal that fails at night fails the run (red in Actions), like any check.

## The League pages on real leagues

The draft test above never opens a League page. A second workflow,
[`sleeper-leagues.yml`](../.github/workflows/sleeper-leagues.yml), does (issue #610):
once a day from September to January, and on a pull request that touches it, it runs
`backend/tests/sleeper_live/leagues.py`, which

1. finds about six real public leagues that are in season, starting from the people in
   Sleeper's own documentation examples, picking different kinds (standard and
   superflex, FAAB and waiver order, injured reserve, team defense, median game,
   guillotine) and reporting the kinds it didn't find;
2. starts this commit's server, reading the real Sleeper, and calls every Sleeper
   League route in its OpenAPI document on each league, each within its own time limit;
3. checks the answers: the week, unknown or taken players, healthy starters with no
   points, records and points against Sleeper's own roster numbers, this season's weekly
   stats, roster slots we don't know, and fields our models read that Sleeper no longer
   sends. Where records or points differ but no run of Sleeper's own weekly matchup
   scores adds up to its season totals either (one real league in December 2026), it is
   a note, not a failure.

Leagues whose season is already over (the server's own rule, `sleeper_over`, which answers 409 for them, issue #813) are left out when it picks; if none is left it passes from week 17 on (a note) and fails before. Outside weeks 1 to 17 it ends green with "no season". It only reads, needs no account,
and reads each Sleeper address once a run, at most 450 calls.

**The logs are public and the leagues are strangers'**: it prints only a table of league
kinds and routes passed, fixed problem codes, counts, and setting or slot names. No
name or id of a league, team or person is printed or uploaded; the server's own output
is thrown away. To look into a failure, run it where Sleeper is reachable and debug
there. A failed daily run shows red in Actions; it opens no issue.

`OTC_SLEEPER_BREAK=field|stats|week` renames a field, empties the weekly stats or
gives a wrong week, and the run must fail; `tests/unit/test_sleeper_live_leagues.py`
proves it on a made-up Sleeper, with the no-names promise.

## Run it yourself

From `clients/`, after `npm run build:extension` and `uv sync` in `backend/`:

```sh
(cd ../backend && uv run python -m tests.sleeper_live.bundle /tmp/bundle.json)
OTC_BUNDLE=/tmp/bundle.json OTC_OUT=/tmp/sleeper-snake node tests/sleeper-live/rehearsal.mjs snake
OTC_BUNDLE=/tmp/bundle.json OTC_REHEARSAL_PICKS=40 OTC_OUT=/tmp/sleeper-auction node tests/sleeper-live/rehearsal.mjs auction
OTC_SLEEPER_BREAK=socket OTC_BUNDLE=/tmp/bundle.json OTC_REHEARSAL_PICKS=30 node tests/sleeper-live/rehearsal.mjs snake  # must fail
OTC_OUT=/tmp/sleeper-live node tests/sleeper-live/live.mjs   # needs api.sleeper.app and sleeper.com
(cd ../backend && uv run python -m tests.sleeper_live.leagues)  # the League pages, on real leagues
```
