# Phone alerts

A notification on the phone shortly before a kickoff, only when something needs doing.
Read-only, through standard Web Push: free, with no account or paid service. Sleeper and
ESPN leagues; an ESPN league is only as fresh as your last visit to it (below).

## Using it

Two places. The League page's **Lineup** tab has a short "Phone alerts" card: **Turn on
alerts** (one tap is enough: it also switches on alerts for all your leagues), **Send a
test alert**, and **Alert me before kickoff for this league**. The **Account** page
(`/app/account/#alerts`) has everything, all year, also before a draft and after the season
when the Lineup tab is closed:

- this phone: turn on, test, turn off; **Turn off on all devices** when there are others (one
  tap turns everything off, and what was chosen is kept). Opening a page never turns a
  phone on: the pages ask whether the server keeps it, and only a tap saves it;
- one switch for each kind: **Before kickoff and Saturday evening**, **Waivers and trade
  deadline**, **Your final score, and Tuesday's recap**, **When my player's status changes**, **Before my drafts**, **When my pick is near**, **Off-season news in my leagues**. The
  first four set every league, and what a league added later starts with. When leagues differ, the line under the switch
  says for how many it is on;
- **All my leagues** (below), and a tick for each league, to leave one out. A league left
  out is kept, sends nothing, and can be ticked again. Draft reminders are not per league.

Leagues you had ticked by hand before the switch for all leagues existed stay as they were
until you use it. Signed-in accounts only (Google sign-in or your own access key); the
shared token has no account to keep a phone for.

**iPhone and iPad** (iOS 16.4 or newer): Safari only allows alerts for a page on the Home
Screen, so the card shows the steps first: Share, Add to Home Screen, open it from
there. Adding the page copies the sign-in cookie (iOS 17.2 or newer) but never
`localStorage`, so sign in **before** adding; if the app asks, sign in once there. The
chosen league goes over in the `otc_carry` cookie (docs/DATA_MAP.md); an access key is
typed again. The two share one session: signing out in Safari signs out the app too.

This week also offers it, on a phone that hasn't added the page: one row under the lineup,
"Add it to your Home Screen" (a button on Android where the browser can ask; otherwise a tap
opens the steps). The x hides it for good, and it isn't shown from Sunday 1 PM Eastern until
Tuesday 6 AM.

**Still to check on a real iPhone**, once: the Share words on the current iOS; sign in in Safari, add the page, open the app
(signed in, on the right league?); then sign out in the app and sign in there. Write both
outcomes here.

## When it alerts

The server looks every five minutes while a kickoff of the week is 10 to 80 minutes
away, with numbers at most five minutes old on any weekday, and uses the Lineup tab's own
answer. For what locks at that kickoff:

- a starter who is out, on a bye or projects nothing, or an empty seat a player locking
  then can fill (from 80 minutes before);
- open changes, with the man to start or to sit playing then, worth 1 point or more
  together (from 45 minutes before, when the inactive lists are out).

A Sleeper team with too many players hears "Drop a player first: your lineup is locked."
before the rest; it never gets a message for that alone. The pickup messages (Sunday, the
late looks and the evening before a run) begin "Drop a player first: your pickups are
locked." the same way. With several leagues on it stands beside the league's name
("Office League: drop a player first, your lineup is locked."), so it takes no line from who
is out. An alert counts the players and no more: naming the drop is a second
read, left to the pages.

"Fix your lineup by 1:00 PM: Player A is out. Start Player B (+8.4)." ("Check your lineup
by 1:00 PM" when nothing it names can be changed.) The title names the
kickoff time, never the minutes left: the push service holds a message for a phone with
no signal until kickoff, so a count of minutes would be wrong when it arrives late. The
time is in the time zone kept with the league's alert settings (the first league's, when
leagues share a message); with none, or an unknown one, it is Eastern with "ET" ("1:00 PM
ET"). A tap on a message about one
league opens that league's Lineup tab; a tap on a message about two leagues or more opens
"Your leagues", read afresh. This holds for the kickoff, Saturday and waiver messages. For
one league, a kickoff or Saturday message whose only job is to add a free agent opens its
Waivers tab.
All leagues due at the same moment share one notification. The same alert is
not sent twice, even across a restart; a second one for a kickoff only when another
starter is out. A third, about that alone, only for a starter ruled out (Out, inactive or on
IR) after both who can be replaced from the bench or by a free player, and never a fourth
(issue #1691; byes, empty spots and swaps don't open it). A swap that spans two nearby kickoffs (a 4:05 and a
4:25 PM game) is named once, not again for the second kickoff. A starter who is out is
still told about twice when his cover locks first: the first alert names the cover, and
the swap's own alert (45 minutes before the cover's kickoff) gives the real deadline. When
the cover plays at the later kickoff the swap isn't sent again, since the change locks at
the starter's own earlier one. Open swaps are told once
from 45 minutes before even when an alert for a starter who is out went out for that
kickoff (+0.05 [+0.03, +0.07] a week for 0.01 more alerts a week, 2022-2025).
If a league could not be
read at all by 20 minutes before, you are told it wasn't checked. A guillotine team that is out gets nothing.
An answer from Sleeper with something missing that is always there (no players in any roster,
no points in the projections, nobody with an injury status) counts as not read, so nothing
worked out from it is sent (`adapters/sleeper/whole.py`, issue #1664).
So is a league that plays today in which no team has filled half its spots (not best ball):
its lineups are missing, so nobody is told that a spot is empty. An ESPN read with something
missing never becomes the league's read ([WAIVERS.md](WAIVERS.md), `waivers/espn_whole.py`):
the alerts use the last whole one, or say that the lineup wasn't checked.

### Which league a line is about

All leagues due at one moment share one notification. With **two or more** leagues that
have alerts on, each league's lines come after a line with its name and a colon, also
when only one of them is due ("Alpha:" then its changes). With one league, messages are as
they were. The name is the league's own name, read from the last good read and kept with the
league, so a league that can't be read is still named. For ESPN it comes from the
extension's read, else from the page kept for practice drafts; the person's own team names
the league only when neither has one. With none known it is "Sleeper
league" or "ESPN league", and equal names get their place in the list ("ESPN league 2").
A name is other people's text: line breaks and control characters are removed and it is
cut at 40 characters. It is never logged. Equal lines are merged only inside one league.
The leagues always come most important first (a league goes by its most important line),
since a locked phone shows only the first few lines, and a tap opens the league named
first. The order: a starter who is out with a cover, a spot a free agent can fill, swaps by
gain, largest first, then waiver moves, then "couldn't check" and "open your league", and
"No one on your bench can fill in" last. Leagues that matter equally keep their order.
The 12-line limit counts the name lines, and the list never ends on a name. When all the
lines fit, that is the message. When they don't, each league is cut to its most important
lines before any league is left out. An ESPN league that is shown keeps its "As of your ESPN visit"
line. The last line names the leagues left out, "Also check: Alpha, Beta, Gamma and 2 more."
(after "More in your lineup." when lines were cut as well). This holds for lineup alerts,
the reminder, the Saturday and Sunday messages, and the late looks, through one helper.
This also applies to a single named league with more than 12 lines: before this change
its lines were cut by their order, now they are cut by importance like any other league.

### Rain

The advice the alert reads is the Lineup tab's, and the tab counts a quarterback, receiver or
tight end at an open-air game with rain forecast for 10% less (a running back 5%) (docs/LINEUP.md,
"Rain"). A swap the rain makes says why: `Start Player B over Player A (+1.4). Rain forecast in
Chicago.` The 1-point minimum for a change stays. The alert loop waits up to 15 seconds for
the forecast, which is at its best close to kickoff; without it the alert is what it was.
`ONTHECLOCK_RAIN=false` turns it off. The Saturday evening message works the week out the
same way (one shared step), so it counts the rain for games within the rule's 24 hours and
never contradicts the tab or Sunday's alert.

### The reminder

Someone who sets the lineup once and follows every alert keeps 97% of what looking before
every kickoff adds (+0.63 [+0.37, +0.91] points a week on 2022-2025 Sleeper leagues), but
every alert missed costs about 5 points, and a quarter missed leaves +0.07 [-0.22, +0.37].
So **one reminder** is sent for a kickoff, at the first check from 25 to 10 minutes
before it, when all of these hold ("Reminder: lineup by 1:00 PM"):

- the last message for this kickoff was sent at least 15 minutes ago (a first alert at
  20 minutes gets none);
- the change locks at this kickoff (the earlier of the two kickoffs of the men it moves), so
  a change is reminded once, at the first kickoff that locks it;
- something it named is still open in a lineup read now: the same starter is still in
  and has a cover on the bench, or the same swap is still advised and locks then. Only
  what is still open is named, with the same words and link; nothing new is mixed in;
- swaps alone are still worth 1 point or more together (a starter who is out always counts).

Sleeper leagues, and ESPN leagues when the extension's read (a visit, or its background
reading, docs/WAIVERS.md) was made **after** the message it would repeat and is at most
20 minutes old at the check: an older ESPN read could still show a change that has been
made since, so it would be nagged about, and gets no reminder. "No one on your bench can
fill in" is never repeated. At
most 3 lineup messages for a league and kickoff: an alert for a starter who is out, the
swaps or a second out, and the reminder. A starter newly out at the same check keeps its
own alert and shares the message with the reminder. The reminder and the time of the last
message are saved with the alert before it goes (a record from before has no time and gets
no reminder), and a push that reached no phone doesn't count as sent. Measured with the
live alert code, a quarter of alerts missed by chance, 2022-2025, over competitive
managers' real lineups: +0.07 with no reminder, +0.49 [+0.23, +0.78] with it (+0.42
[+0.36, +0.48] added). Not known: how often people miss an alert, or whether someone away
all day misses the reminder too.

