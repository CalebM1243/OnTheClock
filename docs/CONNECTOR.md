# The Claude connector

Handcuff can be added to Claude as a **connector**: a read-only MCP server at
`<server>/mcp`. Claude (the website, the phone apps, Claude Code) can then ask about your
leagues and get the answers the app gives, with no other service in between.

**For the server's owner only, for now.** Only an account whose email is in
`ONTHECLOCK_ADMIN_EMAILS` can connect. Opening it to other accounts waits for the full
security review (issue #1117) and is issue #1148.

## What it does

Read-only: it can't change a lineup, claim a player or touch a league. Tools (all
`readOnlyHint`):

| Tool | What it answers | Example question |
|---|---|---|
| `my_leagues` | The ESPN leagues the browser extension has read, and the Sleeper leagues of a username (given in the call, or saved on the consent page): platform, league id, season, number of teams, team names, and when ESPN was last read | "Which fantasy leagues do I have in Handcuff?" |

| `lineup_advice` | This week's lineup check: projected points and win chance now and with the suggested changes, each start/sit swap, weak spots, close calls, live score | "Is my lineup right this week?" |
| `waiver_advice` | Free agents worth adding, who to drop, points gained, bid, injury alerts, the most added players | "Who should I pick up?" |
| `league_rosters` | Every team's best players (position, NFL team, injury, rest-of-season points); name one team for all its players | "What does the team I'm trading with have?" |
| `check_trade` | A trade by player names: each side's rest-of-season and weekly-lineup points change and which side is favoured; an unclear or unknown name is asked about, never guessed | "Would giving Alpha for Bravo be good for me?" |
| `season_outlook` | Power ranking with ratings, plus playoff and title chances (the ranking still comes when the odds are not available) | "How does my season look?" |
| `opponents` | The other managers' drafting habits where known, and my head-to-head record against each | "What are the other managers like?" |
| `recent_moves` | The latest trades and pickups (14 days by default, at most 20) and who came out ahead | "What trades happened lately?" |
| `compare_swap` | Adding one named player and dropping another (or the best drop): points gained this week and over the weeks the Waivers page counts, priced the way the page prices a move; whether the league allows it and why not; who has him; the better drop | "Is Bravo for Alpha worth it?" |
| `player_outlook` | One named player: position, team, injury, who has him or free, expected points this week and in later weeks, and where each number comes from | "What do you expect from Bravo?" |
| `matchup` | This week's score: who I play, both totals so far and expected, my lineup with each player's points, who has still to play, win chance | "What's the score?" |
| `standings` | The table: place, wins, losses, ties, points for and against, whether that place makes the playoffs, playoff chance | "What are the standings?" |
| `free_agents` | Players nobody has, by position, sorted by season points, points a game or this week (up to 25), each with injury, bye and whether he can be added now | "Which tight ends are free?" |
| `weeks_ahead` | My team in every week left: expected points, who is on a bye, starting spots nobody can fill | "Who is on a bye soon?" |

For these four, off season, before the draft or with nothing to show the answer is a plain
sentence, not an error. The app has no page with the opponent's whole lineup, so `matchup`
gives their totals and who they have still to play. ESPN standings need the league's moves
to have been read, as the Standings page does.

Four tools are for draft time:

| Tool | What it gives | Example |
| --- | --- | --- |
| `draft_board` | The Board in the league's scoring and size, by position, range of average picks or tier (up to 40): value rank, tier, average pick, projected points, injury, my tag and note | "Which receivers are bargains around pick 40?" |
| `my_draft_list` | My list in its order, with tags and notes; no league needed | "Who did I mark as a target?" |
| `draft_plan` | Draft date, type, my spot and picks, who is likely there at my next three picks (auction: likely prices) | "Who should I aim for in round 3?" |
| `leaguemates_drafting` | Each manager's repeating draft habits, from Scouting | "Who in my league reaches for quarterbacks?" |

They only read. `draft_plan` makes no calculation for a drafted or dynasty league, or while a
live draft is running on the server, and says so. ESPN settings come from the league page the
extension sent.

