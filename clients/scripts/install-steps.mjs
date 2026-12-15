// The install steps that go in the extension's zip (scripts/package-extension.mjs).
// Plain text with Windows line endings, so Notepad shows it right too.

/**
 * @param {string} version the extension's version
 * @param {string} folder the folder in the zip that holds the extension
 * @returns {string}
 */
export function installSteps(version, folder) {
    return `OnTheClock ${version}: how to install
======================================

OnTheClock is a draft helper for fantasy football on Sleeper and ESPN. It works in
Google Chrome (or Microsoft Edge, Brave and other Chrome-based browsers) on a computer.

Install (about two minutes)
---------------------------
1. Unzip this file. Keep the "${folder}" folder somewhere it will stay, such as
   Documents. Chrome runs the extension from that folder, so don't delete it.
2. In Chrome, go to chrome://extensions (type it in the address bar).
3. Switch on "Developer mode" (top right).
4. Click "Load unpacked" and choose the "${folder}" folder (the one with
   manifest.json in it).
5. OnTheClock's settings page opens by itself. Sign in with the Google account you
   were invited with (or enter the access key you were given), then click
   "Check my setup". It should say "Ready".
6. Optional: click the puzzle piece next to the address bar and pin OnTheClock, so
   its button is always there.

Use it
------
Open your draft room: a Sleeper draft page (sleeper.com/draft/nfl/...) or your ESPN
league's draft room. The panel appears on the right side of the page. On Sleeper,
choose your team in it the first time. A mock draft is a good way to try it first.

Not working? Click the OnTheClock button in the toolbar on the page you're on: the
settings page says what's wrong and what to do.

User guide: https://ontheclock-production.up.railway.app/app/guide/
Privacy policy: https://ontheclock-production.up.railway.app/app/privacy/
Terms of use: https://ontheclock-production.up.railway.app/app/terms/
See or delete your data: https://ontheclock-production.up.railway.app/app/account/

Updating to a new version
-------------------------
Unzip the new version, replace the old folder's contents with the new folder's, then
on chrome://extensions click the round reload arrow on OnTheClock. You stay signed in.

Removing it
-----------
On chrome://extensions click "Remove" on OnTheClock, then delete the folder. To delete
your account and everything kept for it too, open the "See or delete your data" page
above and sign in first.

Good to know
------------
- Chrome may warn about "developer mode extensions" when it starts. That's expected
  for an extension installed this way; choose to keep it.
- Your Sleeper and ESPN logins stay in your browser. OnTheClock never sees your
  passwords.
`.replace(/\n/g, "\r\n");
}
