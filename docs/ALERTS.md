# Phone alerts

A notification on the phone shortly before a kickoff, only when something needs doing.
Read-only, through standard Web Push: free, with no account or paid service. Sleeper and
ESPN leagues; an ESPN league is only as fresh as your last visit to it (below).

## Using it

On the League page's **Lineup** tab, "Phone alerts": **Turn on alerts**, then **Send a
test alert**, and tick **Alert me before kickoff for this league** on each league you want
(up to 10). Signed-in accounts only (Google sign-in or your own access key); the shared
token has no account to keep a phone for.

**iPhone and iPad** (iOS 16.4 or newer): Safari only allows alerts for a page on the Home
Screen, so the card shows the steps first: Share, Add to Home Screen, open it from
there. The installed app keeps its own storage, so sign in again in it.

## When it alerts

The server looks every five minutes while a kickoff of the week is 10 to 80 minutes
away, with numbers at most five minutes old on any weekday, and uses the Lineup tab's own
answer. For what locks at that kickoff:

* a starter who is out, on a bye or projects nothing, or an empty seat a player locking
  then can fill (from 80 minutes before);
* open changes, with the man to start or to sit playing then, worth 1 point or more
  together (from 45 minutes before, when the inactive lists are out).

"Kickoff in 50 min: Player A is out. Start Player B (+8.4)." A tap opens that league's
Lineup tab. All leagues due at the same moment share one notification. The same alert is
not sent twice, even across a restart; a second one for a kickoff only when another
starter is out, never a third. If a league could not be read at all by 20 minutes before,
you are told it wasn't checked. A guillotine team that is out gets nothing.

## ESPN leagues

The server can't read ESPN itself, so it uses what the extension sent the last time the
league was open on ESPN, worked out as the Lineup tab does it (Sleeper's injury news since
then, and the averaged weekly numbers). Every alert ends
with that age, "As of your ESPN visit Sat 8:10 PM.", in your phone's time zone (Eastern,
marked ET, if unknown). A change made on ESPN after that visit isn't seen: open the league
again after changing your lineup.

It never stays silent about a league it could not check:

* no read of this week's lineup: once a week, before the first kickoff your last known
  players play in, "Couldn't check your ESPN lineup, open the league on ESPN.";
* a read of this week with no set lineup in it (an old copy of the extension): the same, once
  a week, but saying to update the extension, then open the league;
* Sleeper's news can't be had and the read is more than 15 minutes old: the same
  "wasn't checked" message as for Sleeper, 20 minutes before kickoff.

## How it works

| Piece | Where |
|---|---|
| Home-screen app | `clients/src/dashboard/public/manifest.webmanifest`, icons drawn by `clients/scripts/icons.mjs` |
| Service worker: shows a push, opens its link. No cache, answers no request | `clients/src/dashboard/public/sw.js` |
| The card | `clients/src/league/PhoneAlerts.tsx`, `phone-alerts.ts`; the link a tap opens in `deep-link.ts` |
| Whether to alert, and the words | `backend/src/ontheclock/alerts_push/decide.py` |
| The five-minute loop and the Sleeper read | `backend/src/ontheclock/alerts_push/loop.py` |
| The ESPN read | `backend/src/ontheclock/alerts_push/espn.py` |
| Routes (`/api/v1/alerts`) | `backend/src/ontheclock/api/alerts.py` |
| Encryption (RFC 8291), signature (RFC 8292), sending | `backend/src/ontheclock/alerts_push/webpush.py` |
| Phones and the server's signing key | `backend/src/ontheclock/alerts_push/store.py` |

The signing key is made on the first start and kept in `phone_alerts.sqlite3` beside the
accounts file, sealed with `ONTHECLOCK_DATA_KEY`. There is nothing to set up. Without the
accounts file or the data key the feature is off and the card says so. Changing the data
key makes a new signing key, and each phone has to turn alerts on again.

The encryption is written on `cryptography` and `httpx`, which the server already had,
and checked byte for byte against the RFC 8291 example; `pywebpush` would have added
`aiohttp`, `requests` and more to the image.

## Limits that keep it safe

* Only https addresses of the browser makers' push services are accepted
  (`fcm.googleapis.com`, `*.push.apple.com`, `*.push.services.mozilla.com`,
  `*.notify.windows.com`), no redirects, 5 seconds a send.
* No push address is ever written to a log.
* At most 5 phones an account; one phone notifies one account. A phone the push service
  answers 404 or 410 for is removed.
* Signing out of the site does not turn a phone off: use **Turn off**, or delete the
  account.

## Testing it

`backend/tests/unit/test_alerts_*.py` (the loop is driven by a clock, with no real
waiting), `clients/tests/phone-alerts.test.tsx` and
`service-worker.test.ts`, and `clients/tests/e2e/alerts.e2e.mjs` (a real Chromium with
the real service worker; only the browser maker's push service is stood in for). What no
test can show is a real phone receiving one: press **Send a test alert** on it.
