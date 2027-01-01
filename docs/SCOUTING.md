# Scouting report (before the draft)

`/app/scouting/` shows, for a Sleeper league, one card per leaguemate:

- the **draft habits that repeat** from one season to the next, from the league's past
  drafts (up to 3 seasons), next to the rest of the league's average in the same drafts;
- the habits that **don't repeat**, named under "No pattern" without values;
- how much history it rests on ("1 season: low confidence", "2 seasons", ...);
- once the draft order is set, the **likeliest players for each of their picks in rounds 1-2**.
  Until then only round 1, for no team ("1st pick"), and nobody's habits count in it.

API: `GET /api/v1/sleeper/leagues/{league_id}/scouting` (token or account, like every
route). Code: `backend/src/ontheclock/scouting/`. The in-draft habit lines of the panel
(PR 147) read past drafts through the same function, `sessions/habits.manager_drafts`.

## First picks

Under the habits, each leaguemate's **first three picks of each past season** (up to 5,
newest first; in an auction the three dearest, with the price), from the same drafts and
with the same people left out (`scouting/firsts.py`). Kept players and picks with no name
are left out. An ESPN report's saved copy never holds them: after a restart the block is
missing until the extension sends the league again, and a note says so.

## Which habits are shown

A habit is shown only if a manager's value in one season predicts their value in the
next season of the same league. Each value is read **against the rest of that draft**
(a league where everyone waits on QB makes nobody a QB-waiter). The bar was set before
the first run (issue #311): Pearson r >= 0.3 and the 95% interval's lower end above 0,
the interval from resampling league pairs.

Measured on the Sleeper crawl shard of 2026-12-11 (8,826 drafts, 5,070 usable, seasons
2024-2026); `python -m ontheclock.scouting.repeatability --corpus DIR --adp FILE --json
backend/src/ontheclock/scouting/repeatability.json` remakes the table the code reads.

One season of history (870 league pairs, 7,950 manager pairs):

| Habit | r | 95% interval | Shown |
|---|---|---|---|
| First QB (round) | 0.235 | [0.205, 0.265] | no pattern |
| First TE (round) | 0.130 | [0.105, 0.157] | no pattern |
| First K (round) | 0.368 | [0.333, 0.402] | **yes** |
| First D/ST (round) | 0.344 | [0.310, 0.375] | **yes** |
| RBs in rounds 1-5 | 0.127 | [0.102, 0.156] | no pattern |
| WRs in rounds 1-5 | 0.112 | [0.087, 0.138] | no pattern |
| Reach rate (rounds 1-8) | 0.191 | [0.159, 0.221] | no pattern |
| Rounds ahead of ADP (rounds 1-8) | 0.274 | [0.220, 0.326] | no pattern |
| Players kept (keeper leagues) | 0.219 | [0.058, 0.381] | no pattern |
| Favourite NFL teams (share) | 0.043 | [0.037, 0.048] | no pattern |
| PR 147 lines (QB early, waits on QB, TE early, RB/WR-heavy start, reaches, K/DST early) | 0.03-0.24 | | no pattern |

Two seasons of history, averaged (281 league pairs, 2,390 managers): First K 0.431,
First D/ST 0.448 and **Rounds ahead of ADP 0.332 [0.265, 0.402]** pass; First QB 0.276
and everything else stay below the bar. A manager with 2+ seasons is read with this
table (more seasons only repeat better). The two-season table was added after the
first run showed one season is short; it uses the same pre-set bar, but it is still a
second look at the data. **Rounds ahead of ADP is the weakest of the three habits
shown**: it passes only on the two-season table (0.332, interval low 0.265, just over
the bar), so read it as a lean, not a rule.

Not measurable on the corpus, so not shown: **autopick share** (the corpus keeps no
autopick flag) and ESPN-only fields.

## Predicted picks in rounds 1-2

`LivePredictor.early_picks` simulates the draft from its first pick with each manager
started from the league's past drafts (the live predictions' own priors). Checked with
`python -m ontheclock.scouting.early_check --corpus DIR --models DIR` on the model
trained through 2025 (test season 2026, the half of drafts not used for ADP, only
drafts with the same league's 2025 draft): 243 drafts, 5,458 picks, 2,000 runs each.

| Version | Brier per pick | Actual pick among the 3 shown |
|---|---|---|
| Pick model + league history (shown) | 0.8774 | 41.1% |
| Pick model, no history | 0.8792 | 40.5% |
| ADP only | 0.9227 | 37.8% |

Model + history vs ADP only: -0.0453 [-0.0517, -0.0389]; vs no history: -0.0018
[-0.0025, -0.0010]. Shown shares are close to what happened (8% -> 8%, 13% -> 13%,
24% -> 21%, 40% -> 55%, 61% -> 69%, 78% -> 74%).

## Privacy

- People are named by **team name** only (else "Team N"). No account or display names,
  no league ids are stored or logged.
- People on the exclusion list (`ontheclock.privacy`) are never shown and their picks
  don't count toward league averages. Without that list configured, no past drafts
  are read (team cards show names only). When the list is configured but can't be
  read, nobody is shown at all: anyone could be on it.
- Reports are kept in server memory for 30 minutes per league (at most 64): public
  Sleeper data, nothing per account, nothing on disk.

## The person's own notes

A person can write down what they know of each leaguemate (issue #3047): up to 280
characters and up to three quick marks. They are **said, not measured**: they stand apart from
the report's habits and change no number.

- Written on this page and in a team's view on the League page. Read here, on the live draft
  page (the teams before your next turn, the Opponents list and the laptop's column) and, only
  when switched on for that visit, as the cheat sheet's last page. Never in the extension's
  panel, the big screen, a kept sheet, a recap or a shared picture.
- `GET /api/v1/mate-notes/{platform:league}`, `PUT .../teams/{team}` and
  `PUT .../questions/{id}` (`api/mates.py`, `board/mates.py`), kept sealed in the
  `board-notes` store, for the account that wrote them only.
- A Sleeper note belongs to the person: it moves when they change teams, and is carried once to
  the league renewed from this one. An ESPN note belongs to the team's number. When someone
  may have changed (a Sleeper person who is gone, an ESPN team with another name in a new
  season) the page asks once whose the note is now.

## Which league

The page scouts the league named in "Your league" (the bar at the top, shared by every
draft prep page: `ontheclock.setup.v1`): a Sleeper league (filled in from its link and
your username) or an ESPN league the extension sent. It has no league box of its own. A
choice is passed between the League page and the record when it is made, never when a
page opens (`clients/src/site/league-link.ts`), so the newest choice wins: a league chosen
on the League page (or by a tapped alert) is written into the record, which then says
"settings: check these" until they are filled in from that league or edited; a league
filled in on a prep page is the League page's league too. A record that names no league
borrows the League page's league for the visit, saving nothing.

## ESPN leagues

ESPN answers a private league's past seasons only with the member's own login, so the
server can't read them. The extension does, on the ESPN league page (the same reader as
the League page's waivers and history, `clients/src/extension/espn-scouting.ts`):

- It reads this season's league (its draft counts once finished) and up to three earlier
  seasons with their drafted players, the same way the draft room does (PR 144).
- Teams are sent with their **name** and **owner key** (the hash made in the page); an
  ESPN account id never leaves the page, and the server drops any value that isn't a key.
- `POST /api/v1/espn/leagues/{id}/scouting` makes the report (habits only: the coming
  upload waits for no predictions), refreshes
  a league the account has shared and saves nothing otherwise (`keep_history`: exclusion
  list, encryption, deletable on the account page), and keeps the report in server memory for
  7 days, at most 10 leagues per person (`scouting/store.py`, registered as account
  data `espn-scouting`). `GET` the same path returns it.
- After those 7 days, `GET` answers with a report worked out from the copy of last season
  ([PRACTICE.md](PRACTICE.md), "Over the winter"): `lastSeason: true`, one past draft, and the
  day the league was last read. Anyone on the exclusion list is left out of it each time.
- `GET` also works out the likely picks in rounds 1-2 (round 1 by pick while no order is set)
  from the copy of the league sent for practice (`POST .../practice`) and each team's starting
  style, and remembers them until either is sent again. Without a copy the note says to open
  the league on ESPN. An auction, a finished or running draft and a keeper league have none,
  and say why.
- ESPN is read again at most every 6 hours; in between the kept snapshot is sent again
  (the server forgets reports at each deploy).
- The page's ESPN tab lists the leagues the extension sent (`GET /api/v1/espn/leagues`)
  and shows how old the report is.

The extension must be rebuilt and reloaded for this to start.