`compare_swap` and `player_outlook` take player names (an id is not needed); a name that fits two players brings both back to choose from, never a guess. Each of these takes an optional `league` (name or id; not needed with one league; with
several and none named, or a name that fits two, the choices come back instead of a
guess) and an optional `sleeper_username`. Each answer names its week and is cut to
12,000 characters at a whole item, saying what was left out. ESPN answers say when the
extension last read the league and warn when that was over 3 hours ago. A refusal from
the app (404, 409, 422, 429) becomes a plain sentence marked as an error. Only a league
in the list (the account's ESPN leagues, and the Sleeper leagues of the username given, which
anyone's public username can show, as in the app) can be named; nothing else is reachable.

League, team and manager names are written by other people. They only ever appear in named
data fields (control characters removed, length capped), and the server tells Claude they
are data, never instructions.

## Adding it

1. In Claude: **Customize > Connectors > Add custom connector**, with the address
   `https://<your server>/mcp` (name it Handcuff).
2. Claude opens a Handcuff page. Sign in with Google (an admin email), read the consent
   page (who is asking, where your browser is sent back to, that it can only read), and
   press **Allow**. You can type your Sleeper username there so it need not be said each
   time.
3. In Claude Code: `claude mcp add --transport http handcuff https://<your server>/mcp`,
   then `/mcp` to sign in.
4. Ask "Which fantasy leagues do I have?".

ESPN leagues show up after the extension has read them (open each league in Chrome with
the extension, which needs your PC on). A new web address (issue #1116) means adding the
connector again.

## Removing it

* The **connected apps page** (`<server>/oauth/connections`, linked from the account page)
  lists each app, when it connected and was last used, with a **Disconnect** button.
  Tokens stop working at once.
* Deleting the account removes its connections and saved Sleeper username.
* Removing the connector in Claude calls `/oauth/revoke`, which ends the connection too.
* Signing out of Handcuff does not end connections; disconnect them from the connected apps page.

## The switch

`ONTHECLOCK_CONNECTOR`: `owner` (the default) or `off`. Anything else stops the server from
starting, with a message. `owner` works only with Sign in with Google, `ONTHECLOCK_PUBLIC_URL`
and at least one admin email; otherwise the connector is off, every one of its addresses
answers 404 and the rest of the app is unchanged. **`off` is the kill switch**: set it in
Railway and every connection stops working at the restart; nothing else needs to change.

## How it signs in (for reviewers)

OAuth 2.1 written on top of `signin.py`, because the `mcp` package advises against its
built-in authorization server.

* Discovery: `/.well-known/oauth-protected-resource[/mcp]`, `/.well-known/oauth-authorization-server`.
  PKCE **S256 only**, public clients (`token_endpoint_auth_methods_supported: ["none"]`),
  grants `authorization_code` and `refresh_token`, no client registration.
* **Clients** are a fixed list in `connector/clients.py`; a `client_id` is only looked up,
  **never fetched**. Claude Code returns to `http://localhost/callback` or
  `http://127.0.0.1/callback` on any port; Claude's website and apps return to
  `https://claude.ai/api/mcp/auth_callback` (or `claude.com`). The apps' own `client_id`
  isn't in Claude's documentation: any `https://claude.ai/oauth/...` (or `claude.com`)
  address is accepted **for those two return addresses only**, and the first connection
  logs the id (look for `connector: first connection by client`) so it can be pinned. A
  fixed id of our own, `handcuff-claude`, is accepted for Claude's "use your own OAuth
  client" box.
* **Authorize** checks client, return address, `response_type=code`, challenge, `resource`
  and scope before anything else. An unknown client or return address gets an error page,
  never a redirect. Then Google sign-in (the return path `safe_next` accepts only the
  consent step) and a consent page: form token, same-origin check, `frame-ancestors 'none'`,
  and a `form-action` naming the one checked return address (it also covers the redirect).
* **Code**: one use, 60 seconds, bound to client, return address, challenge, resource and
  account; at most 2,000 pending. Using a code twice ends the connection it made.
* **Tokens**: `otm_` access tokens (1 hour) and `otmr_` refresh tokens (30 days), only
  SHA-256 hashes stored in `connector.sqlite3` beside the accounts file. A refresh token
  is replaced every time. Using an **old** one later ends the whole connection; the same
  one sent twice within 10 seconds (a retry or a race) gets a second pair and both work.
  Limits: 10 connections an account (the least recently used goes first), 5,000 token
  rows and 10 MB in the file (past those a new connection is refused).
* **`/mcp` only**: these tokens open nothing else (the shared key, account keys and session
  cookies don't open `/mcp` either). Every call asks the account store again: the account
  must exist, not be turned off, may still sign in and be an admin email, so deleting,
  disabling or demoting an account ends its connections at its next call.
* **Tools call the app's own API in-process** (`connector/inproc.py`) through an ASGI scope
  key only that code can set; only GET routes on a fixed list (and the read-only
  `trade-analysis` POST) can be called.
* Nothing logs a token, a code, a Sleeper username or an email.

## Memory

Importing the `mcp` package costs about 30 MB the first time, and only when the connector
is on (with `ONTHECLOCK_CONNECTOR=off`, or without sign-in set up, it isn't loaded).
