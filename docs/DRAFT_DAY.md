# Draft day: if the server is down

One page for a person in a hurry. The server on Railway is the normal way. If it is down
on draft night, this PC can take over in about a minute. Measured on a 4-core machine,
joining an ESPN snake draft at pick 41: server answering 2.5 s after the program starts,
advice with pick odds for the pick on the clock at 5.6 s; with Sleeper down too, advice
at 6.2 s from the saved copy of its projections.

## The day before

1. Open Windows PowerShell in the repository and run `.\deploy\draft-backup.ps1`
   (no options). In under 90 seconds it says **Ready** or the one thing to fix. It
   starts the server on a spare port, reads Sleeper's projections once so a copy is
   saved in `data\draft-backup\kept`, and stops it. Run it again after any new models
   arrive, and again the day before the draft: an old saved copy is not counted as
   fresh. Before spring or summer Sleeper may not have published projections for the
   coming season yet; then it says so (or says Ready with an OLD copy, naming its date),
   and trying it that early is only a rehearsal.
2. Print the cheat sheet (`/app/cheatsheet/` on the server). It works on paper whatever
   happens to any server. No printer: on your phone, make the sheet, press **Keep on this
   phone**, and on draft day open it once to check; with no signal, open Handcuff and tap
   **Open your cheat sheet**.
3. Save your notes: on the Prep page, My list, press **Save my notes to a file** and keep
   the file (on an iPhone, Save to Files). The tags and notes you typed by hand are the one
   thing on the server that can't be made again if its disk is lost. After a loss, make a new
   account, open My list and press **Load notes from a file**.
4. Join a mock draft on ESPN for a few picks, then look at the Get ready list on the
   Board: it says when your computer last read a draft room. If it says
   none was read, run **Check my setup** in the extension and try another mock now, not on
   draft night.
5. **No merges on draft day.** A merge to main deploys automatically (the server is
   restarted and drafts under way are waited for, but don't test it). On GitHub:
   Actions, "deploy", the **...** menu, Disable workflow. Enable it again afterwards.

## If the panel stops

1. Wait 30 seconds. The panel reconnects by itself when the server comes back.
2. Still nothing: on this PC run `.\deploy\draft-backup.ps1 -Action Start` and **leave
   the window open** (closing it stops the server). If it says port 8000 is used, run it
   again with `-Port 8001` and use that number below.
3. Do the three steps it prints:
   1. Extension, Settings, "Another server, or an access key": Server address
      `http://127.0.0.1:8000`, Access key **empty**, Save.
   2. Reload the draft tab (F5). The room sends the whole board again, so picks made
      so far are not lost.
   3. After the draft: clear the Server address box, Save, and sign in again.

The PC server listens on this PC only (`127.0.0.1`): nothing outside it can reach it. It
runs without accounts, keys or any secret.

## If the panel can't read the room

The server can be fine while the draft room can't be read (ESPN changed how its room sends
picks, or the draft is held in person). The advice then stops, and nothing on the PC fixes it.
Enter the picks yourself:

1. Open `/app/practice/` (on the PC server: `http://127.0.0.1:8000/app/practice/`).
2. Choose **I enter every pick**, then your league (Settings, a Sleeper league, or an ESPN league
   the extension sent) and your draft spot. Start. It is for snake drafts only.
3. For every pick, in the real draft's order: type part of the name and press **Enter**. The line
   under the box says who Enter will take before you press it; the line above says whose pick it
   is ("4.07, Team 6"). To catch up from the start, it is the same box, over and over. On a phone,
   tap the player instead.
4. A wrong pick: **Undo** takes back the last one (repeat to go further back). Someone the list
   doesn't have: **Someone not on this list** fills the pick. If the page and the server disagree
   about the board (a second tab, a lost answer), the pick is refused and the board is shown as
   the server has it.
5. The panel beside the box is the live one (advice, who lasts, opponents), on the board you
   make. The advice equals what the live draft gives for the same picks.

If the panel stays **Behind** for 20 seconds, it offers **Go on by hand** (phone page and
extension; snake drafts and auctions). It opens the Practice page in a new tab with the board
the server already has, every pick or sale so far included, so only the next ones are typed. The live
draft keeps running in the first tab, so nothing is lost if the feed comes back. The picks
entered after going on are not kept in the browser (the page says so): after a server restart,
press the button again. Pressing it twice makes a second copy of the board as it was.

A league whose draft order isn't set yet is refused (use Settings and your draft spot).
Kept players and traded picks are read from the league, and you can type kept players in above
Start. The clock skips the picks kept players cost, so don't enter those.

If the app never followed the draft (a new computer, another site, a draft in a sheet), press
**Paste picks** under the name box, paste the picks so far, check them and add them in one go.

The browser keeps your picks until you drop them (it asks first). If the server restarts or
forgets the draft, the page offers **Start again from your N picks** at once, or after a reload. Starting a practice draft never ends a draft you are entering by hand.

In an **auction**, pick "I enter every pick" the same way. Type who is up and press Enter: the
page says what he is worth to you and the most to bid. Then type the winner (a name or team
number, or tap the team) and the price, and press Enter. **Fix** changes an earlier sale, **Undo**
takes back the last one, and the browser keeps the sales if the server forgets the draft. The
panel shows a $1 high bid for the player up, since the page doesn't follow the bidding.

## What the PC server can't do

- The phone page: it needs a server both devices can reach.
- The News button on the pick card: the headlines are kept by the Railway server. Nothing
  else about the advice changes without it.
- Anything tied to your account: prep-board notes, your leaguemates' past drafts.
- Advice if Sleeper is down **and** `Check` never saved a copy of its projections (pick
  odds and the board still work). That is why `Check` is the day before.
- It uses the newest models folder the server can read, the same one `Check` reported;
  a folder that can't be read is passed over and named.

## Rolling the server back instead

If the server broke after a deploy, rolling back is quicker than the PC: Railway keeps
the old image for only 24 hours on the free plan (72 on Hobby). See "Roll back by hand"
in [DEPLOY.md](DEPLOY.md#automatic-deploys).

Its first real run on the owner's PC is a step in the July rehearsal (issue #244).

## After the draft: "Did we call it?"

When a followed snake draft ends, the server goes through its picks once more and counts how many
of the other teams' picks were among our first three names just before they were made, beside the
next three players by average pick who fit the team (`backend/src/ontheclock/called.py`). The card
is in the draft's **Report** tab on the website, for the account that followed it.

- It waits while any draft is under way, then takes about 2 seconds of computing for 12 teams and 16
  rounds (measured 29 December 2026), with half a second of rest after each round.
- Only picks made since the server began to follow are counted: after a restart in the middle, the
  card says from which pick on. Your own picks, kept players and picks Sleeper says it made for
  someone are left out; ESPN doesn't say, so there they count.
- No card: an auction, a dynasty or practice draft, a draft whose models changed on the way, or one
  followed without an account.
- The totals over all drafts are on `/admin/usage`.

## Away from the screen

On the live draft page, the bell beside the clock has **Voice**. It says when you are two picks
away, that you are on the clock (with the best pick) and that ten seconds are left. Choosing it
says one sample sentence. Keep the screen on: a locked phone says nothing, and an iPhone needs
one tap on the page after a reload before it will speak.
