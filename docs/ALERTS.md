# Phone alerts

Notifications on a phone through standard Web Push: free, with no account or paid
service. This is the delivery only: turning a phone on and sending a test. Alerts before
kickoff (issue #690) are built on it.

## Using it

On the League page's **Lineup** tab, "Phone alerts": **Turn on alerts**, then **Send a
test alert**. Signed-in accounts only (Google sign-in or your own access key); the shared
token has no account to keep a phone for.

**iPhone and iPad** (iOS 16.4 or newer): Safari only allows alerts for a page on the Home
Screen, so the card shows the steps first: Share, Add to Home Screen, open it from
there. The installed app keeps its own storage, so sign in again in it.

## How it works

| Piece | Where |
|---|---|
| Home-screen app | `clients/src/dashboard/public/manifest.webmanifest`, icons drawn by `clients/scripts/icons.mjs` |
| Service worker: shows a push, opens its link. No cache, answers no request | `clients/src/dashboard/public/sw.js` |
| The card | `clients/src/league/PhoneAlerts.tsx`, `phone-alerts.ts`; the link a tap opens in `deep-link.ts` |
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

`backend/tests/unit/test_alerts_*.py`, `clients/tests/phone-alerts.test.tsx` and
`service-worker.test.ts`, and `clients/tests/e2e/alerts.e2e.mjs` (a real Chromium with
the real service worker; only the browser maker's push service is stood in for). What no
test can show is a real phone receiving one: press **Send a test alert** on it.
