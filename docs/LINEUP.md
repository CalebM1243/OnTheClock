# Lineup advice with win odds

The League page's **Lineup** tab (`/app/league/`): the chance your lineup beats this
week's opponent, empty or injured starters, the changes to make, and a riskier or safer
player when that really raises the chance. Handcuff
changes your league only when you tap a button that says so (see
"Setting an ESPN lineup from here").

## What it shows

1. The chance your set lineup wins, and the chance with the changes below.
2. **Do now**: empty slots, players ruled out and players projecting nothing (byes). A Questionable player ESPN projects at 0 while Sleeper has a number says so in a note ("Questionable, ESPN projects 0, Sleeper 16.7"); he counts 63% of Sleeper's number until the inactives are out (#932; not measured for these few players, consistency rather than a gain) and all of it once they are out and Sleeper was read after them (#809). He is an ordinary starter, not a hole.
3. **Changes to make**: from your set lineup to the one with the most projected points,
   as start/sit pairs that can each be seated, keeping positions together. When a starter
   has to move to another slot to make room, the step says so. A change worth under 0.05
   points is not suggested, and small ones are left to "Close calls" (below).
4. **More upside / safer**: the one swap that raises the win chance most, only when it
   raises it by at least 0.5 points of percent and the player coming in projects no more
   than the one going out. Usually there is none.
5. **Close calls**: up to four swaps that would cost the least, with each player's range.
   The changes too small to act on come first there. The others never bring back a player
   a listed change (or a hole fix) just benched, and never cost more than 3.0 projected
   points (`CLOSE_CALL_COST`: a judgment about what "close" means, not a fitted number).
   The riskier or safer pick also never brings back a benched player. With nothing left
   the heading is not shown.
6. The best lineup.

On a phone, 2 and 3 stand in one card, "Do now", and 4 and 5 are closed lines under "Other
options", after the best lineup.

Each empty-or-injured fix and each change says "Before Sun 12:00 PM": the first
kickoff, in your time zone, that locks a player in it (nothing when the week's schedule isn't
known; a saved copy or Sleeper's kickoffs stand in while the file can't be read, docs/ALERTS.md). An ESPN league with a set lineup also says when the extension last read it, since a change made on ESPN
after that isn't seen.

Each row of the best lineup says when he plays; while the schedule isn't known, that is left out.
Before kickoff it shows the projection over its likely range (or "on bench" for one to put in),
while he plays his real points over the final score they point to ("proj 20.3"), and after his game only his points. With an ESPN read
that is older than his game the row says "locked", not "playing".

**Both lineups.** "See both lineups" on the matchup card (This week and Lineup) opens your set
lineup beside your opponent's, one row a slot, with each team's bench in a fold. It shows the
week the Lineup tab already read (`GET .../lineup/matchup`) and gives no advice. A team
whose lineup wasn't sent is shown with its best lineup, and the page says so.
With no opponent (a bye, a guillotine league) there is nothing to open.