### The Saturday evening message

Kickoff alerts come 80 to 10 minutes before a game, when many people are busy. By Saturday
evening the final injury reports for Sunday are out, and one message then settles most of
the lineup in a quiet moment. Once a week, at the first check from 8:00 to 8:30 PM Eastern
on Saturday, if the NFL week has a game on Sunday that hasn't started: "Fix your
Sunday lineup", with every open change on the Lineup tab whatever its kickoff (a starter who is
out with a cover, and the swaps worth 1 point or more together), in the Lineup tab's own
words. Players whose game has started are locked, as on the tab. A Questionable starter
counts at 0.63 until the inactive lists are out, and a player at an open-air game with rain
forecast within 24 hours counts less ("Rain" above), as the tab does. Nothing to change means no
message, and a starter nobody on the bench can replace is named only beside something that
can be done.

Where 8 PM Eastern is between 10 PM and 8 AM on the person's phone (Europe, say), the
message goes at 9 PM their time before it instead, and so does the evening waiver message
below. An unknown zone is Eastern, and the kickoff message is never held back (issue #1649).

An ESPN Questionable starter at 0 whom Sleeper projects (issues #924, #932) counts 0.63
(and the rain share) of Sleeper's number, like the Lineup tab: he is an ordinary starter,
and a cover is named by the usual swap rule ("Start Player B over Player A (+1.6).").
Sunday's kickoff alert reads him again once the inactives are out.

Sunday stays as it is: the changes are **not** recorded as told for any kickoff, so one
still open at its kickoff gets today's alert, and the message's own mark is saved before
it is sent (a restart sends nothing twice). If a Saturday game's alert and this message are
due at one check, a change the alert names for the same league isn't repeated (and a
starter nobody can replace is not sent alone after that). The message uses what that check
already read of each league, so no league is read twice. Every league with "Alert me
before kickoff" ticked, or all leagues switched on, gets it, Sleeper and ESPN; all share
one notification. ESPN messages
end with the age of the last read. A guillotine team that is
out gets nothing, nor does the winner once the league is decided, nor a team that is out of
the playoffs and has no game that week (one with a consolation game does). A league that can't be read is tried again at each check until 8:30 PM,
then skipped in silence.

An ESPN league with no read from this NFL week (read last week, or never) gets one line
instead, once a week: "Open your league on ESPN before Sunday, so your lineup can be
checked." A message with only such lines is titled "Open ESPN before Sunday". It never
takes the place of a change to make: when both don't fit, those leagues are only named at
the end, or left off. It doesn't count as the league's Saturday message, so opening the
league before 8:30 PM still brings its changes. A league that is over, not yet drafted,
couldn't be looked up, or was sent without its set lineup is not asked. "Couldn't check
your ESPN lineup" keeps its own rule and time (issue #1453).

Measured with the live alert code on real Sleeper redraft leagues, the lineup set once
before Thursday and then only alerts followed (points a week over today's alerts, leagues
and players resampled): 2022-2025 +0.07 [+0.04, +0.10], up in 4 of 4 seasons, 0.57 alerts a
week (today 0.52); 2019-2021, one check of the frozen rule, +0.05 [+0.02, +0.09], up in 3
of 3, 0.64 (today 0.58). If a quarter of all messages are missed by chance, +0.29 [+0.24,
+0.34], which is an assumption about people, not a measurement. The message adds to the
Sunday alerts and can't replace them: with only "starter is out" alerts after it the loss
is -0.43 a week.

## A spot nobody on the bench can fill (issue #943)

The kickoff alert's line for such a spot ends "No one on your bench can fill in. Add free
agent Cam Ward." when the Waivers tab lists a free player for it: the next move, in its order, whose
position fits the slot, who counts above 0 this week (`counted` when set, else `projected`:
not a player who is out or on a bye), who can be added now (a claim, a player who can't be
added today or can't be told is skipped and the search goes on), whose own game is still ahead
of now, and who no other spot was given in the same message. The Saturday message is sent for
such a spot too, since it now has something to do. The Waivers answer is read once a check,
only when a spot with nobody to fill it locks at the kickoff and wasn't told yet
(`stuck_alert_due`), whether or not waiver messages are on. All of an account's leagues share
20 seconds for these reads in a check (`PICKUP_SECONDS`), so slow reads can't use up the time to
send; after that, and when a read fails, the line is today's.

### An empty spot (issue #969)

A spot that is empty in the set lineup with nobody on the bench to fill it has no kickoff
of its own, so it is told at the first Sunday kickoff (the one the Saturday message and the waiver alert go by, not Thursday night's), once (the `empty:{slot}` key), and
only when a free player can be named by the rule above: "Your RB spot is empty. No one on
your bench can fill in. Add free agent Cam Ward." When none can (none fits, claim only, his game
started, the read failed or ran out of time) the alert says nothing for it, and there is no
Waivers read at any other kickoff. A spot a bench player can fill is told at his kickoff as
before. Sleeper and ESPN, waiver messages on or off.

**Defenders on Sleeper (issue #1688).** We don't rate individual defensive players
there, so the alerts only say that one can't play: a starter who is Out, on IR, PUP or
suspended is told at his own kickoff, and an empty defender spot or a starter on a bye at the
first Sunday kickoff, once. "T.J. Watt is out. On your bench: Alex Singleton (LB)." names at
most two bench defenders who fit the spot, can play and haven't started, in no order of merit.
With none: "Pick up a defender on Sleeper.", with no free player named. The
Saturday message says the same lines. When Sleeper's defender list wasn't read, only empty
spots are told. ESPN sends its own numbers for defenders, so its messages are as above.

A starter on a bye whom nobody on the bench can replace (often the only kicker or defense) has
no kickoff either, and is told the same way: once, at that kickoff, and only with a free player
to name. "Player A is on a bye. No one on your bench can fill in. Add free agent Player B."
The same holds for a starter with no NFL team (released): "Player A has no game this week. ..."

## The Sunday waiver alert

A switch of its own, **Waivers and trade deadline** (the evening before claims run,
Thursday to Saturday evening when a new pickup turns up, Sunday and Monday night, and
before the trade deadline), off at first. Looking
again on Sunday was worth about +2 points a week over moving only on Wednesday
(docs/WAIVERS.md, "What the Sunday look is worth", which also says how much a small lean in the
replay lowers it); it is not proven to beat competitive
managers.

A free player the lineup alert for this kickoff already said to add (a spot nobody on the
bench can fill) isn't named again here, unless a later move in the message only works after
him. A lineup alert that never reached a phone doesn't count.

Once a week, 65 to 30 minutes before the day's first kickoff at or after 12:30 PM Eastern
(11 AM Central in a normal week; a London morning game doesn't count, and a Sunday without
such a game has no alert). It names what the Waivers tab's own answer says can still be
done: up to 2 moves and 1 defense swap for players who can be added now (docs/WAIVERS.md,
"Who can be added now"), never one "from next week". One that can't be told is named with
"Check that Player A isn't on waivers". "Waivers before kickoff: Add Player A, drop Player B
(+7.4 over the next 4 weeks)." A tap opens that league's Waivers tab, or "Your leagues" when the message is about several.

An ESPN league the person opened this season is also read in the background while Chrome
runs (docs/WAIVERS.md, "Kept up to date by itself"), so these alerts see fresh data without
an ESPN tab; if ESPN won't answer the extension's own request, an alert still needs the
league opened as before.

If the extension needs something from the person (a league to open again, signing in, an
out-of-date copy), its toolbar button shows a "!" and its settings page says what to do
(docs/WAIVERS.md, "Says when it needs something").

"Open your league on ESPN" doesn't use up the alert: once the league has been opened
(a fresh read) before the kickoff's window ends, the moves are sent once, and the
open-it line is never sent twice. Every alert, lineup or waiver, has its own tag (the
kickoff and the time of the check), so one never silently replaces another still on the
phone, such as another league's, and the moves arrive with a sound. Nothing to do means no notification. A league still unreadable 35 minutes before gets
"Couldn't check your waivers". All leagues share one notification, apart from the lineup
alert and its limit of two a kickoff. A guillotine team that is out gets nothing; one still
in is told only of players it can certainly add.

### The evening before the claims run

It also works for a Sleeper league that drafted in late August: from 21 days before the opener
its Waivers answer is week 1's (`docs/WAIVERS.md`, "Week 1 before Sleeper's calendar turns"), so
the message comes before the first run. No kickoff message fires until a kickoff is near.

**A convenience, not a points gain: nothing was measured for it.** It repeats what the
Waivers tab already says, at a moment when it can still be used. It belongs to the same
waiver checkbox (off at first, and for a league left out under "All my leagues" too);
someone who already has that box on gets this message as well. Most claims run on
Wednesday at 3 AM Eastern (80% of 40 crawled 2025 Sleeper leagues), so the time to act is
Tuesday evening.

- **When:** 8:00 to 8:30 PM Eastern on the last evening whose window ends at least 2 hours
  before that league's own main weekly run, once per league and run (a Wednesday run:
  Tuesday; a Tuesday run: Monday; a run at 8 PM Pacific: that same evening). The clocks
  changing doesn't move it. The loop wakes for the window every evening; a league not due
  tonight costs one small read and is not looked at again that night.
- **Sleeper:** the run is the league's `waiver_day_of_week` at 3 AM Eastern, or at
  `daily_waivers_hour` (Pacific) when the league has daily waivers, in which case it is
  alerted before the main weekly run only, not every night. A setting that is missing or
  odd means no alert, never a guess of Wednesday.
- **ESPN:** no league setting is read. The run is the `waiverProcessDate` still ahead that
  is shared by at least a quarter of all free players in the extension's last read, so the
  main run counts and the next day's date of a few recently dropped players does not
  (checked on the real league in `tests/fixtures/espn/league/snapshots/waivers.json`: 93 of
  100 free players share Wednesday 3 AM, 7 share Thursday). None means no alert, and a league whose last scoring period has passed gets nothing.
- **What:** the Waivers tab's own answer: up to 2 moves and 1 defense swap, players to
  claim named ("Claim", with the bid when the tab gives one; "Add" for one who can be added
  now). One that can't be told is worded as a claim. A guillotine team is only told of
  players it can certainly claim or add. The first move that can't be made ends the list.
  The week just being finished counts too (Monday evening, the slate already on next
  week), and the defense swap is left out then. A defense that has to be claimed is named
  only if its team's game is after the run. The last line says "Already put in your
  claims? We can't see them."
- **Quiet when there is nothing worth doing:** only sent if at least one named line is a
  claim. If everything can simply be added now there is no run to beat, so nothing is sent.
- **Can't be read:** tried again at each check until 8:30 PM, then silence: no "couldn't
  check" message.
- **ESPN with no usable read** (none, or over 24 hours old): once the season is under way
  (week 2 or later, the week's first kickoff within 7 days, so not in June or before the
  draft), one line on Tuesday in the same window, "Open your league on ESPN before tonight's waivers.", at most once a week; a
  fresh read inside the window brings the moves, as on Sunday. This is the one message that
  can come without a move to make.
- **Time:** an account's leagues are read for at most 60 seconds (the first league always
  is); what is due is sent and the rest are still due at the next check.
- **Sending:** all leagues due share one notification, "Waiver claims run tonight", kept by
  the push service until the earliest run of the leagues it names (the "open your league"
  line alone until midnight Eastern). Its record is apart from the kickoff, Sunday and
  late-look ones, saved before sending; a push that failed for every phone doesn't count
  as sent.
- **Followed players** (issue #1987): below the league's moves, or alone when there are
  none, a followed player who is free now is named. See "Players you follow" below.

### New since Wednesday (Thursday, Friday and Saturday evening, issue #1882)

News between Wednesday's claims and Sunday (practice reports, Friday's game statuses, a
starter ruled out) is where competitive managers' pickups gain most on the app's: they add
the fill-in as the news breaks. The Waivers tab shows the move whenever it is opened, but
until this message nothing said so between the evening before claims and Sunday.

|               |                                                                                                                                                                                                                                                                                                                                                                                                                                |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| When          | Thursday, Friday and Saturday, in the evening waiver message's own window: the first check from 8:00 to 8:30 PM Eastern, or the half hour from 9 PM for a person whose zone is asleep then. Each league is looked at once a day                                                                                                                                                                                                |
| Sent only if  | the Waivers tab's first move is for a player who **can be added now** (not one on waivers, not one whose state can't be told), helps from this week, and was **in no waiver message for that league this week**: neither in the answer behind the evening-before message (its named claims and what stood under "More on your Waivers tab") nor in an earlier look's. The threshold is the Sunday alert's: the tab's own floor |
| Words         | the Sunday alert's, up to 2 moves, no defense swap (the evening and Sunday messages carry it): "Waivers: new since Wednesday" over "Add Player A, drop Player B (+7.4 over the next 4 weeks)." A second move already told this week is left out. A tap opens that league's Waivers tab, or "Your leagues" for several                                                                                                          |
| At most       | one a league a day, three a week. All leagues with news share one notification, which lives 18 hours                                                                                                                                                                                                                                                                                                                           |
| Silent        | nothing new; a week whose games have all started; a Sleeper league with pickups switched off; a guillotine team that is out; a knocked-out team in its league's last week; the switch off or the league muted                                                                                                                                                                                                                  |
| Can't be read | tried again at each check until the window ends, then left for the next evening. It never says it couldn't look and never holds up another league. An ESPN league with no read of this week is silent too: "Open your league on ESPN" belongs to the evening and Sunday messages                                                                                                                                               |

