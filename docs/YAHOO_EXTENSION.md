# Yahoo draft rooms in the extension: what is built and what is switched off

The extension side of Yahoo drafts (issue #1135) is in the repository but **not in the
extension's build, manifest or store upload**. Nothing about Yahoo's football draft room
has been recorded (#1133), and an address or a socket guessed here would be one more
thing the extension asks Yahoo for. So the room's description is empty, and nothing runs.

## What is in place

| File | What it does |
| --- | --- |
| `clients/src/core/yahoo.ts` | Which frame letters may leave the page (`R P 0 D C u r H X 5`, cut to the fields the server reads), the room's description (`YAHOO_ROOM`, empty), the cut-down league and players. |
| `clients/src/extension/socket-tap.ts` | The socket wrapper ESPN and Yahoo share. It only listens: it never opens a socket and never sends on one. |
| `clients/src/extension/yahoo-tap.ts`, `yahoo-tap-main.ts` | Yahoo's page script (a `MAIN`-world script at `document_start`, once it is in the manifest). |
| `clients/src/extension/yahoo-capture.ts`, `yahoo-content.ts` | Reads the league once when the room opens and once when its order is first set, never on a timer. After an HTTP 999 nothing is asked for two minutes, and the person is told once. |
| `clients/src/extension/espn-relay.ts` | The worker's relay takes the platform (`RelayPlatform`) as a parameter; `yahoo-platform.ts` is Yahoo's. `background.ts` already accepts a Yahoo port, from a page that is a configured Yahoo room only. |
| `clients/src/extension/dock.ts` | `YAHOO_DOCK` is `null`: the panel floats until a width is measured in a real room. |

The server side is `/api/v1/yahoo/feeds` (see `docs/` for the API and
`backend/src/ontheclock/adapters/yahoo/schemas.py` for the start body).

## What a recording must supply (the empty entries)

All in `YAHOO_ROOM` (`clients/src/core/yahoo.ts`):

1. `pageHosts` and `room`: the draft room's host, its path, and the query keys that name
   the league, the season and the person's team.
2. `socketHosts`: the host of the draft room's own socket.
3. `reads.league` and `reads.players`: the addresses the room itself reads its league
   (settings, scoring, roster, teams) and its players from. `leagueForServer` and
   `playersForServer` keep only the fields the server reads, under the server's names;
   they must be checked against what those addresses return.
4. `YAHOO_DOCK`: a measured minimum page width.

## Switching it on

Only after the recording, and in the first store upload:

1. Fill in `YAHOO_ROOM`; `yahooEnabled()` then returns true.
2. Add `yahoo-tap` (from `yahoo-tap-main.ts`) and `yahoo` (from `yahoo-content.ts`) to the
   build list in `scripts/build-extension.mjs` and `ENTRIES` in
   `scripts/extension-fingerprint.mjs`.
3. Add the two content scripts and the Yahoo hosts to `manifest.json`, then update
   `PAGE_HOSTS` in `scripts/webstore.mjs`, `tests/webstore.test.ts` and the table in
   `docs/STORE_LISTING.md` together. Adding a site after the first upload makes Chrome
   switch the extension off until each person approves it.
4. Browser-test on a stand-in Yahoo page: the panel follows a whole draft, survives a
   reload and a dropped socket, and nothing is sent on the socket.
5. The phone page's list of drafts a computer is following (as for ESPN) needs a Yahoo
   entry; the server's `/api/v1/yahoo/feeds/mine` already answers it.
6. The panel already follows a `yahoo-` feed (`core/ids.ts`, `channel.ts`, `presence.ts`).
   Still ESPN-only, to widen with the phone page: `extension/settings.ts` (remembered
   drafts), `extension/protocol.ts` (`PRACTICE_FROM`), `practice/load.ts`,
   `core/messages.ts` and the dashboard's ESPN feed checks.
