# The Chrome Web Store listing

Everything the Chrome Web Store's developer dashboard asks for, ready to paste, and
how a new version reaches people. Nothing here has been submitted: making the
developer account, paying its fee and submitting are the operator's to do (see
[Open items](#open-items-before-submitting)).

Until it is in the store, people install the extension by hand from
`npm run package:extension` (docs: [first-time setup](../clients/README.md)). Once it is
in the store, Chrome updates every install by itself, a few hours after a new version
is published: no rebuild on anyone's computer.

## Package

- `npm run package:webstore` (in `clients/`) writes
  `clients/dist/ontheclock-webstore-<version>.zip`, the file to upload. It is the store
  build (no self-reload, no developer permissions) with two changes from the
  hand-install build (`scripts/webstore.mjs`):
  - no `"key"` in the manifest: the store gives the item its own id and refuses a
    manifest with one;
  - it cannot reach any server but Handcuff's: it has no `localhost` or "any website"
    permission, and its settings page takes an access key but no server address. The
    hand-install build keeps both.
- **For a friend before the listing exists, send them `/app/extension/` on the server
  (it serves `npm run package:extension`'s zip, built into the image), never the store zip.
  If the listing is published first, that page should link to the store and the hand-install
  zip and its out-of-date notice (#953) can go.** The store zip has no `"key"`, so an unpacked copy of it gets a random
  id and Google sign-in refuses it. The hand-install zip passes the same store rules
  (checked the same way when it is packaged) apart from its key and the localhost
  addresses, and its HOW-TO-INSTALL.txt links the guide, the privacy policy, the terms
  and the account page.
- The packaging refuses to write the zip when the build breaks a store rule or ours:
  a permission without a justification below, a page outside Sleeper or ESPN fantasy
  football, a host other than Handcuff's server at install, `<all_urls>`, a missing
  or wrong-size icon, a description over 132 characters, a bad version, remote or
  `eval`'d code. `tests/webstore.test.ts` checks the same rules on every pull request.
- GitHub builds the same zip on every merge to `main` (workflow **chrome web store**) and
  keeps it 90 days as the run's artifact (**Actions**, the run, **Artifacts**).

## Listing text

**Name:** Handcuff: Fantasy Football Helper (the store takes it from the manifest; the
packaging sets it, and the extension keeps the short name Handcuff)

**Summary** (the manifest's description, 118 of 132 characters):

> Live fantasy football draft help on Sleeper and ESPN: who will still be there at your next pick, and who to take now.

**Category:** Sports (Lifestyle > Sports in the dashboard's list, if the list is grouped).

**Language:** English (United States)

**Description** (every claim in it must match [CLAIMS.md](CLAIMS.md)):

> Handcuff sits next to your fantasy football draft board on Sleeper and ESPN and
> answers the two questions that matter when you're on the clock:
>
> WHO WILL STILL BE THERE? It watches how every manager in your draft has picked so far
> (the positions they've filled, the ones they've ignored, how often they reach) and
> estimates the chance each player lasts until your next pick.
>
> WHO SHOULD I TAKE NOW? It ranks the players you can take by how much they add to your
> team, counting who is likely to still be there later, so you don't spend a pick on
> someone you could have had a round from now.
>
> What you get:
> • A panel beside the draft board that updates with every pick
> • Best pick now, with the reasons and the runner-ups
> • "Who lasts": each player's chance to be there at your next pick
> • Opponents: who each team is likely to take before you pick again
> • Snake and auction drafts, budgets from $1 to $1,000, in leagues with superflex, tight end
> premium, custom lineups and unusual scoring
> • A post-draft report: grades, power ranking and season odds
> • Practice drafts, a keeper value calculator and a printable backup cheat sheet
> • In season, a League page for your Sleeper and ESPN leagues: waiver suggestions,
> a report card for every trade and pickup, a trade analyzer, power rankings,
> playoff odds (Sleeper leagues), rivalries and a luck score
> • A phone page for drafting away from your computer
>
> Its numbers are suggestions, and what we claim is limited to what past leagues showed
> (see the guide's "Which numbers are tested"): lineup checks before kickoff gained about
> 0.7 points a week on past Sleeper leagues (about 0.5 with ESPN's lineup spots), and the draft
> advice is compared with real managers of any skill. Waiver and trade moves are not
> shown to beat active managers.
>
> Handcuff changes your league only when you tap a button that says so. It never makes a
> pick, a bid, a claim or a trade, and it never sees your Sleeper or ESPN password.
>
> Handcuff is invite-only for now: you need an invitation to sign in.
>
> Handcuff is not made, endorsed or sponsored by Sleeper, ESPN or the NFL.
> Privacy policy: https://ontheclock-production.up.railway.app/app/privacy/

**Homepage URL:** https://ontheclock-production.up.railway.app/app/guide/
**Support URL:** the same, until there is a support address (open item 3).
**Privacy policy URL:** https://ontheclock-production.up.railway.app/app/privacy/
**Mature content:** off.

### Pictures

All in `clients/store/`. In `clients/`, `npm run pictures` builds the app and retakes these and
the Guide's pictures, in about half a minute. Run it whenever the look changes,
then look at every picture. (`npm run store:images` after `npm run build` makes only these.)

| File                               | Size                                  | Where                         |
| ---------------------------------- | ------------------------------------- | ----------------------------- |
| `src/extension/icons/icon-128.png` | 128 x 128, art 96 px with 16 px clear | Store icon                    |
| `screenshot-1-advice.png`          | 1280 x 800                            | Screenshot 1                  |
| `screenshot-2-who-lasts.png`       | 1280 x 800                            | Screenshot 2                  |
| `screenshot-3-auction.png`         | 1280 x 800                            | Screenshot 3                  |
| `screenshot-4-report.png`          | 1280 x 800                            | Screenshot 4                  |
| `screenshot-5-this-week.png`       | 1280 x 800                            | Screenshot 5                  |
| `promo-small.png`                  | 440 x 280                             | Small promo tile              |
| `promo-marquee.png`                | 1400 x 560                            | Marquee promo tile (optional) |

Sizes checked against Google's [image guide](https://developer.chrome.com/docs/webstore/images)
on 25 Dec 2026: the icon and one screenshot are required, up to five screenshots fit.

The app is shown dark, and the League page (screenshot 5) light. The leagues, team names and
numbers are made up. The draft screenshots name real NFL players; the League page one uses
made-up players. No player photos, team logos or Sleeper or ESPN pages appear, and they must
not be added (the script blocks every picture from another server).

## Privacy practices tab

**Single purpose:**

> Helps you play fantasy football on Sleeper and ESPN: live advice beside your draft
> board, and lineup, waiver, trade and league help for the leagues you open.

**Permission justifications** (the manifest asks for these and nothing else;
`tests/webstore.test.ts` fails if that changes without this list changing):

| Permission                                                                                    | Justification to paste                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| --------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `storage`                                                                                     | Keeps the extension's settings, the user's sign-in and the panel's layout on their computer.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `identity`                                                                                    | Sign in with Google: chrome.identity.launchWebAuthFlow opens Google's sign-in and returns to the extension.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| `activeTab`                                                                                   | When the toolbar button is clicked, shows help that fits the page it was clicked on (a draft room, a league page, or elsewhere).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `alarms`                                                                                      | Wakes the extension every few minutes to refresh the ESPN leagues the user has opened or drafted in (see "ESPN leagues kept up to date" in the settings page), so alerts and the Lineup and Waivers tabs stay current with no ESPN tab open. Only once the user has turned that on.                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| Optional permission `background`                                                              | Asked only when the user turns on the settings page switch "Also when no Chrome window is open", and given back when they turn it off. It lets Chrome start with the computer and keep running with no window, so the reads of leagues the user has opened go on while every window is closed. Never asked at install.                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| Optional host permission `https://lm-api-reads.fantasy.espn.com/*`                            | ESPN's data host. Asked only when the user turns on the settings page switch "Keep my ESPN leagues up to date when ESPN isn't open". With it, the extension's own background requests for a league the user has already opened carry their ESPN login automatically, so the league is read again without a tab. The login is never read, stored or sent to Handcuff. Read-only; at most 10 leagues, one request at a time. Turning the switch off gives it back. Never asked at install.                                                                                                                                                                                                                                                               |
| Optional host permission `https://lm-api-writes.fantasy.espn.com/*`                           | ESPN's host for lineup changes. Asked only when the user ticks "Let Handcuff set my ESPN lineup when I tap the button" on the settings page. Used only after the user taps "Set my lineup on ESPN" on our own site, here or on their phone, and confirms a list of every move: one request that moves players between the spots of their own team. It never adds, drops, claims or trades, and changes nothing the user did not confirm. For a change confirmed on a phone this computer asks Handcuff every few minutes, only while the box is ticked. The box also turns on the reading above, which checks the team before and after. The login is never read, stored or sent to Handcuff. Unticking the box gives it back. Never asked at install. |
| Host permission `https://ontheclock-production.up.railway.app/*`                              | Handcuff's own server: the extension sends it the draft's picks and gets the advice back.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| Messages from `https://ontheclock-production.up.railway.app/app/*` (`externally_connectable`) | Lets Handcuff's own website ask the extension for the lineup change the user confirmed there. Only the change's number is in the message; no other website can send one.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| Content scripts on sleeper.com, sleeper.app and fantasy.espn.com/football                     | Read the draft room as it happens (picks, teams, clock, auction bids) and, on ESPN league pages, the rosters, free agents, trades, transactions and standings the League page needs; show the panel beside the board. ESPN league pages also get a "Share past drafts" button; only when pressed, it reads the league's finished drafts, shows what sharing does and, if the person agrees, sends them to be saved.                                                                                                                                                                                                                                                                                                                                    |

**Remote code:** No, I am not using remote code. (All code is in the package; the
server sends only data.)

**Disclosure and agreement:** the settings page opens on first install, lists what is
read and sent, and nothing is read or sent until the person presses **Agree and
continue**. People who already had the extension see the same step once after the update.
Don't publish that update in the week before a draft.

**What each kind of data is for:**

| Read or sent                                                                 | Feature that needs it                                                                       |
| ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| Draft picks, teams, clock and bids (Sleeper and ESPN draft rooms)            | The panel's advice beside the board                                                         |
| ESPN league settings and earlier drafts, read in an ESPN draft room          | Pick predictions for that league's managers                                                 |
| ESPN rosters, free agents and projections                                    | Lineup and Waivers pages, alerts                                                            |
| ESPN trades, pickups, results and earlier seasons                            | Trade report card, trade analyzer, power rankings, playoff odds, rivalries, scouting report |
| Email address, when signing in with Google                                   | Your account and who is invited                                                             |
| A league's past drafts, only after "Share past drafts" and its own agreement | Better pick predictions, and showing the drafts back to the person who shared them          |

**Data usage** (tick these, and only these):

- Personally identifiable information: **yes** (an email address, for people who sign
  in with Google).
- Authentication information: **yes** (the sign-in session the extension keeps;
  never a Sleeper or ESPN password or cookie).
- Website content: **yes** (draft boards, rosters, weekly lineups and points, player lists,
  team names, team picture addresses, trades, pickups and standings on Sleeper and ESPN
  fantasy football pages; the
  privacy policy lists each read, and docs/DATA_MAP.md what the server does with it).
- "Report a problem" (optional, only when a person presses it): the text they write plus the
  page, app version, browser and window size shown above the Send button, and the account
  if signed in. It counts under what the ticks above already cover; the notice says so.
  Only the operator reads it, and it is deleted with the account.
- Usage notes: the server notes which parts of the app an account used on which day
  (no times, leagues or players; deleted after 35 days and with the account; no outside
  analytics). Before the first upload, check this against Chrome's current wording for
  "User activity" (today it names clicks, keystrokes, mouse movement and scrolling, none
  of which is collected) and tick it if it covers this.
- Not collected: health, financial and payment, personal communications, location,
  web history, user activity (clicks, keystrokes, mouse movement).

Then tick all three certifications: data is not sold to third parties; not used or
transferred for purposes unrelated to the single purpose; not used or transferred to
determine creditworthiness or for lending. Each one is true and the privacy policy says
so.

## Test instructions tab

Paste this, and type the access key in the dashboard where it says `ACCESS KEY`. Never
write a real key in this repository.

> 1. The settings page opens on install: read "What it reads" and press Agree and continue.
> 2. At the bottom open "I have an access key", paste `ACCESS KEY` and press Save. It says "Ready".
> 3. Open https://sleeper.com, start any NFL mock draft and pick a team: the panel appears at the right.
> 4. The ESPN league features need an ESPN fantasy football league of your own; see the store screenshots.
> 5. Settings: "Keep my ESPN leagues up to date" reads leagues you opened or drafted in with no ESPN tab; the box under it does so with no window open.
> 6. "Withdraw agreement" stops everything. The extension changes a league only when the user taps a button on our site that says so, here or on their phone (their own ESPN lineup), and confirms the moves.
> 7. Sign in with Google works for any Google account once sign-up is open; until then use the key.

Attach a picture of the League page on the website with the instructions, for step 4.

## Distribution

- **Visibility:** _Unlisted_ while it is invite-only: anyone with the link can install
  it, it doesn't show in search, and the server still lets in invited people only.
  Switch to _Public_ when sign-ups open.
- **Regions:** all, or the United States only (Sleeper and ESPN fantasy are US
  products). Either works; the US only is the smaller promise.
- **Pricing:** free.

## A new version

1. Bump the version in **both** `clients/package.json` and
   `clients/src/extension/manifest.json` (a test fails if they differ; the store
   refuses a version it already has). Merge.
2. Upload the zip: by hand (developer dashboard, the item, **Package**, **Upload new
   package**, the zip from the merge's **chrome web store** run), or from GitHub (below).
3. **Submit for review.** Reviews usually take from a few hours to a few days. Chrome
   then updates every install by itself.

Don't publish in the week before a draft you'll use it in: a bad version can't be
taken back faster than a review (the dashboard can roll back to the previous version,
which also takes a review).

### Releasing from GitHub

The first version must be uploaded by hand in the dashboard (the API can't create an
item). After that, **Actions**, **chrome web store**, **Run workflow** (on `main`)
uploads the new zip as a draft, and with **publish** ticked submits it for review. It
needs, in a GitHub environment named `webstore` (**Settings**, **Environments**):

- secrets `CWS_CLIENT_ID`, `CWS_CLIENT_SECRET` and `CWS_REFRESH_TOKEN`: a Google Cloud
  OAuth client (Desktop app) and a refresh token for the Chrome Web Store scope
  (`https://www.googleapis.com/auth/chromewebstore`), made with the Google account that
  owns the developer account (it needs 2-step verification on); Google's guide:
  https://developer.chrome.com/docs/webstore/using-api;
- variables `CWS_PUBLISHER_ID` (the developer dashboard's publisher id) and
  `CWS_ITEM_ID` (the extension's id in the store).

Without them the workflow builds and checks the zip and stops there.

## Open items before submitting

These are the operator's decisions; nothing in the code waits on them except where
said.

1. **The security review's list** (docs/SECURITY.md, "Before anyone else gets
   access"): `ONTHECLOCK_DATA_KEY` and `ONTHECLOCK_IMPORT_SALT` set, every High
   finding fixed, the dependency audit re-run. A store listing lets anyone install the
   extension, so this comes first even while the server is invite-only.
2. **A developer account.** The Chrome Web Store charges a one-time registration fee
   (US$5 when this was written) and asks for a name to publish under; the account's
   email is shown on the listing unless a separate contact email is set. Only the
   operator can make it.
3. **A contact address** for privacy requests and support: the privacy policy's
   `REMOVAL CONTACT` placeholder and the terms' `OPERATOR` placeholder
   (`clients/src/dashboard/privacy/index.html`, `clients/src/dashboard/terms/index.html`)
   say where it goes. The store also asks for a support email.
4. **Data licensing.** Handcuff reads data it doesn't own: Sleeper's public API
   (drafts, players, projections from `api.sleeper.com`, trending adds), ESPN's draft
   rankings and league data (read in the user's own browser), and NFL player names.
   Sleeper's API terms ask for credit (docs/CAPTURES.md); what they allow for
   commercial use hasn't been checked. ESPN's endpoints are unofficial and come with no
   API terms of their own. Free and invite-only is the lowest-risk use; before a
   **public** listing, and certainly before charging, read Sleeper's API terms and
   ESPN's site terms (or ask a lawyer) and decide. FantasyPros rankings are not used
   (docs/SNAPSHOTS.md).
5. **The terms of use and privacy policy are plain-language drafts**, not legal advice.
   The terms name no governing law or venue; add one (your state) if you want it, and
   have both read by someone qualified before charging money.
6. **Sign in with Google from the store's copy.** The store gives the extension a new
   id. Add it to Railway's `ONTHECLOCK_EXTENSION_IDS` next to the unpacked one
   (`cjmjobcinpmnllffdhhbledmoggcebai,<store id>`), or sign-in from the store's copy is
   refused. No change at Google is needed (the redirect goes through the server).
7. **The trademarks.** The listing names Sleeper and ESPN only to say what it works
   with, uses no logos, and says it isn't affiliated. Keep it that way; the store
   removes listings that look like they come from another company.
8. **The public health page** (security review I2): fixed in code (PR 257): with
   `ONTHECLOCK_STATUS_TOKEN` set on Railway (and `OTC_STATUS_TOKEN` in GitHub's secrets,
   MONITORING.md "The status token"), `/healthz` shows no details to the public. Check
   the token is set before a _public_ listing.

## Checklist for the operator (12-21)

Everything that can be done without your accounts or money is done: the store build and
its checks run on every merge, the listing text, permission answers and pictures are
above, the privacy policy and terms cover the League page's data, and the self-delete
page works. What is left is yours, in this order (backlog issues in brackets):

1. Set the Railway secrets: `ONTHECLOCK_DATA_KEY`, `ONTHECLOCK_IMPORT_SALT`, the status
   token [#216].
2. Pick the removal-request address and put it in the privacy policy and terms
   placeholders [#217, #218].
3. Decide on a developer account and its one-time fee [#221].
4. Read Sleeper's API terms and ESPN's site terms, and have a lawyer glance at the legal
   pages, before a _public_ listing [#222]. An _Unlisted_ listing for invited people
   needs less.
5. After the first upload, add the store's extension id to `ONTHECLOCK_EXTENSION_IDS`.
6. Just before each upload, make an access key for the reviewer, type it in the Test
   instructions tab, and remove it once the review is over. Keep the server up during
   the review, and have 2-step verification on for the developer account.
7. The pictures show the draft panel only. If you want the League page in the store,
   run `npm run build && npm run store:images` after adding a shot to `SHOTS` in
   `clients/scripts/store-images.mjs`; the existing five are still accurate.