A message that reached no phone is due again at the next check, and a restart inside the
window sends nothing twice (each evening has its own mark, apart from the evening-before
message's). "This week" is since Monday evening, so a player told of last week and never
added is news again.

**What it is worth: not known.** In the replay of competitive teams, 2022 to 2025, news of
Wednesday to Sunday was worth about +0.7 points a week to pickups when the Wednesday look was
given the kickoff number, which is more than any Thursday to Saturday look can know. An
earlier test of Thursday and Saturday looks without any site number found +0.15 a week. With
Sleeper's midweek number it can't be tested on past seasons: nobody saved those numbers
before 14 December 2026. The 2027 season is the first that can show it (issue #1883). It
costs up to three messages a week.

### Players you follow (issue #1987)

The evening-before message and the Thursday to Saturday looks also say when a player followed
on the Waivers tab (`docs/WAIVERS.md`) comes free. No new kind of message and no new switch:
the lines go under the league's moves, and go alone when there is no move to tell. The
windows and the limit of one message a league a day are unchanged.

|       |                                                                                                                                                                                                                                                 |
| ----- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Words | "Player A, whom you follow, is free now." or "Player A, whom you follow, is on waivers until Wed 3 AM." (no time when it isn't sure). At most two lines a league, then "and 1 more you follow."; one left out that way is named at a later look |
| Once  | told once each time he comes free. Seen on a team again, he is told of the next time. One who was free when he was followed counts as told, and so does one the message names as a move (he isn't named twice)                                  |
| Never | when it can't be told whether he can be added or claimed; from an ESPN read more than a day old; for a guillotine team that is out, a season that is over, pickups switched off or a muted league                                               |
| Cost  | the answer comes from the read the message already makes. Nobody followed: the messages are exactly what they were                                                                                                                              |

A player is marked told before the message goes out, so a restart says nothing twice, and
unmarked again when it reached no phone. A look happens only when the message's own does, so
one who is added and dropped between two looks isn't noticed.

### The late looks (Sleeper leagues only)

The same checkbox also gives three more looks (issue #747): **Sunday 3:30 to 3:45 PM and
7:15 to 7:30 PM Eastern, and Monday 6:45 to 7:00 PM**, each only if a game of the week still
kicks off later that day. They use the same Waivers tab answer, with up to 2 moves named and
the same words, titled "Waivers before the late games", "Waivers before tonight's game" and
"Waivers before Monday's game". They differ from the noon alert in four ways:

- **No kicker or defense is ever added and no defense swap is named.** They are left out
  before the helper picks, so a left-out kicker never blocks the next move.
- **Nothing to do is silence**, and a league that can't be read is tried again at the next
  check inside the window; these looks never say "Couldn't check your waivers".
- **Only where the tab uses the lower floor** (the owner's Sleeper leagues, the answer's
  `small_moves`). Other accounts, guillotine leagues and ESPN leagues get the noon alert only.
- Each look is remembered apart (the noon alert's mark plus a look's own), so one never
  silences another and a restart inside a window sends nothing twice.

On Monday, as on Sunday, moves that can be made now come first, so a claim that waits for
the run can't hide the second move from the alert.

What they are worth (docs/WAIVERS.md, "The late looks"): expect 0 to +0.2 points a week on top
of the Wednesday and Sunday-noon version (the first replay gave +0.3, a second one +0.1). Pickups and the app's lineups together are **level
with competitive managers' own teams, not an edge**; on pickups alone the app is still about
1 point a week behind them.

On ESPN the moves are the Waivers tab's answer from the extension's last read with
Sleeper's newer injury news, ending with that read's age. A read more than 24 hours old, or
from an earlier week, or none, names nobody: "Open your league on ESPN to see Sunday's
waiver moves.", once a week. A news outage with a read more than 15 minutes old is the
"Couldn't check your waivers" message.

## When a player's status changes (issue #2106)

"When my player's status changes", a switch on the Account page. It is off for people who had
alerts before it existed, and on when someone turns alerts on for the first time. Sleeper and
ESPN leagues; Yahoo's have none, since what was last seen has to be kept.

- **Told:** a player on your team becomes doubtful, out, on IR, on the PUP list or suspended,
  or comes back from one of those. **Not told:** questionable by itself, or a changed body part.
- **When:** Tuesday to Saturday (Eastern), looked at every half hour, never between 10 PM and
  8 AM your time (it waits, and says only what still holds). From 90 minutes before his kickoff
  the news is the kickoff alert's. A bye, a team that is out, best ball: nothing.
- **Last week's tag:** doubtful and out are about one game. A tag still there after that game,
  or into a new week, is kept without a word, and clearing it says nothing. It is told only if
  it is still there within 48 hours of the next kickoff, after the last injury reports. So a
  real "out" given early in the week is told then, not at once. Whether Sleeper keeps a tag
  past Monday hasn't been checked against a live week.
- **NA and DNR** (not active, did not report) are never "back" and aren't news by themselves.
- **One message** for everything found together, starters first. A starter gets the Lineup
  tab's fill-in from your bench, else "See free agents" and a tap opens Waivers.
- **Never twice:** what was told is kept by player, status and week, saved before the message
  goes; a player is spoken of at most once a day; two leagues with him make one line. A change
  a message of the last 3 hours already named is not repeated.
- The first look sets the starting point and says nothing. An ESPN read more than 3 days old
  says "if you still have him".

The code is `alerts_push/status_news.py` (what is news) and `alerts_push/status_alerts.py`.
Kept per account in the table `statuses` of `phone_alerts.sqlite3`, sealed; switching the
alert off or deleting the account removes it.

## The final score (issue #2120)

One message once your matchup is decided, with the switch "Your final score, and Tuesday's
recap": "You won, 118.4 to 101.2." Sleeper and ESPN leagues; Yahoo's have none, since the
words would have to be kept. A tap opens This week.

- **Decided** when no starter on either side has a game left or running. A game is over when
  the scores feed says so and it has had its usual time (or, with no feed, four hours after
  kickoff), and then 20 minutes pass. A starter out before his game isn't waited for,
  unless a healthy bench player who hasn't kicked off can still take his slot (or a bye's, or
  an empty one), by its position or through a flex or superflex seat.
- **The season's last week:** once its last game has kicked off there is no week left to
  alert for, but its scores are still said (the same empty week, for four days).
- **Looked at** every 10 minutes around each game's end. After 11 PM your time the message
  waits until 8 AM; the score is worked out at once and kept, so the site moving to the next
  week doesn't lose it. A league waits up to 2 hours for your others, to say them together
  ("2 wins, 1 loss").
- **Words:** a margin within 1 point adds "Not official until Thursday". A semifinal won:
  "You're in the final." The final: "You won the title!" A Sleeper two-week matchup says who
  leads after the first week and the total after the second (ESPN's two-week matchups say
  nothing). Median leagues wait for every game and say whether you beat it. A guillotine
  league gets its score only; a team that is out, or a week with no matchup, nothing.
- An ESPN score is sent only from a read made after the last game's end, never an older one.
  While the read is older, the league goes on being looked at for a day, so a computer that
  slept overnight still gets the score in the morning.
- Once a week and league, saved before it goes. Kept in the table `finals`, sealed.

The code is `alerts_push/final_score.py` and `alerts_push/final_alerts.py`.

## Touchdowns (issue #2276)

Off until "Touchdowns" is switched on (per league, like the other kinds; not for Yahoo). Two
choices for the whole account go with it: also the opponent's touchdowns, and each ten points a
starter of yours passes.

- A run of its own, every 60 seconds while a game is on (`alerts_push/scores.py`), apart from
  the five-minute loop. It reads the week's stats once for everybody. Each league's two lineups
  are read once after each kickoff: those are the starters. An ESPN league's are those of the
  last read, and its points are our running count in its own rules; without the rules no
  points are said. A run that takes over 50 seconds is given up, never queued.
- A message: "Touchdown, Bijan Robinson" and "+7.2 for you. You lead 88.4 to 81.0." One for a
  player, however many of your leagues start him ("in 3 leagues"). A passer and a catcher of
  yours who score together are one.
- More than four in ten minutes are joined into one; what waits over an hour is dropped.
- A touchdown taken back sends nothing, and one taken off and back within five minutes is
  not told again.
- What is kept, sealed: each followed player's touchdowns as last told and when the last
  messages went. It is saved before a message goes, so a restart can't send it twice. A
  player seen for the first time is only noted.
- Best ball leagues and teams that are out are left out. No quiet hours.
- Load: with 200 accounts on one made-up league, one read of the stats and two runs took
  0.3 seconds, not counting the pushes (`test_200_accounts_in_one_run`).

## Before the trade deadline (issue #1356)

Part of the waiver moves box, for each league with it on: "Trades close Monday" over "Alpha:
Monday, after the last game of week 11." A tap opens the league's **Trades** tab.

- **When:** noon your phone's time, two days before trades close. A message that is late (the
  switch just turned on, the date moved closer) goes out from 9 AM to 9 PM on the days after,
  never in the last hour.
- **The date** is read by the functions the Trades page uses (docs/TRADES.md, "Trade
  deadline"), so both say the same. Sleeper gives a week: its last game on the schedule is the
  day named. ESPN gives a moment: "Saturday, December 4 at 11:00 AM", as of the extension's
  last read this season. With no read kept, nothing is said.
- **Once a season for each league.** Which deadline was told is kept, sealed, with the league,
  and saved before the message is sent; only a date the commissioner moves is told again (a
  Sleeper game that moves inside its week is not). Leagues due together share one message.
- **Nothing** for a league with no deadline, one that closes after the league's last week, a
  guillotine league, a one-season best ball league, or one not drafted or over. Dynasty and
  keeper leagues get it.
- A Sleeper league is read at most once in three hours, and only in the days the message could
  be due; an ESPN league once a day and when its message comes due.
- **A few leagues at a time.** A check asks Sleeper for about ten leagues (a twelfth of the
  leagues if that is more) and the next goes on from there, so a restart doesn't hold up the
  pages people open that minute. A message can come up to an hour after noon.

The code is `backend/src/ontheclock/alerts_push/deadline_day.py`.

## ESPN leagues

The server can't read ESPN itself, so it uses what the extension sent the last time the
league was open on ESPN, worked out as the Lineup tab does it (Sleeper's injury news since
then, and the averaged weekly numbers). Every alert ends
with that age, "From ESPN, Sat 8:10 PM.", in your phone's time zone (Eastern,
marked ET, if unknown). A change made on ESPN after that read isn't seen until the next one
(the extension reads a kept league every 5 to 30 minutes while Chrome runs; opening the
league on ESPN reads it at once).

It never stays silent about a league it could not check:

- no read of this week's lineup: once a week, before the first kickoff your last known
  players play in, "Couldn't check your ESPN lineup, open the league on ESPN.";
- a read of this week with no set lineup in it (an old copy of the extension): the same, once
  a week, but saying to update the extension, then open the league;
- a league whose last scoring period is behind this NFL week gets nothing, whichever week it was
  last read in (an ESPN league that ended in week 17 is silent in week 18). The last week is
  kept with the league, so this holds after the read itself expires (7 days);
- Sleeper's news can't be had and the read is more than 15 minutes old: the same
  "wasn't checked" message as for Sleeper, 20 minutes before kickoff.

### When the NFL schedule file can't be read

Every alert starts from the week's kickoffs in nflverse's schedule file (on GitHub). The last
good file is also kept on the server's volume (`schedule.json.gz` in the kept-copies folder),
so a restart while GitHub is down still has it: for kickoffs, venues and byes it is used up
to 7 days old, with Sleeper's kickoff times laid over it as always. Betting lines still go
after 12 hours, so an old copy never suggests a defense. With no file and no copy the week's
kickoffs come from Sleeper's scores feed (a list under 13 games isn't used; an answer is kept 3 hours, a failure only 1 minute, so the week returns within a minute of the feed coming back): alerts and the
Lineup tab's locks work, with no venues, so no rain rule. With none of the three the loop has
nothing to go by: one warning a day in the log, and `/healthz` shows `schedule: failed` with
`scheduleLastOk`, the time of the last good read of the file.

## How it works

| Piece                                                                          | Where                                                                                                                                                                                          |
| ------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Home-screen app                                                                | `clients/src/dashboard/public/manifest.webmanifest`, icons and iPhone opening pictures drawn by `clients/scripts/icons.mjs`, the head of every page from `clients/scripts/app-head-plugin.mjs` |
| Service worker: shows a push, opens its link, and shows the "No signal" screen | `clients/src/dashboard/public/sw.js`                                                                                                                                                           |
| The "No signal" screen                                                         | `clients/src/dashboard/public/offline.html`, `offline.js`                                                                                                                                      |
| The card                                                                       | `clients/src/league/PhoneAlerts.tsx`, `phone-alerts.ts`; the link a tap opens in `deep-link.ts`                                                                                                |
| Whether to alert, and the words                                                | `backend/src/ontheclock/alerts_push/decide.py`                                                                                                                                                 |
| The Sunday waiver alert's time and words                                       | `backend/src/ontheclock/alerts_push/sunday.py`                                                                                                                                                 |
| The Thursday to Saturday waiver message's time and what counts as news         | `backend/src/ontheclock/alerts_push/midweek.py`                                                                                                                                                |
| The five-minute loop and the Sleeper read                                      | `backend/src/ontheclock/alerts_push/loop.py`                                                                                                                                                   |
| The ESPN read                                                                  | `backend/src/ontheclock/alerts_push/espn.py`                                                                                                                                                   |
| Rain: the rule and the forecast read                                           | `backend/src/ontheclock/lineups/rain.py`, `adapters/hrrr.py`, `adapters/grib2.py`                                                                                                              |
| Routes (`/api/v1/alerts`)                                                      | `backend/src/ontheclock/api/alerts.py`                                                                                                                                                         |
| Encryption (RFC 8291), signature (RFC 8292), sending                           | `backend/src/ontheclock/alerts_push/webpush.py`                                                                                                                                                |
| Phones, the all-leagues setting and the server's signing key                   | `backend/src/ontheclock/alerts_push/store.py`                                                                                                                                                  |
| The look-up of leagues for the switch                                          | `backend/src/ontheclock/alerts_push/all_leagues.py`                                                                                                                                            |

The signing key is made on the first start and kept in `phone_alerts.sqlite3` beside the
accounts file, sealed with `ONTHECLOCK_DATA_KEY`. There is nothing to set up. Without the
accounts file or the data key the feature is off and the card says so. With a changed data
key the feature is off and nothing is deleted: setting the old key back brings every phone
back. If the old key is lost, `ontheclock admin accounts drop-unreadable` makes a new
signing key, and after a restart each phone has to turn alerts on again. A damaged
`phone_alerts.sqlite3` is moved aside and a new one started at the same start.

The encryption is written on `cryptography` and `httpx`, which the server already had,
and checked byte for byte against the RFC 8291 example; `pywebpush` would have added
`aiohttp`, `requests` and more to the image.

## Reaching the phone, clearing itself, and the test (issue #1924)

**The standard message.** Since iOS 18.4 Safari can show a "declarative" push and open its
page even when our worker is gone or fails ([W3C Push API](https://www.w3.org/TR/push-api/),
[WebKit](https://webkit.org/?p=16535)). Without it such an alert is lost, and Apple can stop
delivery after a push that shows nothing. Every message gets this form where it leaves the
server (`declared` in `webpush.py`, called by `Sender.send`), beside the fields it had, which
every other browser reads. It needs the server's https address (`ONTHECLOCK_PUBLIC_URL`,
else Railway's domain). The text goes twice, so a message over 3,000 bytes that way goes
without the new part; text is never cut. A recap for very many leagues with long emoji names
is such a message. Safari hands the worker the notification and no data, and `sw.js` reads
either.

**Old alerts.** A message carries `until`, the moment it stops mattering: the kickoff, the
claim run, the last draft's start or the last trade deadline it names. A recap, the test and
account messages have none. A worker can't wake at a set time, so an alert past its time comes
down at the next push, or when the app comes to the front (`app-mode.js` tells the worker).
The kickoff reminder also takes down the messages it repeats: those with the same `thread`
(one kickoff, the same leagues). Every `tag` stays unique. A line that is never repeated ("No
one on your bench can fill in") goes with the message the reminder replaces.

**The test alert.** The worker tells our open pages when a push tagged `test` arrives. The
card and the Account page then say "It arrived.", or after 15 seconds that it hasn't, with
what to check.

**Only a real iPhone can confirm:** that iOS shows the standard message when the worker fails
and opens the right page on a tap; that the worker is given `event.notification` as the
specification says; that closing an alert and the number on the icon behave there; and that
the test alert's answer reaches the Home Screen app. Alerts also need the server's data key
(#216).

## No signal

The app opened from the home screen registers the worker (`boot-guard.js` loads
`app-mode.js`); in a browser tab it comes only with **Turn on alerts**. When a page can't
be fetched (no network, 12 seconds of silence, or a 502, 503 or 504 during a deploy) the
worker shows `offline.html`, which reloads by itself when the phone is back online or the
server answers again (asked every 15 seconds). Pages are always asked of the network first
and are never cached, so a deploy still reaches phones at once. Only `offline.html` and `offline.js` are kept (and the record below).

**The lineup on that screen** (issue #2981). `offline.js` reads this device's `localStorage` and
nothing else: the League pages' kept answers (`ontheclock.league.last.v1`) and whose they are
(the access key's mark, else `ontheclock.account.mark.v1` while the sign-in note says signed in).
It lists, for at most three leagues, the starters as set (and the bench where the answer holds
one), with the week and the time they were read. No suggestion, points or chance is shown, and
nothing older than seven days or from an earlier week of games. A league with no set lineup (best
ball, knocked out, starters not known) gets no card. Signing out removes all of it.

One more page can be kept, only when the person asks: **Keep on this phone** on the cheat
sheet writes it to its own cache (`otc-sheet-v1`, `site/kept-sheet-store.ts`) at
`/app/kept-sheet.html`, registering the worker if need be and asking nothing about alerts.
The worker answers that address from the cache only, with a policy that lets the page load
and run nothing, and the "No signal" screen then has **Open your cheat sheet**. An update
of the worker keeps it; **Remove**, signing out, another key and deleting the account
remove it.

**To switch it off** (the worker is what a broken screen would break): ship `sw.js` without
its `fetch` listener. The file is served with `no-cache` and is fetched again on each
opening, so phones pick the change up by themselves. Push alerts are unaffected.

**Changing the screen:** `sw.js` names its cache after a hash of the two files, and
`tests/offline.test.ts` fails until the name is updated.

## Where a tap lands, and the number on the icon

A tap goes to the home-screen app if it is open (moved to the link if it shows another
page), else opens the app where it is installed, else uses a League tab in the browser,
else opens a new window. The worker can't see which window is the app, so it asks each
page (`app-mode.js` answers `standalone` or `browser`; 300 ms of silence counts as
browser). The League page opened from the home screen writes the word `installed` in the
browser's cache; nothing else is in it. The Guide, Privacy and Terms pages don't answer,
so an app showing one of them isn't seen as the app.

The icon (an iPhone's Home Screen app with alerts allowed, or an installed app on a
computer) shows the jobs waiting: those This week lists, added up over the leagues, without
the ones marked done (#2041, `site/app-badge.ts`). It never asks for permission, and Android
shows its own dot. This week and Your leagues set it; each job's kickoff or claim time is
kept with it, and the app drops the ones that have passed each time it comes to the front.
Signing out and switching accounts clear it, and the account page has a switch ("Number on
the app's icon", on to begin with).

When an alert with a job arrives (lineup or waivers, not a recap, draft, deadline or test
alert) the worker sets the number to the job alerts still on the screen, at least 1; opening
the app puts the true number there. A tap on an alert clears it. **The worker can't wake by
itself:** where a job's time is less than 12 hours away, the number can stay on a closed app
until it is next opened.

A phone asleep for days may drop the worker; a tap on an iPhone then opens the start page,
which is League. **Not tried on a real iPhone.** To check once: send a test alert with the
app closed and tap it, then again with the app open on the Board. Write the outcome here.
(WebKit bug 268797 reports that opening a window while the app is open can be unreliable.)

## All my leagues

**Alert me for all my leagues** looks the leagues up for you, so a league you join later,
or next season's, is alerted without a visit. The server keeps one setting per account
(sealed, in `phone_alerts.sqlite3`): on or off, whether the waiver alerts come too (off at
first), your Sleeper username (taken from the page you turned it on from) and your time
zone.

- **The look-up** runs when you switch it on, when the card is opened and the last look is
  over 10 minutes old, and once a day from the five-minute loop. Sleeper: your leagues for
  this season, skipping ones still in pre-draft, drafting or complete. ESPN: this
  season's leagues the extension has sent; an ESPN league is alerted as soon as it has a
  lineup to read (see below).
- **Failure**: if Sleeper or the ESPN store can't be read, or a look takes too long (12 s
  when the page asked), the list from last time stays and the look tries again in an
  hour. A league you ticked by hand is never dropped or replaced by a look.
- **An ESPN league stays** when a look finds none of it (ESPN's read of a league expires
  after 7 days without a visit): it stays, and says "couldn't check" as a ticked one does,
  until ESPN leagues of a newer season are found or you leave it out.
- **The look comes after the alerts** in each five-minute round, so a slow Sleeper never
  holds back an alert that is due.
- **Ten leagues is the most.** Ticked leagues come first, then leagues with a lineup
  ready, then the lowest league number. The rest are named on the card ("Left out").
- **Leaving one out**: unticking a found league remembers that league (hashed) so a look
  doesn't bring it back; ticking it again undoes that. Switching off drops the found
  leagues and keeps the ones you ticked.
- **Fairness**: the loop reads one league per account per round, under one time limit, so
  an account with ten slow leagues can't starve the others; reads that finished are
  still sent.

## Reminders before a draft (issue #1347)

**Before my drafts** on the Account page, and **Remind me before my drafts** under the list of
what is left on the Draft page. Turning on **Alert me for all my leagues** turns it on too, and turning that off
turns it off.

- **The evening before**, a day ahead of the draft's own clock time (7 PM instead when
  that falls between 9 PM and 9 AM): "Draft Saturday at 7:00 PM", then "Alpha. You pick
  4th." It names the day, never "tomorrow", which is wrong when it is read the next morning.
- **An hour before**: "Your draft starts at 7:00 PM", then the same line. A Sleeper draft's
  tap opens it on the Draft page, an ESPN one opens the Draft page on that league. For ESPN both
  say to use a computer with the extension.
- **Several drafts at once** share a message ("2 drafts coming up"), with the day and time
  on each league's line.
- **A moved draft** says "Draft moved to Sat 6:00 PM" once something was already said, then
  reminds for the new time; between 9 PM and 9 AM it waits for the morning, unless the new
  time is less than 3 hours off. A draft now starting within the hour gets the hour's message
  at once. A cancelled or finished draft says nothing.
- **Where the date comes from**: the daily look (Sleeper: your leagues that haven't
  drafted; ESPN: the league pages the extension sent). A Sleeper draft due within a day is
  read again every 15 minutes and when a reminder is due; others only when due. An ESPN date
  from a visit over 7 days old says so.
  Mock and practice drafts are never reminded about.
- **A server that was stopped** still sends the hour-before message up to the start, and
  the day-before one until 3 hours before.
- Times are in the time zone kept with the alert settings, or Eastern with "ET".

The code is `backend/src/ontheclock/alerts_push/draft_day.py`; what was said is saved
before it is sent, sealed, in `phone_alerts.sqlite3`.

## When my pick is near (issue #1492)

A switch on the Account page, **When my pick is near**, off until you turn it on. It is for a
phone in a pocket during a live draft.

- **One message a turn**, two picks before yours: "Two picks away in Alpha." With a clock of
  30 seconds or less a pick it goes three picks ahead. Two picks in a row (a snake's turn)
  get one message. A paused draft gets none.
- **A slow Sleeper draft** (over ten minutes a pick) gets its message when your turn comes; see
  below.
- **The names** are the first two of the plan the live page would show ("First on your list:
  A, then B."). The advice for the board is asked for once a turn, only for an account with
  the switch on; advice already worked out is reused. After 10 seconds, or when there is
  none, the message says to open the draft instead. It never says "take", and holds nothing
  but the league's name and two players.
- **Not while you're looking**: no message while a page of yours with that draft is on a
  screen (the page tells the server when it is hidden). The extension's panel doesn't count,
  since an ESPN draft room can sit open with nobody at the computer.
- **Which drafts**: your Sleeper drafts (followed from ten minutes before their time, with no
  page open) and ESPN drafts while the extension is in the room.
- The turn is saved, as a keyed hash of the draft and the pick number, before the message is
  sent, so a restart or an undone pick doesn't send it again.

The code is `backend/src/ontheclock/alerts_push/pick_near.py` (with `pick_rooms.py`), looked
at every three seconds.

### When you're up in a slow draft (issue #1355)

The same switch. A draft with over ten minutes a pick runs for days, so nobody keeps the page
open for it.

- **One message a turn**, when the pick is yours: "You're on the clock in Alpha. First on your
  list: A, then B." Two picks in a row get one message, and an undone pick no second one.
- **Not at night**: nothing between 10 PM and 8 AM, your time. A turn that came at night is told
  at 8 if it is still yours; if you or the clock made the pick meanwhile, nothing is sent. A
  short clock that runs out in the night is therefore not warned of.
- **The names** are the advice for that board before the whole-draft check, which a message
  never starts: the page may put another player first once it has checked.
- The board is read again right before sending, so a pick made meanwhile stops the message.
- **Which drafts**: Sleeper's, at most three an account, until nobody has picked for 14 days.
  ESPN's and Yahoo's rooms are only read while open on a computer, so slow drafts there get none.
- **What it costs**: the draft is not followed and takes no place. It is looked up every two
  minutes (one read, as every draft of an account with the switch on), and the board is read
  when somebody has picked and every 15 minutes (three reads, six when the league isn't kept).
  Fifty slow drafts are at most about 45 Sleeper reads a minute (worked out, not measured), and
  none in the night but the lookup.

The code is `backend/src/ontheclock/alerts_push/slow_draft.py`.

## Off-season news in my leagues (issue #3046)

A switch on the Account page, **Off-season news in my leagues**, off until you turn it on.

- **At most one a week**, on Tuesday from 9 AM the phone's time (none after 9 PM), February
  to September and only until the league is in season.
- **Only when there's something**: the week's rows (the ones the Off-season card
  shows) hold at least one of your own players, or two of your leaguemates'.
- The title is the first row ("Al Runner: now with the Jets"); the line under it says whose
  he is and how many more there are. A tap opens the card. With more than one league, the
  one with the most of your own players is told. No row says whether a change is good.
- **Which leagues**: the Sleeper and ESPN leagues ticked on the Account page (the first five
  read). An ESPN league is read from the account's kept copy of its last season, so one with
  no copy says nothing.
- The week told is saved before the message is sent, so a restart doesn't send it again.

The code is `backend/src/ontheclock/alerts_push/news_day.py`.

## Week recap (issue #1107)

**Your final score, and Tuesday's recap**, a switch on the Account page, off until you turn it on; it works with or without
the kickoff alerts. One message a week:
Tuesday from 9 AM your phone's time (to 9 PM; Wednesday too, for a week with a Tuesday
game or facts that came late), once the week is finished and its facts are ready. The
title is the lead game's built-in headline (never a paid writing), and a tap opens the
league's **Week recap** page. Leagues that are ready together share one message. An ESPN
league is told only when the history the extension last sent holds the week just played.
Which week was told is kept, sealed, with the league; no team name is. The NFL's last
week gets its message too: for four days after the season's last kickoff the schedule gives
an empty week after it (`ended_slate` in `waivers/matchup.py`).

The code is `backend/src/ontheclock/alerts_push/recap_day.py`.

## Telling the owner about sign-ups

When someone signs up, the phones turned on for alerts by an account in
`ONTHECLOCK_ADMIN_EMAILS` get a message. The first in an hour goes at once; after that at
most one an hour, which counts everything since the last; nothing from 10 PM to 8 AM
Central (it goes at 8). It holds numbers only, never a name or an email. The switch and a
test button are on `/admin/usage`, and a tap opens that page. It needs the accounts file,
the data key and `ONTHECLOCK_USAGE_COUNTS` on.

## Reading them again (issue #1981)

An alert swiped away, or sent while the phone was off, can be read on the Account page:
"Messages from the last two weeks", at the end of the alerts card. It lists the time (in the
phone's zone), the title and the text, newest first. A tap goes where the alert's tap goes. Once
the message's `until` has passed it is dim, says what it was for ("before kickoff, Sun 1:00 PM")
and leads nowhere. **Not delivered** marks one no phone's push service took. "Sent" means the
push service took it, not that the phone showed it.

This week says "An alert didn't reach your phone. Read it." when one composed today reached no
phone. It comes with the lineup's answer (`missedAlertAt`), so nothing moves.

- Each of the four senders (the loop, the recap, the draft reminders, the trade deadline) calls
  `alerts_push/kept_messages.py` once per message. The test alert and the messages to the
  operator are not kept.
- Table `messages` in `phone_alerts.sqlite3`: at most 40 an account and 14 days, checked at each
  write and by the daily clean-up. The words are sealed with the data key and never logged.
- A message with a tag already kept replaces it, and a later try replaces the one no phone took
  about the same leagues and kickoffs.
- A write that fails never stops a message.
- Nothing Yahoo said is written down ([YAHOO_SEASON.md](YAHOO_SEASON.md)): a message about a
  Yahoo league is kept with its time and link, without its words.
- `GET /api/v1/alerts/messages` reads them; `DELETE` on the same path empties the list.

## Limits that keep it safe

- Only https addresses of the browser makers' push services are accepted
  (`fcm.googleapis.com`, `*.push.apple.com`, `*.push.services.mozilla.com`,
  `*.notify.windows.com`), no redirects, 5 seconds a send.
- No push address is ever written to a log.
- At most 5 phones an account; one phone notifies one account. A phone the push service
  answers 404 or 410 for is removed, and the account keeps when: the League card and the
  account page say "Alerts to one of your phones stopped on <day>" until a phone is added
  again or all are turned off.
- Signing out of the site does not turn a phone off: use **Turn off**, or delete the
  account.

## Testing it

`backend/tests/unit/test_alerts_*.py` (the loop is driven by a clock, with no real
waiting), `clients/tests/phone-alerts.test.tsx` and
`service-worker.test.ts`, and `clients/tests/e2e/alerts.e2e.mjs` (a real Chromium with
the real service worker; only the browser maker's push service is stood in for). What no
test can show is a real phone receiving one: press **Send a test alert** on it.
