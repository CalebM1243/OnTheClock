# Yahoo leagues all season

The League pages (Lineup, Waivers, Trades, power rankings, playoff odds, report cards,
rivalries, the week's story) for a Yahoo league, read through Yahoo's official Fantasy API
with the person's own Yahoo sign-in ([issue #1139](https://github.com/CalebM1243/OnTheClock/issues/1139)).
**Read-only**: the permission asked for is `fspt-r`, and the code can only send GET.

Behind the `yahoo_leagues` feature, off by default ([DEPLOY.md](DEPLOY.md), "Yahoo leagues").
Nobody has run it on a real league yet: it was built from Yahoo's documentation, against a
made-up Yahoo. See "To confirm with a real league" before switching it on.

## How it works

```
League page -> /api/v1/yahoo/leagues/{id}/waivers
                 the Sleeper route's own code, with this person's services
                   YahooLeagueClient (a SleeperClient to its callers)
                     /league/.., /user/.., /draft/..  -> Yahoo, put into Sleeper's shape
                     projections, schedule, trending  -> the server's Sleeper client
```

Every season page already works from Sleeper's shape of a league. So the only new part is a
translation, and a Yahoo league gets each fix and each better number the day a Sleeper
league does.

| Part | Where |
|---|---|
| Yahoo's JSON made plain | `adapters/yahoo/answers.py` |
| The translation (pure functions) | `adapters/yahoo/season.py` |
| Calls, refusals, the pause Yahoo asks for with HTTP 999 | `adapters/yahoo/season_api.py` |
| The Sleeper-shaped client, what is kept and for how long | `adapters/yahoo/season_client.py` |
| Connecting, tokens, disconnecting | `yahoo_accounts.py`, `yahoo_wiring.py` |
| Routes | `api/yahoo_season.py` |
| The made-up Yahoo and its Sleeper twin | `backend/tests/yahoo_season/` |

**League ids.** The pages' league id is digits only, as Sleeper's: Yahoo's `461.l.6288`
(game 461 is one NFL season) is `461000006288`.

**Players** are matched to Sleeper's list by team (defenses), by Sleeper's record of Yahoo
ids, then by name, position and team. A rostered player none of that finds has no numbers;
`/format` names him (`unmatched`) and the page says so.

**The main test**: the made-up league exists twice, on a made-up Yahoo and a made-up Sleeper,
and every route must give both the same answer (`tests/unit/test_yahoo_season_pages.py`).

## People's data

* Yahoo's password is never seen. One refresh token per account is stored, sealed with the
  data key and bound to the account (`yahoo.sqlite3`).
* What is read of a league stays in memory: 20 seconds to 15 minutes before it is read
  again, and dropped half an hour after the person last opened a Yahoo page.
* Only what the pages read is kept, up to a set size for each person and for everybody
  together; past that the oldest is read again when it is needed.
* Signing out ends a Yahoo sign-in that is under way. A Yahoo account already connected stays
  connected.
* Managers' nicknames, email addresses, pictures and Yahoo ids are removed from each answer
  before it is kept. A manager becomes a mark made with a key that is new at every start,
  so the same person can be told apart in two seasons and nowhere else.
* The chosen league is kept with the account ([#1395](https://github.com/CalebM1243/OnTheClock/issues/1395)): its number only,
  given out only while Yahoo is connected, and cleared on Disconnect.
* Disconnect and deleting the account remove all of it. Yahoo documents no way for an app to
  hand a token back, so the page says where a person can also remove the permission at Yahoo.
  When Yahoo ends the permission itself, the marks on trade ideas stay (they are the person's
  own), and the account page offers to delete them without connecting again.

## On the pages

* The League page's chooser offers Yahoo where the switch is on for the account
  (`clients/src/league/YahooLeague.tsx`), and lists the leagues of the connected account.
* Yahoo is connected and disconnected on the account page (`clients/src/account/YahooCard.tsx`).
* A page of someone who hasn't connected, or whose permission Yahoo ended, gets HTTP 424 with
  one of two sentences, and shows "Connect Yahoo" in place of "Try again". One press goes to
  Yahoo's own page (`clients/src/site/ConnectYahoo.tsx`). A yes asked for on the League page
  leads back there, any other to the account page, which also says what went wrong. The server
  is told which of the two by name (`POST .../account/connect?back=league`), never an address.
* When Yahoo doesn't answer, every page says so by name, from the server's sentence.
* The account keeps a league's number only. A second device takes the name from the league's
  own answer and keeps it in that browser.
* First in the footer: "Fantasy data provided by Yahoo Fantasy", with a link to the league.
  Above the footer: which players or scoring rules our numbers leave out.
* The draft prep pages fill themselves in from the league ([#1396](https://github.com/CalebM1243/OnTheClock/issues/1396), `GET .../setup`): teams,
  roster spots, scoring, draft type, date and the person's spot. What Yahoo doesn't say (an
  auction's budget, a spot or date not set) is named on the page, and the source line is in
  "Your league".
* A league read before its draft order was set, or more than a day ago, is read once more when
  a prep page opens, until the draft is done ([#1508](https://github.com/CalebM1243/OnTheClock/issues/1508); Sleeper leagues too). Only fields that still hold
  what the read before gave change (`clients/src/site/last-read.ts`).
* The Draft page shows the chosen league's card from the same `.../setup` answer, read once per
  opening ([#1507](https://github.com/CalebM1243/OnTheClock/issues/1507)): name, countdown and spot, then the draft-is-done or season-over card. It can't
  follow a Yahoo draft live, so it offers practice, the cheat sheet and picks entered by hand
  (`clients/src/dashboard/yahoo-night.tsx`). A Sleeper draft still to come goes first.
* Practice uses a Yahoo league's settings: we have nothing on its managers.
* Keepers fills in the person's own players in one tap (`GET .../keepers`). Yahoo doesn't say
  what a keeper costs, so every cost is left to the person.

## The playoffs

Yahoo sends no bracket, so one is made (`adapters/yahoo/playoffs.py`) and given to the odds
in the shape of Sleeper's `winners_bracket`.

* Each team's `playoff_seed` says who is in and who rests. Each playoff week's scoreboard is
  read up to this week; its games between teams still in are taken as Yahoo has them, unless
  marked `is_consolation` or not `is_playoffs`. Rounds Yahoo hasn't set follow the seeds.
* A finished game of one week goes to `winner_team_key`; else to the higher points, a tie to
  the better seed.
* Without a seed for every playoff place, the page says "Yahoo doesn't share the bracket, so
  this one follows the seeds." A scoreboard that can't be read still says "could not be read".
* A team with a week off is not on the scoreboard. Its points are its starters' points from
  that week's rosters, read only for a playoff week with a team missing. If that read fails
  the week counts without it. So power rankings count it, as they do on Sleeper.

## Free now or on waivers

Yahoo's settings don't say enough to work out who can be added now, but Yahoo says it of
each player. So once the Waivers answer is made, one call asks about the players in it
(`/league/{key}/players;player_keys=.../ownership`, at most 25, the moves first), and only
their tags are filled in (`api/yahoo_addable.py`): `freeagents` is "now", without a bid;
`waivers` is "claim". The players, their order and every number stay as they were.

* Yahoo's word is taken during games too: in a league with weekly waivers Yahoo moves
  a player to waivers itself when his game starts (help.yahoo.com, SLN8826 and SLN6811).
* It asks once, waits three seconds at most, and keeps the answer as long as the rosters
  (`LIVE_SECONDS`). A refused or slow answer leaves the page as it was: no tag.
* Only for players whose Yahoo id is known: from the league's rosters and moves this
  season, or from Sleeper's list, which has it for 69 of its first 200 players and for
  few rookies. The others say "Check waivers", as every player did before.

## Marks on trade ideas

"I offered this", "Not interested" and "Your offers" work as on Sleeper leagues
(docs/TRADES.md, "Remembering offers"), through the same store. Nothing is sent to Yahoo.

* **Kept**: the players' ids, the other team's number, the week and our own points, sealed.
  Not kept: any name. Team and player names are read again when the list is shown, and
  what the page sends as the team's name is dropped.
* **Deleted** with the connection: disconnecting on the account page removes the marks of
  every Yahoo league, and one being saved at that moment. Also with Undo, and with the
  account. When Yahoo itself ends the permission they stay for a new connection, as they
  hold nothing Yahoo wrote; disconnecting or deleting the account still removes them.

## Scouting report

`GET /api/v1/yahoo/leagues/{id}/scouting` is the report of a Sleeper league
(docs/SCOUTING.md), made by the same code from the Yahoo drafts put into Sleeper's shape.
The page shows it for the Yahoo league chosen on the League page.

* **Past seasons.** `renew` names the league a season earlier; this season's finished draft
  and the ones before it count, three in all. Yahoo shows a past league only to people who
  were in it: an earlier one the reader wasn't in is noted and the report stops there.
  About 20 calls for three seasons, made one league at a time.
* **Who is who.** A manager is followed by the mark of his account id
  (`YahooAccounts._mark`), which means nothing outside this process and this reader. A
  manager Yahoo hides has no mark: he is nobody but his team of that one season. Team names
  are the only names in the answer or the log.
* **Kept** in memory only: the report with the reader's other Yahoo answers, half an hour at
  most, dropped on disconnecting. Nothing of it is written down or shown to anyone else.
* **People who asked not to be profiled** are looked up by their Yahoo account id (`guid`)
  while an answer still has it (`privacy.OptedOut`): never shown, their picks not counted.
  Without the list no past draft is read; while it can't be read nobody is shown.
  `ontheclock sleeper exclude <guid> --is-id` adds someone. Yahoo has no lookup from a
  nickname to a `guid`, so they have to give us theirs. Where a person finds it on Yahoo's
  own pages is still to be looked up with a real account; what Yahoo's API answers when they
  connect does hold it. Someone who shares a team as its second manager isn't covered: the
  team's habits are shown under the first. A report already made can show them
  for up to half an hour more.
* **It feeds no pick prediction**, and none is shown: that has to be measured first.
* Yahoo's draft results don't say which players were kept, so in a keeper league a kept
  player counts as a pick. The report says so. Its ADP is Sleeper's.

## Not there yet

* An add-now or claim tag for a suggested player whose Yahoo id we don't know (below).
* Waiver, Saturday and kickoff reminder messages for Yahoo (the kickoff, draft day, trade
  deadline and week recap alerts are there: [ALERTS.md](ALERTS.md)).
* Scouting: picks predicted for the first rounds, a pick's keeper mark, and who drafted
  where before the draft is held (below).

## To confirm with a real league

Each is an assumption the made-up Yahoo shares, so no test can catch it ([#1392](https://github.com/CalebM1243/OnTheClock/issues/1392)). Go through them
with `yahoo_leagues=owner`, comparing the page with Yahoo's own.

1. The sign-in completes, and Yahoo accepts the extra `code_challenge` (its documentation
   doesn't mention it). If not, take it out of `YahooAccounts.start` and `finish`.
2. `/league/{key}/teams/roster` gives every team's roster in one call, and with
   `;week=N/players/stats;type=week;week=N` what each player scored. If not, ask team by team.
3. `/league/{key}/transactions` gives the whole season, not one page.
4. The FAAB budget. The settings don't name it: it is taken as 100, or the most any team has
   left if that is more.
5. A two-week championship (`has_multiweek_championship`): only the final, or every round.
6. Scoring: `scoringNotRead` is 0 for a standard league, and a player's points match Yahoo's.
7. The roster spots of leagues with individual defenders, their scoring categories and ids,
   and their `position_type` (`D` or `DP`); and the names Yahoo gives `IR+`.
8. The week changes on Tuesday, and `current_week` with it. The recap alert also takes
   that to mean the week's scores are final.
9. `unmatched` is empty for a normal league.
10. Names: no manager's nickname, email or Yahoo id appears in any answer or log line.
11. How many calls a minute Yahoo allows before HTTP 999 (60 for the whole server for now;
    one league with every page opened takes about 28). Measure it before everyone gets the switch.
12. A free player's tag on Waivers matches Yahoo's own button (Add, or a waiver claim), before
    the week's first game, during games and on Tuesday; and the `ownership` call is allowed.
13. Scouting: `renew` of a renewed league is `461_6288`; a past league's `draftresults`,
    `standings` and old player keys (`461.p.30123`) can still be read; a manager has the same
    `guid` in both seasons, and `--` when hidden; the number of calls stays under Yahoo's limit.
14. The attribution Yahoo asks for is on every page that shows its data: the line is the first
    of the footer. Yahoo's page for its APIs in general (developer.yahoo.com/attribution) also
    asks for a "powered by Yahoo" logo. Check what the Fantasy agreement asks for.
15. The hour trades close on the league's trade end date. Yahoo gives only the day, so they are
    taken to close at its end in the East (`trades/deadline.py`).
16. In the playoffs: each team in `standings` (under `team_standings`) or on the scoreboard
    has a `playoff_seed`, before and after the season; each scoreboard game has `is_playoffs`
    and `is_consolation`; a decided game has `winner_team_key`; a team with a week off is
    missing from the scoreboard; its starters' points add up to the score Yahoo shows. Also:
    what the two weeks of a two-week final look like, and how Yahoo re-seeds.
17. `trade_end_date` is the last day trades can be made, and `draft_time` is there before the
    draft. The alerts name both.
18. Whether Yahoo says that a league is a keeper league, and who was kept: look for `is_keeper`
    on the players of a roster. Until then Draft vs reality grades a kept player as a normal
    pick.
19. Whether the league's answer says it keeps players. Until that is known, the League page is
    given no league kind for Yahoo, so it never says who to keep.
