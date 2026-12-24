# The nightly ESPN mock draft test

ESPN publishes no draft API. The extension listens to ESPN's draft page itself (its
socket, `clients/src/extension/espn-tap.ts`), so any change ESPN makes to its draft room
can quietly break draft night. This test finds that out the next morning
(issue #309, workflow [`espn-mock.yml`](../.github/workflows/espn-mock.yml)).

## What it does

Every night at 09:17 UTC (3:17 AM Central in winter), a GitHub runner:

1. starts **this commit's server** on the runner (`backend/tests/espn_live/serve.py`),
   with real Sleeper data, and loads **this commit's built extension** in a real
   Chromium, set to that server;
2. opens ESPN's mock draft lobby with the test account, picks a snake room with a free
   seat (8-team PPR first), joins it and enters the draft when ESPN opens the room;
3. watches up to 10 minutes of the draft (ESPN's computer teams take about 9 s a pick).
   On each of our turns it reads the panel, then presses ESPN's own **DRAFT** for
   ESPN's suggested player; it turns ESPN's autopick back off when a turn was missed;
4. checks, and writes `result.json`:

| Line starts with | Fails when                                                                                                                                                                           |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `Board:`         | a pick on ESPN's board is missing from our board, or is another player                                                                                                               |
| `Lag:`           | a pick reached our server more than 20 s after ESPN's page showed it, or never                                                                                                       |
| `Clock:`         | on our turn the panel did not say "You're on the clock" within 20 s                                                                                                                  |
| `Advice:`        | on our turn the panel showed no best pick within 20 s                                                                                                                                |
| `Roster:`        | our team on ESPN's board differs from our team on our board                                                                                                                          |
| `Panel:`         | the panel never appeared, or says the server is busy, can't read the league, or to sign in                                                                                           |
| `Server:`        | no line from ESPN's room reached our server (the extension never started a feed)                                                                                                     |
| `Room:`          | ESPN's lobby, waiting room or board could not be read: **ESPN changed its page**, or the test's reader needs updating (`clients/tests/espn-live/espn-page.mjs` holds every selector) |
| `Account:`       | the test account is signed out: renew its cookies (below)                                                                                                                            |
| `Harness:`       | the test itself broke, or ran past 24 minutes                                                                                                                                        |

ESPN's side is read from its page (the "Board" grid), never from our own parsing, so a
mistake on our side can't hide itself.

**Skipped**, which changes nothing: no test account set up, ESPN lists no mock rooms
(the off-season), or no snake room has a free seat.

## Alerts

`deploy/server_alert.py espn-mock` keeps **one** issue labelled `espn-mock-alert`
(see [MONITORING.md](MONITORING.md)). A failure opens it only if the last run that drafted
failed too, so one flaky night is quiet (the run shows a warning). The issue lists the
problem lines; a later pass closes it. Two steps of the workflow ("Mark: the live mock
draft failed / passed") are how the next run knows how the last one went.

Every run keeps what it saw for 7 days (artifact `espn-mock`; the repository is
public, so anyone signed in to GitHub can download it):

- **live runs** keep only `result.json` and `problems.txt`. A public mock room seats
  real people, whose team and display names are on ESPN's board, in screenshots and in
  the server's log, so none of those are kept. No problem line quotes a team: on a
  missed turn the panel's words are named by kind ("it said another team is picking"),
  never quoted (`clockWording` in `checks.mjs`);
- **rehearsals** (made-up teams) also keep `boards.json` (ESPN's picks and ours), a
  screenshot of the panel on our first turn and of the room at the end, the HTML of
  the board, the panel's text and the server's log.

The account's cookies (as given, URL-encoded and URL-decoded), the local server's key
and anything shaped like ESPN's account id are taken out of everything written (`scrub`
and `secretForms` in `checks.mjs`); the browser profile is never kept.

## Every pull request: the rehearsal

Before the live draft, and on every pull request that touches the ESPN pieces, the same
test runs against a **stand-in ESPN** (`clients/tests/espn-live/standin.mjs`) playing a
real recorded 12-team mock (`backend/tests/espn_live/bundle.py`, from
`backend/tests/fixtures/espn/mock-12-team-ppr-2026-12.json`): the stand-in serves the
draft page with ESPN's board layout, ESPN's read API (league, players) and the room's
socket. The real extension and server run unchanged. It must pass, and two injected
ESPN breakages must fail it with the right lines:

- `OTC_ESPN_BREAK=selected`: the socket renames its pick line (ESPN changes its
  protocol). Expected: `Board:` lines (every pick missing), `Lag:`, `Clock:`.
- `OTC_ESPN_BREAK=css`: the board renames the class holding last names (ESPN restyles
  its page). Expected: `Room: ... could not be read`.

Run it yourself (from `clients/`, after `npm run build:extension` and `uv sync` in
`backend/`):

```sh
(cd ../backend && uv run python -m tests.espn_live.bundle /tmp/bundle.json)
OTC_BUNDLE=/tmp/bundle.json OTC_OUT=/tmp/espn-mock node tests/espn-live/nightly.mjs rehearsal
```

## The test account (one-time, by the owner)

Joining a mock room needs a signed-in ESPN account (a signed-out browser is sent to
ESPN's sign-up page; checked from a GitHub runner on 2026-12-16). Use a **separate free
account**, never your own: its cookies live in GitHub.

1. In a private browser window, make a free ESPN account and open
   `https://fantasy.espn.com/football/mockdraftlobby` signed in.
2. Developer tools (F12) > Application > Cookies > `https://fantasy.espn.com`: copy the
   values of `espn_s2` and `SWID` (with its braces).
3. On GitHub: the repository's Settings > Secrets and variables > Actions > New
   repository secret: `ESPN_TEST_S2` and `ESPN_TEST_SWID`.
4. Close the window **without signing out** (signing out ends the cookie).

`espn_s2` lasts about a year. When it ends, the test fails with `Account:` and the alert
issue says so: repeat steps 1-4.

ESPN's terms forbid automated access. The test keeps to one mock a night from a
throwaway account and only drafts ESPN's own suggestions; the likely worst case is ESPN
closing that account. Turn it off by deleting either secret (it then skips).