**Just now** (issue #2007). Under the score on This week, while games are on: what changed for
a starter of yours or of your opponent's, newest three, with "Show all". The server compares
two reads of the week's stats it already makes (`lineups/moments.py`) and says only what the
difference proves; the points are the change in the league's own scoring, and lines worth
under 2 points are left out. A count that goes down takes the old line with it ("Taken
back"). It starts when someone is looking: the first read, and the first after five quiet
minutes, is a starting point, and a restart loses the list. It is `moments` on your own
matchup answer (`api/moments.py`); an ESPN league has it only with our running count.

**Every game of the league** (issue #2005). A tap on a score in "Around the league" opens both
lineups of that game, and "Previous game" and "Next game" step through them, yours first
(`both-games.ts`). The same route takes `team`, a team's number: the answer is that team's
game, from the week already read (`side_by_side.py`, `of_team`), and 404 for a team that isn't
in the league. A game that isn't yours is shown and never advised on, under its teams' names.
The page keeps one answer a game while it is open and reads again only the one on screen. For
ESPN a rival's lineup is as old as the last read, and the page says when that was.

A player in an IR slot who is projected to play (and whose game hasn't started) is named
in a note: he is left out of these lineups until he is moved off IR (the Waivers tab counts
him as coming back).

Once games start, see "During the games" below.

A Questionable player is shown at what the advice counts him for, with his number if he plays
beside it: "10.5 (Questionable, 16.7 if he plays)", or "(16.7 if he plays)" when the tag is
already printed beside his name. The Waivers tab prints the same numbers and no longer has its
own Start/Bench column; it points here.

## Whom each player plays (issue #2947)

Each row of the lineup, Both lineups, the free players and All players names the player's
opponent that week ("vs" at home or on neutral ground, "at" away), from the schedule the
pages already read for kickoffs. A bye, or a week whose schedule isn't known, leaves it out.
From week 4 a mark follows for QB, RB, WR and TE: that defense's place in "What defenses give
up", shaded for the ten that give up most and the ten that give up fewest, with an arrow so
color isn't the only sign. It only describes games played: the projection already counts the
opponent, and no number or order changes. On a phone the mark is left out where it would make
a row taller.

## Making the changes on the league's site (#2003)

The page changes nothing by itself. In a Sleeper or ESPN league with a player to start, the
button under the changes is "Set it on Sleeper" (or ESPN). It lists the moves in an order
that can be followed one by one (a swap that needs another starter to move first is split
into both), with "Copy the moves" and one button that opens the league. The Waivers tab does
the same for pickups. Code: `clients/src/league/hand-steps.ts`, `HandOff.tsx`.

On coming back to a Sleeper league the page reads again at once and after 5, 15 and 30
seconds (never while hidden), and ticks what it sees. Those reads add `refresh=true`, which
reads rosters and matchups past our own kept copy and Sleeper's, and stays on for ten
minutes after the list is opened so an older copy can't bring back old advice. An ESPN league
changes only when the extension next reads it, so the list says so.

## Setting an ESPN lineup from here (#2010, switched off)

With the switch `espn_lineup_write` on for the account and the browser extension in the same
browser, the list of moves of an ESPN league also has "Set my lineup on ESPN". Without
either, and on a phone, the list is as above. Lineup spots only: it never adds, drops, claims
or trades, and never touches injured reserve.

1. The first time, the page shows the operator's note and "I agree". The note is a setting of
   the server (`ONTHECLOCK_ESPN_LINEUP_NOTICE`), not of this repository; without one there is
   no button. A changed note asks again.
2. The extension's settings page has a box for it, and Chrome asks for the host that takes the
   change only then. The box also turns on "Keep my ESPN leagues up to date", which tells whose
   team it is and reads the team before and after; turning that off turns this off.
3. The page sends the server the steps. The server makes the moves from its own last read of
   the team, with ESPN's slot numbers, and keeps them as one change (`lineups/espn_orders.py`,
   `lineup_orders.py`, `api/lineup_orders.py`). The page lists every move and asks for a yes.
4. After the yes the page tells the extension the number of the change and nothing else. The
   extension gets the change with its own sign-in, reads the team from ESPN, and stops when the
   week, any player or any spot is not as it was, when a named player's game has started, or
   when a spot isn't one he may fill (`lineup-write.ts`, which comes with the extension part).
5. It asks the server for leave, which is given once and not after ten minutes, and sends all
   moves in one request (`espn-write.ts`, the only file that may). It never sends
   again by itself.
6. It reads the team again, up to three times, and only a read that shows every move is
   "Done". Anything else is "Check your lineup on ESPN".

"Undo" makes the reverse change and goes through steps 3 to 6 too. The page `/admin/usage`
counts the changes that were made, refused and unanswered.

Before the switch is on for anyone:

* The owner supplies the note.
* One real swap and its Undo in the owner's own league, with the owner there: ESPN's format was
  worked out without sending anything, so this is the first time it is really tried. Check that
  ESPN takes a request that comes from an extension, and a team with two managers. Also with someone else signed in to ESPN in that browser: it must
  refuse and change nothing.
* `ONTHECLOCK_EXTENSION_IDS` has the Web Store copy's id, or the page can't find that copy.
* The store's listing has the new host's reason (docs/STORE_LISTING.md).

Then `owner` for a few weeks, and wider only while the count of refused changes stays low.

## Ordering it from a phone (#2011, switched off)

Needs `espn_lineup_phone` on as well as `espn_lineup_write`; each of them stops it, also for an
order a computer has taken and not started. In a browser without the extension the same button
then sends the order to the person's computer. Code: `api/phone_orders.py`, `lineup_orders.py`,
`league/espn-way.ts`.

1. Before the tap the page says whether a computer has asked for work in the last ten minutes.
   If not, "Open ESPN" stays the main button.
2. After the yes (`.../send`) the order waits at most 15 minutes, and never past two minutes
   before the first kickoff of a player in it. The server's clock alone decides. One that ran
   out is dead, whatever wakes up later. "Take it back" ends one that hasn't started.
3. The extension asks for work (`/espn/lineup-orders/next`) every minute while a game starts
   within three hours, somebody has the page open on a phone, or an order waits; every five
   minutes otherwise. It names the leagues it can change. The first computer that asks gets the
   order with a secret, and only that one can start and end it. If it hasn't started it after
   90 seconds, another may take it, and the first no longer can.
4. The change itself is steps 4 to 6 above, unchanged.
5. A newer order for a league takes the place of a waiting one, never of one being made. A
   started one with no word after four minutes is "we can't tell".
6. An order that fails, runs out or can't be told goes to the person's phones as an alert,
   several at once in one message. One taken back or replaced doesn't.

**Several leagues.** With two or more ESPN leagues that have a change, Your leagues has "Set 2
ESPN lineups": every move by league, one yes, one order a league, a result for each
(`league/EspnSetAll.tsx`). A league with a move marked done by hand is left to its own page, and
so is the first time (the note, and allowing it in the extension).

Chrome must be running on the computer. It opens to people together with #2010 or after it,
never before.

## A spot nobody on the bench can fill (issue #943)

"No one on your bench fits" now continues with the free player the Waivers tab
lists for that spot: "Free now: Cam Ward (QB · TEN)." (he can be added now) or "Put in a
claim for Cam Ward (QB · TEN)." (only claimed), with a button "See the pickup on Waivers".
Each open spot gets the next move the Waivers answer lists whose position fits the slot
(a flex takes a running back, receiver or tight end; a superflex also a quarterback), who
counts above 0 this week (the gain covers four weeks, so a listed player can be out or on a
bye now: `counted` when set, else `projected`), whose game hasn't started and who no earlier
spot was given. If that one can only be claimed the page says "Put in a claim for" him; the
phone message skips him and looks further, since it names only players who can be added now.
A player who can't be added today or can't be told is passed over like one who scores
nothing; nobody is named when none is left. The Waivers
answer is read only when such a spot exists, so every other visit makes no extra request;
while it loads or if it fails the page shows today's sentence and the button. The same
rule, `cover_for` in `alerts_push/cover.py`, names him in the phone messages
(docs/ALERTS.md); `clients/src/league/cover.ts` is the page's twin.

On This week such a spot and its pickup are one row (`joinPickups` in `this-week.ts`): the
pickup's own row in the spot's place, with "Fills your QB spot. Start him after you add him."
The spot stays a row of its own when the pickup isn't one This week lists, or has to wait for
another pickup.

**Who is free and still plays (#2571).** When the Waivers advice has no move for such a
spot and some of the week's games have kicked off while others haven't, the Lineup and
This week pages name the free player at that position with the most points this week whose
game is still to come and who can be added now (not on waivers), and link to the Waivers
list of that position with "Still to play this week" switched on. It names who is free, not
whom to take: no gain and no suggestion. Best ball and guillotine leagues, and leagues with
adds off, have no line. Each free player carries his kickoff and state (`ahead`, `started`,
`bye`, `unknown`) from the schedule, and the list shows points only for a game still to come.

**The whole move (#3074).** Under that pair the row says who makes room, from one rule
(`league/spot-move.ts`) that This week, Lineup and Waivers share. Nobody goes where the
roster has an open place. A player to injured reserve is named where that makes the room.
Otherwise the player leaving the spot is named when he is on a bye or out, isn't locked, and
no listed pickup already drops him; for positions other than kicker and defense only when the
free players' list would drop him anyway, so a star on a bye is never told to go. In every
other case the row says "Drop someone who has not played yet." While a spot has no fix and no
listed pickup, the Waivers card begins with the same row, read from the lineup the device kept.

## Changes too small to act on

* When all the changes together promise **under 1 point** and no starter is empty, out or on
  a bye, the tab says "Your lineup is fine" and lists those swaps under "Close calls".
* When they promise 1 point or more, a single change under 0.5 points goes to "Close calls",
  unless the others can't be seated without it. If that would hide every change, all are
  listed.
* A hole is always shown, whatever filling it is worth. Guillotine leagues use the same
  limits, on points.
* The best lineup, the points and every chance are worked out as before. The riskier pick
  and the other close calls are measured from the lineup you'll have after the listed changes.
* No lineup set, or one that can't be seated as sent, is never called fine.

The measurements behind this are in "Small changes" below.

## Guillotine leagues

A guillotine (ESPN Knockout, Sleeper Chopped) league has no opponent: the week's lowest score is out. There
the tab shows the chance to **survive the week** where the win chance goes, empty or injured
starters first, the changes (each with its change in survival chance), a riskier or safer
player by the same 0.5-point floor, and every living team's chance of going out. A team
that is already out is told so and gets no advice. Which league is a guillotine league, and
who is still in, comes from `waivers/elimination.py` (ESPN) and
`waivers/elimination_sleeper.py` (Sleeper).

* Each rival plays its set starters (its best lineup when they weren't sent). If one has a
  hole, a second number says what my chance is once they fill it.
* A team is lowest with the chance that every other living team beats its score, averaged
  over 4,000 evenly spaced points of its own bell curve (`lineups/survive.py`). Nothing is
  random, and two teams give the ordinary win chance.
* A player's variance is held to at most 10 times his projection here. Otherwise somebody
  projected under a point could read as worse than an empty seat.
* The scores are the same model as the win odds below.

**Checked on real seasons (22 December 2026):** 290 finished 2025 Sleeper Chopped leagues,
4,068 league weeks, each living team's set starters. The five groups and the 4-point limit are
issue #554's, fixed before the check. The odds are honest:

| Said | Teams | Said, average | Went out | Gap, 95% range |
|---|---|---|---|---|
| under 10% | 23,042 | 5.1% | 5.2% | -0.4 to 0.5 |
| 10-20% | 8,739 | 14.0% | 14.8% | -0.2 to 2.0 |
| 20-30% | 2,711 | 24.2% | 24.0% | -2.1 to 1.7 |
| 30-45% | 1,364 | 36.1% | 34.5% | -5.1 to 1.9 |
| 45% and up | 849 | 61.2% | 60.2% | -5.7 to 3.9 |

They beat "every team is equally likely" (log loss 1.83 against 2.03 a week), and making them
bolder or more careful would not help. Limits: one season, and Sleeper's saved weekly
projections, which show nothing for a player who did not play. Giving those players their last
projection instead left the odds as honest.

## Method

Code: `backend/src/ontheclock/lineups/` and `backend/src/ontheclock/api/lineup.py`.

A player projected `m` points has variance `max(2, a + b*m)` (nothing when `m` is 0):

| Position | a | b |
|---|---|---|
| QB | 50 | 0.6 |
| RB | 3.6 | 4.4 |
| WR (and unknown) | 6.7 | 3.9 |
| TE | 0 | 4.5 |
| K | 22 | 0 |
| DEF | 11.3 | 3.3 |

The chance to win is the normal curve of the gap in projected points over the square root
of both lineups' variances added up. Teammate links were measured and add nothing. The
range shown is the 10th to 90th percentile: a normal curve for QB and K, a gamma curve
(which leans upward) for the rest.

The search is bounded: at most starters times bench single swaps.

## During the games

Once a game has kicked off (nflverse's schedule), its players are locked: they keep their
slot and are never suggested in or out. What they have scored counts as it stands. In a
game still being played, the projection and variance are multiplied by the share of the game
left, taken as 195 minutes from kickoff, and the page calls the odds rough.

A game is over when Sleeper's scores feed says so, two minutes later so that the last
points are in (`lineups/game_ends.py`). Without the feed it is over four hours after
kickoff: most end an hour before that. A game the feed says is far behind its usual time,
such as after a weather delay, counts by the feed's own clock, and one it says is postponed
is still to be played. An ESPN read from before a game's end keeps the game as it was then.

* Scores: Sleeper's `players_points` in the week's matchups; ESPN's actual stats in the
  extension's read, so they are as old as that read (open the league page on ESPN for newer
  ones). Without them, started players stay locked and the page says scores aren't included.
* **Who is still to play** (issue #1718). With three or fewer left on each side the card
  names them ("Still to play: J. Williams. Theirs: J. Gibbs."); the server sends the names
  from the same count (`left_names`, `opponent_left_names`). Both lineups on a phone puts
  the rows still to play first once half the rows are done.
* **Minutes left** (Sleeper leagues, and ESPN leagues while the scores are our count). Four players in the fourth quarter are not four who
  haven't kicked off, so the card says how much football each side still has: "4 of yours
  (142 min) and 5 of theirs (300 min) left.", or after the names "Minutes left: 23 yours,
  60 theirs." On a phone it is one line, "142 min yours, 300 theirs left". A player counts 60 before his kickoff, what the real game clock leaves once
  his game is on (19 at "Q3 4:12", 30 at the half, the clock itself in overtime) and
  nothing once it is over (`minutes_left` in `lineups/game_clock.py`, `side_minutes` in
  `api/lineup.py`; sent as `minutes_left` and `opponent_minutes_left`). A side with a
  game on and no clock read has no total, and the card then says the counts alone.
  Shown only: no chance or advice reads it.
* **An ESPN league between two reads: our own count.** ESPN's numbers reach the server only
  when the browser reads the league there, so its scores used to stand still from one visit
  to the next. Now, once a read is two minutes old and a game has started, the server counts
  the points itself (`lineups/espn_count.py`, switch `espn_count`): each player is matched to
  Sleeper's (a defense by its club), his stats of the week come from the same half-minute
  read the stat lines use, and each stat is multiplied by what the league's own rules pay,
  with points allowed and yards allowed paid in ESPN's bands from the raw numbers. Only
  players whose game had not ended at the read are counted; the rest keep ESPN's number.
  Checked against ESPN's own points for one real league over three weeks of 2026: all 88
  players who played came out within 0.05. The answer says so (`live.counted_since`, the
  time ESPN was read), the card carries an "Our count" tag, "About these numbers" opens
  with the sentence, and the page then reads every half minute as it does for Sleeper, with
  the stat lines, game clocks and minutes left. Nothing is counted, and the read stands as
  before, when the count could be wrong without our knowing: the rules weren't in the read,
  a rule that pays can't be read (other than the one-point safety), a starter on either side
  has no sure match, or a row can't be read. A game in progress can differ from ESPN for a
  moment and a stat correction moves both; ESPN's numbers replace ours at the next read.
  Each read checks the count against ESPN's points for games already over (30 minutes or
  more): two players over 0.5 off, or one among fewer than five, and the league gets no count
  until a read matches. `/healthz` says how many leagues were checked and off (`espnCount`).
  Yahoo leagues are not counted.
* **An old ESPN read on a phone** (issue #1716): the card's tag says "Scores from Sat 7:20
  PM" ("Last read Sat 7:20 PM" when nothing had scored by then), and the full sentence is in
  "About these numbers" instead of in the card.
* **An old ESPN read** (issue #811). A starter's game that kicked off after the read has
  no score in it. The page then says "Games have started since ESPN was read (Wed 7:10
  AM), so their scores aren't counted. Open the league on ESPN on your computer to see
  them." and draws no "So far" line when no counted score is real; when some are (a visit on
  Sunday evening, looked at on Monday night) it shows "So far, as of Sun 6:10 PM". The odds
  stay, labelled as leaving those games out, and no margin is quoted. "Players still to
  finish" counts from the schedule and the clock now, not the visit. A visit after the last
  kickoff so far, and Sleeper leagues (their scores are live): as before.
* **The chance through the day** (This week's score card). Issue #1506 kept the first chance
  a device saw today and said "up from 58% at noon". Every later look is kept too
  (`league/chance-seen.ts`, `looksToday`: at most one every 25 seconds, a chance that
  hasn't moved stretches the last look, 240 at most), and the card draws them as a line
  under the bar once there are three looks over ten minutes with a move of 3 points
  (`league/ChanceLine.tsx`): time across, 0% to 100% up, a hairline at the even chance,
  a dot at the newest look. Where nobody looked for ten minutes the line is dotted and
  faint, a straight guess between two looks; nothing is made up for those minutes. Under
  it: "Low 31% at 12:40 PM · high 78% at 2:37 PM". After the last game it ends at
  100%, 0% or even. It is the device's own memory, like #1506: another device has its own
  line, and the server keeps nothing. The Lineup tab's small card keeps the looks and
  draws no line.
* **What a player did** (Sleeper leagues). A row on Lineup, This week and Both lineups says
  what its player has done once his game has started: "19 car, 104 yds, 1 TD · 3 rec, 23
  yds", "22/31 pass, 248 yds, 2 TD", "2/2 FG, 3/3 XP", "10 pts allowed, 3 sacks, 1 takeaway". The
  sentence is the player view's (`waivers/player_games.py`, `stat_line(short=True)`: no
  targets and no snaps on a row), made from Sleeper's week stats, which move during games
  (checked on 27 Dec 2026). `lineups/stat_lines.py` reads that feed once for the whole
  server, however many pages are open, and keeps it 30 seconds. A read that fails or takes
  over 3 seconds shows the last good one for up to 3 minutes, then no sentence; the
  scores and the advice never wait for it and never use it. It is asked only once
  somebody in the matchup has points. Both lineups on a phone shows the first part only
  (two columns share the width). ESPN and Yahoo rows have none: their reads carry no
  stats. Switch: `stat_lines` in `features.py`.
* With fewer than 6 players left on both sides together, a bell curve is poor, so the
  matchup is worked out from each player's own score curve on a fine grid. Nothing is
  drawn at random: equal players give equal odds, so luck can't suggest a swap.
* A game isn't taken as finished until 4 hours after kickoff (overtime).
* Once games have started, a team whose lineup wasn't sent means no odds.
* A change that would add projected points and lower the chance is not suggested. A late
  swap needs the same 0.5-point gain as before kickoff.
* Without the schedule the answer is the one from before the games, and the page says so.
* Best ball: nobody is locked, and the points so far are those of the best lineup of
  what has been scored, bench players included, for both teams. It isn't "Final" while
  anyone on either roster still has to play. There are no lineup alerts, not even
  "couldn't check".
* Before the first kickoff nothing above applies.
* ESPN leagues that start defenders: their statuses are Sleeper's when it has news since the
  ESPN read, as for everyone else (issue #1692), on the pages and in alerts. A defender is
  found by his ESPN id, else by the same name at the same club when exactly one man fits;
  otherwise he stays as ESPN said. Only the status is used, never a number of Sleeper's.
- Sleeper leagues that start defenders: Sleeper's defensive players are read on their own
  (name, club, position, injury status; their numbers are dropped, and the advice never sees
  them). Their rows say when they play, then their points; one the team starts who is Out, on
  IR, PUP or suspended, or on a bye, is listed under "Do now" with no pickup (#1655).

## Around the league

Once the week's first NFL game has kicked off, the lineup answer carries `around`: every
game of the league with both teams' names, points and starters left to play (issue #1428).
Before that kickoff it carries the games that have a forecast (below) with `before` set
and no points: the card then says how each game is projected, with the lineups set now.
This week shows it, my game first (`AroundLeague.tsx`, issue #1962):

* In one column (a phone) it is a row of small score cards after the starters that scrolls
  sideways (`ScoreStrip.tsx`), without my own game, which is the matchup card. "All scores",
  or a tap on a card of a lone team, swaps the row for the full list. A tap on a game's card
  opens its lineups. Before the first kickoff with a
  lineup change to make, the starters are held back and the row follows the changes.
* In two columns (a computer) the full list stands open under the jobs, two games across.
* Where teams have no known opponent (guillotine, an ESPN read without pairs), the row has a
  card a team, by score.
* With no game but mine and nobody to rank, it is a closed card.

How it is made:

* It is part of the lineup answer, not a route of its own: it is built from the matchups the
  lineup already reads (`lineups/around.py`), so it costs no request and is exactly as old.
* Team names only, "Team N" for a team without one, never an account name.
* Sleeper pairs teams by `matchup_id`; a team alone (a bye, an odd number of teams) is named
  under "No game this week". A score the commissioner set by hand counts.
* ESPN: from the extension's last read, with its age. The extension sends the week's pairs
  (`games`); an older one doesn't, and then the other teams are listed by score. A read from
  before the first kickoff shows its forecasts until that kickoff, and nothing after it.
* Guillotine leagues: the teams still in, by score (nothing before the first kickoff).
* Players left is left out for a team with a starter whose game isn't known (a defender).
* Each game still open says who is likelier to win and where both scores are headed
  (`projected`, `chance` on each side; "Little Lamb 96% to win, projected 121.4 to 68.0").
  It is worked out as my own game is (`lineups/odds.py`, `lineups/live.py`): a team's points
  so far plus what its set starters have left, a game that is on counting for the share of
  it left at the time the scores were read; a bell curve, or each player's own curve when
  fewer than six are left. A starter we don't rate, or without a game, adds nothing. My own
  game repeats the matchup card's numbers. There is none for ranked teams, in best ball,
  in a two-week matchup, or for a team without a score or a set lineup.

## Data

* Sleeper: the league, its rosters, users and this week's matchups, with the projections
  the waiver helper keeps, averaged with ESPN's (below).
* Guillotine leagues have no opponent, so there are no win odds (see above); a team
  that is out is told so.
* ESPN: the extension's league snapshot, which now carries each team's starters and the
  opponent from the league's schedule. An older extension sends neither: the tab then
  shows the best lineup only and says to update. A matchup lasting two weeks shows no
  odds, since the projections cover one. The league is kept in the server's memory and
  dropped when the account is deleted; after a restart it is read back from the sealed copy
  of the waivers upload when the server has a data key.

## How good it is (measured)

### Small changes

With swaps made in kickoff order, as they can be in real life, and only those worth more than
1 point, the lineup by Sleeper's number gained **+0.53 points a week [+0.14, +0.96]** on
competitive managers (2022-2025, tune part, issue #690). A later run on held-out leagues did
not confirm it (+0.39, range -0.74 to +1.04), so no gain is proven. That run is written down
in the shared project folder, not in this repository: the file held-out-result.txt, under
swarm-1222, full-season, confirm. Swaps under 1 point were worth nothing (-0.05).

The limit of 1 point was read off this table (2025 redraft leagues, tune part, 367 leagues,
41,407 weeks of teams that stayed active, weeks 1 to 13; the most points by Sleeper's number
at kickoff against the lineup the manager set):

| Points the whole set of changes promises | Team-weeks | Real gain |
|---|---|---|
| under 1 | 8,227 | -0.10 |
| 1 to 2 | 5,983 | +0.59 |
| 2 to 4 | 5,805 | +1.47 |
| 4 to 8 | 2,697 | +4.51 |
| 8 or more | 1,383 | +10.94 |

Limits: one season, tune part, Sleeper leagues, and the whole lineup picked at once from final
numbers (so a 1 p.m. choice knew about later scratches), which flatters every row. The 0.5
points for a single change inside a bigger set was not measured on its own.

### Picking by Sleeper's number against real managers

```powershell
ontheclock backtest lineups --seasons data\sleeper-seasons --season 2025 `
    --week-projections sleeper-weekly\projections --part tune --max-leagues 367
```

Every team of real redraft leagues, every regular-season week: the best lineup by
Sleeper's number for the week less the manager's own, in platform points. 2025, tune
part, 367 leagues, points a week (95%, leagues and players resampled). Leagues that
start defensive players are left out: there are no projections for them, so the app's
lineup would leave those slots empty against the manager's real points.

| Managers | Gain | Team-weeks |
|---|---|---|
| All | +2.25 [+1.64, +2.86] | 51,676 |
| Active (10+ adds, at most 3 starters not projected to play) | **+0.92 [+0.52, +1.33]** | 36,280 |
| Active by the waiver replay's rule (at most 3 empty slots) | +1.22 [+0.77, +1.67] | 38,634 |

Adds are counted over the regular-season weeks. The saved rosters don't say who sits on
injured reserve, so the best lineup may pick such a player; leagues with those slots gave
+1.03 [+0.58, +1.46] for active managers and those without +1.34 [-0.25, +2.97] (review
of PR 688), so no sign that this flatters the app.

The numbers know the inactives ([WAIVERS.md](WAIVERS.md), "Sleeper's own weekly
numbers"), so this is for a lineup set just before kickoff. This table is the tune part.

#### The held-out part, read once (23 December 2026)

2025, held-out part, 4,235 leagues, the same command with `--part test` and no
`--max-leagues`, run at commit d4b7ec92, **before leagues that start defensive players
were left out**. It is not run again:

| Managers | Gain | Team-weeks |
|---|---|---|
| All | +2.02 [+0.88, +3.25] | 609,029 |
| Active (10+ adds, at most 3 starters not projected to play) | **+1.11 [+0.71, +1.54]** | 380,825 |
| Active by the waiver replay's rule (at most 3 empty slots) | +0.13 [-0.60, +0.82] | 429,629 |

The pass rule (issue #337, the second row's range above 0) passed. Do not read that as a
proven edge over good managers:

* The check sets the whole lineup at once, so a choice for a 1pm game already knows who
  is out in the later games. That is kind to the app.
* The first and third rows are pulled down by those defender leagues, so they are not
  comparable with the tune table above. On 1,000 tune leagues, 25 such leagues took the
  third row from +1.46 to +0.04, and none of them had a team in the second row (review of
  PR 721).
* A stricter test failed. It decided the lineup kickoff by kickoff, changed only swaps
  worth more than 1 point, and counted competitive managers (picked by behaviour) in the
  held-out parts of 2022-2025: +0.39 [-0.74, +1.04], seasons -0.47, +0.50, +0.76, +0.75.
  It is a separate script, not part of `backtest lineups`.

### Win odds

The projection in this replay was weekly expert ranks, not Sleeper's or ESPN's own
number, so it is not a test of those.

Replayed once on 1.18 million real team-weeks of 2025, with the spread fitted on
2020-2024.

* The odds are honest: said 26/45/65/84%, won 27/45/62/81%. Favorites run about 3 points
  high.
* Choosing for win chance instead of most points raises the chance by 0.5 points of
  percent or more in only 0.05% of team-weeks before kickoff. A matchup's margin misses by
  about 33 points, and one swap barely moves that. So the riskier pick is rare by design.
* What matters is holes: 14.9% of lineups had an empty or inactive starter. Those teams
  won 36%; their best projected lineup would have won 46%.

## ESPN's number in Sleeper leagues

In a Sleeper league the Lineup tab and the phone alert before kickoff use, for QB, RB, WR
and TE, the **average of Sleeper's and ESPN's projection for this week**. It is on by
default; `ONTHECLOCK_SLEEPER_PROJECTION_AVERAGE=false` puts back Sleeper's alone. The tab
says "This week: average of Sleeper's and ESPN's projections." when it was used. Code:
`adapters/espn/projections.py` (the read), `waivers/sleeper_average.py` (the average).
Waivers and trades keep Sleeper's number (not tested); kickers and defenses never change;
the stand-in forecast (Sleeper down) is left alone; the Questionable mark-down (#739) is
applied once, after the average. In an ESPN league whose last visit was before the
inactive lists, a Sleeper read from after them settles a Questionable player: a number
above 0 means no mark-down, a row without one means he is out (a hole). Details:
docs/WAIVERS.md, "Questionable players" (#759). The 2026 league test reads its own numbers and does not
use this.

* **Who gets it.** While sign-up is by invite, everyone. Once it is open
  (`ONTHECLOCK_SIGNUP=open`), only the operator's own Lineup tab and kickoff alert; other
  accounts get Sleeper's number, and so do the playoff odds, which every account shares.
* **ESPN's read.** One shared read for every league of the week's public projections
  (`lm-api-reads.fantasy.espn.com`, `leaguedefaults/3?view=kona_player_info`, no login, no
  user or league data sent; about 9 MB for 600 players in December 2026). Read only when a
  Sleeper lineup is asked for, kept 10 minutes, one read at a time, 40 MB limit, 30 s
  timeout, no new try for 60 s after a failure. No answer waits more than 3 seconds for
  ESPN. A copy older than 6 hours is not used. This is not ESPN's published API; it can
  change without notice, and an answer in another shape counts as a failed read.
* **The number.** ESPN's stat line replaces Sleeper's for the stats both project (pass
  attempts, completions, incompletions, yards, touchdowns, 2-point tries, interceptions,
  sacks, first downs, carries, rushing and receiving yards and touchdowns, catches, targets,
  fumbles, fumbles lost), a stat ESPN's line lacks counts as 0, then the league's own
  scoring pays both. Sleeper repeats catches as `bonus_rec_te`/`_rb`/`_wr`: the one the row
  has is set to ESPN's catches too (tight-end premium). ESPN's yardage bonuses are not
  used. First downs are paid from carries and yards for both sides, as for Sleeper's alone.
* **Sleeper's alone, per player,** when ESPN's total is 0 or missing (ESPN shows 0 for
  anyone who isn't playing), Sleeper's number is 0, there is no sure match (ESPN id from
  Sleeper's player list, then name, position and team), or the read is for another week.
* **Measured (23 December 2026, tune parts, 1,814 teams of competitive managers in 454
  Sleeper redraft leagues, points a week, leagues and players resampled):**

| | Gain | 2023, 2024, 2025 |
|---|---|---|
| Average, minus Sleeper alone (main test) | +0.33 [+0.06, +0.59] | +0.39 +0.44 +0.14 |
| The same differences dealt to the wrong, similar players | -0.14 [-0.29, +0.01] | -0.16 -0.07 -0.20 |
| Decided once, Sunday noon Eastern | +0.36 [+0.12, +0.61] | +0.40 +0.51 +0.18 |
| With Questionable players at 0.63 on both sides (the app today) | +0.31 [+0.06, +0.56] | +0.36 +0.44 +0.14 |
| Superflex and 2-QB leagues | +0.43 [-0.06, +0.90] | +0.36 +0.77 +0.17 |
| One-QB leagues | +0.29 [0.00, +0.57] | +0.43 +0.31 +0.13 |
| With sportsbook prices (#707) on both sides, 2024 and 2025 | -0.05 [-0.25, +0.13] | -0.07 -0.03 |

* **Limits.** Expected size +0.1 to +0.4 points a week. It passed its rule on seasons that
  had been looked at before (the same players' weeks showed +0.33 under ESPN's scoring), so
  it is not a fresh confirmation. 2025, the largest season, gained least; without each
  season's five best players the gain is +0.17, +0.22 and -0.11. It is not a claimed edge
  over competitive managers. Only lineups were replayed, not waivers or trades. Once
  sportsbook prices (#707) are in the number, ESPN's adds nothing: this is the number to
  use until then, and the fallback where prices are missing.
* **After a deploy,** check once that the live server can reach ESPN (the read was only
  tried from a cloud session): open a Sleeper league's Lineup tab and look for the note
  above, or search the logs for "ESPN's projections could not be read". If ESPN refuses
  the server, the page stays as it was and the note never shows.

## Auto-subs (Sleeper, #1036)

Sleeper's AutoSubs let a manager name a bench player for a starter; if the starter is
inactive the sub goes in by himself. It is set in Sleeper's phone app only. In a Sleeper
league with `settings.max_subs` a whole number of 1 or more (missing, 0, negative, a
fraction or text: nothing is shown; never ESPN, best ball or guillotine), the tab adds an
"Auto-subs" block under the changes, one line a pair: "Name B for A (Questionable). If he's
ruled out, B goes in by himself." then once "Set this in Sleeper's phone app before
<earliest kickoff>. We can't see which subs you've already named." No points figure.
`LineupOut.auto_subs` carries `{starter, sub, before}` and is left out when empty.

The rule (`lineups/subs.py`), on the lineup the page tells the manager to have: the set
seats with the hole fixes and the listed changes made (`Advice.after`; not the best lineup,
which also has swaps too small to list), so a starter's slot is where he is set:

* **Starter:** Questionable, still marked down (`QUESTIONABLE_SHARE` applies, so the
  inactive list isn't out), his game not started, his kickoff known. An Out starter is a
  hole and keeps "Do now".
* **Sub:** on the bench of that lineup, not on IR, not started, counted above 0 this week
  (a Questionable sub counts at his marked-down number), his position fits the starter's
  slot, and his kickoff is the same time or later. The kickoff rule is always applied,
  whatever `sub_start_time_eligibility` says: Sleeper's help page doesn't say what happens
  to a sub who already played. A player the listed changes bring in is in the lineup, so
  never a sub.
* **Pairs:** one sub per starter, one starter per sub, at most `max_subs`, the set with the
  largest sum of the subs' counted numbers (greedy over the best sub first is exact here:
  the subs that can be paired form a matroid). Ties: the earlier starter kickoff first, then
  player id.
* **No schedule, no advice:** if either kickoff isn't known the pair is left out.

Measured on 2019-2022 and 2025 leagues, competitive managers' rosters (held-back seasons):
someone who sets the lineup once on Sunday morning gains **+0.26 points a week** from named
subs, about 9 points each time a sub comes in (3 in 100 team-weeks); a manager who looks at
Sunday noon Central gains +0.08, one who looks before every kickoff 0. Which bench player is
named matters little (+0.03 over a random one who fits): naming one is what counts. It is
a safety net, not an edge. Not built: starting Questionable players more boldly because a
sub is named, subs who play before the starter.

## Rain

At an open-air game with rain forecast, a quarterback, receiver or tight end counts for
90% of his number and a running back for 95% (kickers and defenses don't change), in the
Lineup tab, its phone alerts and the win odds. It multiplies with the 0.63 for a
Questionable player. The platform's own number is left as it is (`this_week`); only what
the advice counts changes (`counted`), so a player's line reads "16.2 (rain forecast, 18.0
if dry)", and a Questionable one "(Questionable, rain forecast, 18.0 if he plays and it's
dry)". When any shown player is marked down, one note says so and credits NOAA. A phone
alert for a swap the rain makes ends "Rain forecast in Chicago." Waivers, trades, guillotine
bids and the backtests don't change. `ONTHECLOCK_RAIN=false` turns all of it off.

**This is not a proven edge.** Measured 2019-2025 (real points less the average of Sleeper's
and ESPN's pregame number, full PPR, against other open-air games, wind, cold and snow held
fixed; standard error in brackets), in the 66 games it rained: QB -2.2 (0.7), WR -1.4 (0.4),
TE -1.2 (0.5), RB -0.8 (0.4). With rain forecast about 2 hours ahead: QB -1.7, WR -1.0, TE
-1.7, RB -0.9. Rain is rare (about 1 outdoor game in 18), so over a season the rule changes
about 1 lineup in 25 team-weeks and adds +0.05 points a week [0.00, +0.10] over the app on
4,672 competitive teams, with forecasts issued before kickoff. Those seasons had been looked
at before. Its use is the close call between two players when only one plays in the rain.
Never say "weather has no effect"; say it lowers scores but seldom changes who to start.
No wind rule: wind lowers scores too (WR -0.9, QB -1.5) but added nothing beyond rain.

**The rule.** For a player whose game is open-air, hasn't started and kicks off within 24
hours: rain is forecast when the rain over the 4 hours from the start of the kickoff hour
adds up to 1.0 mm or more and the mean temperature is above 34 °F (snow showed no effect).
Only a forecast about 2 hours ahead was tested, so a Saturday look is rougher and can
change by Sunday.

**Is it working live?** The host's logs aren't readable, so `/healthz` (the details
that need the status token) shows `rain`: `off` (`ONTHECLOCK_RAIN=false`), `not tried yet`,
`ok` or `failed` (the last try), and `rainLastOk`, the time of the last good read (UTC).
About 20 seconds after a start the server reads one small NOAA field by itself, so the
answer is there without anyone opening a lineup; it never delays the start and decodes
under the same one-at-a-time rule. `espnProjections` and `espnProjectionsLastOk` say the
same for the server's own read of ESPN's projections (the Sleeper and ESPN average), which
that start-up check also tries once it knows the upcoming week.

**Which stadiums.** From the game's own row in the schedule file (`stadium_id`, `stadium`,
`roof`, `location`), never from the home team alone. Rain counts only if `roof` is
`outdoors`, the `stadium_id` is in the table below, and, for a neutral-site game, the
`stadium` is the table's name (the file gives the 2026 Tottenham game the id `JAX00`).
Fixed domes never count. Roofs that open (Atlanta, Dallas, Houston, Indianapolis, Arizona,
Madrid, Rio) never count, whatever the file says: the file leaves `roof` empty before the
game and the roof is closed when rain is forecast (45 games since 2019 with one open, none
had measurable rain). Games abroad never count. An unknown id gives no change and one log
line. **The table is checked every August**, with NOAA's model (below).

| stadium_id | Team | Name in 2026 | City | Grid column, row |
|---|---|---|---|---|
| BAL00 | BAL | M&T Bank Stadium | Baltimore | 1493, 626 |
| BOS00 | NE | Gillette Stadium | Foxborough | 1613, 765 |
| BUF00 | BUF | Highmark Stadium | Buffalo | 1406, 739 |
| CAR00 | CAR | Bank of America Stadium | Charlotte | 1401, 453 |
| CHI98 | CHI | Soldier Field | Chicago | 1172, 668 |
| CIN00 | CIN | Paycor Stadium | Cincinnati | 1271, 577 |
| CLE00 | CLE | Huntington Bank Field | Cleveland | 1336, 678 |
| DEN00 | DEN | Empower Field at Mile High | Denver | 685, 584 |
| GNB00 | GB | Lambeau Field | Green Bay | 1150, 765 |
| JAX00 | JAX | EverBank Stadium | Jacksonville | 1409, 269 |
| KAN00 | KC | GEHA Field at Arrowhead Stadium | Kansas City | 986, 551 |
| MIA00 | MIA | Hard Rock Stadium | Miami | 1484, 116 |
| NAS00 | TEN | Nissan Stadium | Nashville | 1220, 461 |
| NYC01 | NYG, NYJ | MetLife Stadium | New Jersey | 1550, 698 |
| PHI00 | PHI | Lincoln Financial Field | Philadelphia | 1528, 658 |
| PIT00 | PIT | Acrisure Stadium | Pittsburgh | 1390, 648 |
| SEA00 | SEA | Lumen Field | Seattle | 278, 952 |
| SFO01 | SF | Levi's Stadium | Santa Clara | 187, 584 |
| TAM00 | TB | Raymond James Stadium | Tampa | 1396, 177 |
| WAS00 | WAS | Northwest Stadium | Landover | 1489, 611 |

**The weather page** (`/app/outlook/`, `GET /api/v1/nfl/outlook`) shows the same forecast
for every open-air home stadium from 42 hours before kickoff, as soon as a long run that
reaches it has had two hours to be published, and each club's expected points from the line:
(total plus or minus the spread) / 2. One answer for everybody, kept ten minutes (one minute
with a forecast missing). It changes no number.

**The forecast.** NOAA's HRRR model, read straight from NOAA's public files
(`noaa-hrrr-bdp-pds.s3.amazonaws.com`, no key; free to use, credit asked, and we don't
imply NOAA's endorsement or show changed data as NOAA's own). Open-Meteo was tried and
refused: its free tier counts calls per address and a shared one is already over. For a
kickoff at hour K (UTC, rounded down) the four rain hours end at K+1 to K+4: the
`APCP:surface:{F-1}-{F} hour acc fcst` fields of the newest run whose last needed hour is
there (up to 8 runs back; runs reach 18 hours, those of 00, 06, 12 and 18 UTC reach 48), and
the 2 m temperature at K+2, fetched as byte ranges named by the `.idx` file beside each (about
2.5 MB a kickoff hour). `adapters/grib2.py` reads a point out of the GRIB2 field with numpy
alone (the official package would add 330 MB to the image) and refuses a cut-off, damaged or
differently sized one. One shared read for every league, only when a lineup is asked for and
an open-air game kicks off within 24 hours: a newer run is looked for every 20 minutes, one
read at a time, decoded off the event loop, 15 s for the whole read, 4 MB for a field, no new
try for 60 s after a failure. The tab waits at most 2 s, then answers without rain while the
read carries on; the alert loop waits up to 15 s. A forecast whose run started more than 9
hours ago isn't used. With no forecast (failed, slow, too old, an hour missing, wrong shape)
the projections stay exactly as they were and no note shows. NOAA plans to replace HRRR with
RRFS; if the files stop, that is what happens. Requests carry nothing about users or leagues.

## How sure the page says it is

A "How sure" line leads the Lineup tab (`clients/src/league/HowSure.tsx`). Sleeper league:
"tested. About +0.7 points a week against competitive managers, if you check before every
kickoff". ESPN league: the same method gained about 0.7 on Sleeper leagues, not tested on
ESPN. The figure was 0.9 until the recheck of 26 Dec 2026: two separate rebuilds gave +0.69
and +0.82 (the lower is printed; range +0.25 to +1.2, about 0.11 wins a season), and about
0.5 with ESPN's lineup spots. The old group of managers who check often was only screened in
weeks 1 to 11, so later weeks still held teams that had stopped setting lineups; the new
figure counts a team's week only if it started no player known to be out in any other week
of the regular season. A guillotine league, or a week whose numbers are the stand-in
(`weeklySource` `own` or `form`): "estimates only", no tested claim. An ESPN lineup a week
behind (409) or no longer kept (410) shows `EspnAgain.tsx`: open the league on ESPN on a
computer, or send the link there from a phone. Never an error.

## Tournament field (2019 and 2020)

The frozen lineup rule (the average of Sleeper's and ESPN's number, Questionable at 0.63
until the inactives, changes only for 1 point or more, a look before every kickoff) was run
on the lineups really set in the Scott Fish Bowl, a public invitation tournament: the
official leagues of 2019 and 2020, weeks 1 to 12 (a public CC0 data set; 2,640 teams,
superflex, 11 starters, tournament scoring rebuilt first). A "dead starter" is a starter on
bye, on a reserve list, or listed Out or Doubtful.

| Group | Points a week over the lineup really set | 2019, 2020 |
| --- | --- | --- |
| Teams with no dead starter in any other week (1,907 teams) | about +1.9, range +0.9 to +2.7 | +1.7, +2.0 |
| Teams that never had a dead starter (1,256 teams) | about +1.5, range +0.5 to +2.4 | +1.3, +1.7 |

Two separate builds of the test, sharing no code, gave the same numbers to the last digit.
The ranges are the widest of the two builds' ranges. The small print, all of it:

- It is the same 2019 and 2020 player seasons as the first lineup test, on a different set
  of managers. It adds a field, not a season.
- The tournament is not all attentive: about a tenth of team-weeks had a dead starter, which
  is why only teams without one in other weeks are counted. The number for all teams is
  mostly dead starters and is never quoted.
- Tournament scoring pays about 1.4 times ordinary scoring, so 1.9 there is about 1.3 in
  ordinary points.
- Sleeper's saved 2019 numbers lack single players in single weeks. Counted as scratches
  (the strictest reading) the result is about +1.1 with a range that reaches zero (2019
  +0.1, 2020 +2.0); left where the manager had them, about +1.9. 2020 has almost no such
  gaps and is +2.0 either way.
- Without the five best player-seasons of each year it is about +1.0.
- Weeks 1 to 12 only. Not measured on ESPN leagues or on 2027 managers.

What may be said of it in public: the "Lineups, tournament field" row of
[CLAIMS.md](CLAIMS.md).

## Alerts before kickoff

The same advice is pushed to a phone when something needs doing: [ALERTS.md](ALERTS.md).

## A page left open stays current (#1001)

The Lineup tab and both panels of the Waivers tab share `clients/src/league/keep-current.tsx`.
On waking (`visibilitychange` to visible, `pageshow`, `online`) the answer shown is read again
when it arrived 2 minutes ago or more, one request at a time. While the page is visible it is
read again every 5 minutes (Waivers keeps the server's own `refreshSeconds`), never while hidden.
What is on screen stays while asking; only a real answer replaces it. A lost read says
"Couldn't get a newer lineup. This one is from 9:50 AM." with a Try again button, and tries
again after 5 and 15 seconds, then at the 5-minute pace.

**While games are on, every half minute.** The scores on Lineup, This week and Both lineups
should move the way they do in the league's own app, so a Sleeper league's lineup is read again
every 30 s while its matchup is live (`clients/src/league/live-pace.ts`: the card's stage is
"live"), and a page left open before a kickoff reads 20 s after it, so it turns live by itself;
if the answer doesn't count that game yet, it keeps the 30 s pace for five minutes. A wake reads
at once when the answer is older than that pace. The server keeps a league's rosters and scores
for 20 s (`LEAGUE_SECONDS`), so a faster pace would get the same numbers; an ESPN league's
scores are those of the last visit to ESPN and Yahoo's call limit is small, so both keep the 5
minutes. When a player's points differ from the read before, his row says by how much ("+6.0",
or "−2.0" for points taken back) for 8 seconds, in place of the small line under his points
(`clients/src/league/gain.tsx`). Only between two answers of the same week that both arrived
while the page was open: never against the last visit's kept answer. Cost, estimated from the
20 s cache and not measured under load: about 5 Sleeper calls a minute for each league someone
is watching (not for each person), so the 600-a-minute budget carries roughly 100 leagues
watched at once; past that pages wait their turn (`adapters/fair.py`) and what is on screen
stays. Measure with the Sunday load tool before many people watch at once.

An ESPN league list that fails to load (#1002) is a failure, never "your last ESPN visit is more
than a week old": with a league this browser chose, the tab goes on with it; without one, it
shows the message and a Try again button (`clients/src/league/espn-choice.ts`).

## The lineup as a picture (#2009)

"Share my lineup", under the lineup's table, draws my starters as one picture
(`clients/src/share/lineup-card.ts`): the set lineup (`setSeats`, else `best`), each man's
points marked "expected", "so far" or "scored", and one total. Before the first kickoff the
total is what is expected; after it, only points already scored are added up. A rival may see
the picture, so it holds no other team, no league name, no advice and no chance to win.

## Best ball leagues

Sleeper counts each team's highest scores by itself, so nothing is asked of the person (issue
#1568). The league's `format` answer and the lineup answer say `bestBall`. The Lineup tab then has
one sentence where the green tick stands and calls the seats "What counts this week". More leaves
out Lineup regret, and Managers its lineup numbers. `nothingToDecide` in the `format` answer means
that pickups are off and no trades are made either: no alert is ever sent for such a league, so
none is offered. A best ball league with pickups or trades keeps the Phone alerts card.

**Trades or pickups switched off (issue #1743).** The `format` answer says `tradesOff` and
`addsOff`, and with either, once the league plays, `tradesMade` and `addsMade`: whether the season
holds any completed trade or pickup all the same, since a commissioner can throw the switch in
midseason (`transactions/made.py`, 18 Sleeper reads kept ten minutes, never made for a league with
neither switch off; left out when Sleeper couldn't say). More drops a row only when the switch is
off and none was made: What if without trades, Trades and pickups without either, and in best ball
Managers too. Season recap stays and promises only the awards it can give. The tab ids stay, so an
old link still opens the page.

## NFL games

More, NFL games (`#nfl-games`) lists every NFL game of the week, from
`GET /api/v1/nfl/games`: scores, kickoff, channel, who has the ball and the red zone. It is
read by the game clock from Sleeper's scores feed (`lineups/nfl_games.py`), once per 30
seconds for everyone. That feed isn't in Sleeper's public documentation: when it can't be
read, the games come from the schedule with no scores. The players in each game are those of
this week's matchup answer (your own set starters where there is no matchup). The page asks
again every 30 seconds only while a game is on. Betting lines in the feed are not read.

Each game is one card, made to fit four on a phone's first screen (issue #3077): both clubs on a
line with the state at its right, then up to three starters of each side with their points
("proj" before their game). The games stand under On now, Later and Final; under each, those
with a starter of either side come first. The points come from the same matchup answer, read at
This week's pace. A tap on a face opens the player, on a logo the club, anywhere else the game.
`tests/e2e/nfl-games.e2e.mjs` checks this on a full Sunday.


## Who should I start

`/app/start/` (issue #2137) answers two to four players by name, with no league. The person
picks how a catch, a passing touchdown and a tight end's catch score; the address holds the
choice (`?players=a.b&scoring=half&passTd=6&te=0.5`), so it can be sent. It needs a sign-in,
and the choice survives it.

`GET /api/v1/start` (`backend/src/ontheclock/api/start.py`) takes the numbers from the same
copies as the Lineup tab (`WaiverService.league_players`), for a league whose table is
Sleeper's standard scoring with the three choices on top, with the same ESPN average,
Questionable share and rain rule. A test pins that the two agree. The search for names is the
keeper page's (`GET /api/v1/keepers/players`).

Under a point between the best two it says "Too close to call". A player on a bye, ruled
out, whose game has started, with no projection or unknown is said so and put last. Outside
the regular season it says when it opens and shows no numbers.

## The bench and injured reserve (issue #2948)

Under the starters, in the same table: **Bench**, everyone who could start and has no seat in the
best lineup, most points first, then **Injured reserve** (with the taxi squad when there is one).
The answer holds them as `bench` and `reserve`, in the shape of a starter, both left out when empty,
so a lineup kept from before draws as it did. Bench points are never added to a total. They share the
starters' points scale. A player the changes start says "start", one they sit says "sit". A bench
player with no game says "Bye". In a best ball league, during games, the heading is "Not counted so
far". "Compare two of your players" keeps its own row of faces.
