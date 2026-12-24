# Docs index

Every developer doc in this folder, by what you are trying to do. The person-facing user
guide is a page of the dashboard (`clients/src/dashboard/guide/index.html`, served at
`/app/guide/`), not a doc here. CI (`.github/workflows/docs.yml`) fails a pull request
when a doc here is missing from this list, a link or a repository path in any doc is
broken, or an `ontheclock` command in a doc doesn't match the real command line.

## Start here

| Doc                                          | What it covers                                                      |
| -------------------------------------------- | ------------------------------------------------------------------- |
| [../README.md](../README.md)                 | What OnTheClock is, what is built, quick start                      |
| [ARCHITECTURE.md](ARCHITECTURE.md)           | Components, decisions, data model, every page and where its code is |
| [../backend/README.md](../backend/README.md) | The Python service: setup, commands, the API and the live channel   |
| [../clients/README.md](../clients/README.md) | The extension and the dashboard pages: setup, build, layout         |
| [BACKLOG.md](BACKLOG.md)                     | How work is planned: GitHub Issues, labels, claiming an item        |

## Running the service

| Doc                                              | What it covers                                                                                                       |
| ------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------- |
| [DEPLOY.md](DEPLOY.md)                           | The Railway deploy, automatic deploys, new models without a deploy, accounts, Google sign-in                         |
| [DRAFT_DAY.md](DRAFT_DAY.md)                     | One page for draft night: the day-before check, and running the server on the PC if Railway is down                  |
| [MONITORING.md](MONITORING.md)                   | Alerts when the live server is in trouble, the status token, the 15-minute checks                                    |
| [CAPACITY.md](CAPACITY.md)                       | How many drafts one server handles, and what to do when more are needed                                              |
| [SECURITY.md](SECURITY.md)                       | What is kept where, removing someone, what must happen before anyone else gets access                                |
| [DATA_MAP.md](DATA_MAP.md)                       | Everything the server keeps about people and leagues: where, how long, and what deletes it                           |
| [STORE_LISTING.md](STORE_LISTING.md)             | The Chrome Web Store listing and how a new extension version ships                                                   |
| [PROJECTIONS.md](PROJECTIONS.md)                 | The in-house projection system: stat model, news layer, blend, and the nflverse data it reads                        |
| [NEWS_TEST_2026.md](NEWS_TEST_2026.md)           | The plan for the news layer's early read on the 2026 season, with its leak check                                     |
| [PRESEASON_TEST_2027.md](PRESEASON_TEST_2027.md) | The plan for the frozen 2027 projection test (news and expert ranks against Sleeper alone), with the summer calendar |
| [FANTASYPROS.md](FANTASYPROS.md)                 | Dated private copies of FantasyPros projections, rankings and news (your own API key, run by hand)                   |
| [SNAPSHOTS.md](SNAPSHOTS.md)                     | Dated copies of Sleeper's projections and ADP through draft season                                                   |
| [CAPTURES.md](CAPTURES.md)                       | Hourly in-season Sleeper captures for fair waiver backtests                                                          |

## Measuring the advice

| Doc                                              | What it covers                                                                             |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------ |
| [SCOREBOARD.md](SCOREBOARD.md)                   | The current numbers: advice edge, head to head, auction, pick prediction, speed            |
| [BACKTEST.md](BACKTEST.md)                       | Replaying past drafts with the advice, and how the data is kept fair                       |
| [IN_SEASON_TEST_2026.md](IN_SEASON_TEST_2026.md) | The plan for the one test of waiver and trade advice on 2026 leagues, and the seal on them |
| [SANITY.md](SANITY.md)                           | Simulated drafts that flag silly advice rosters (a CI job)                                 |
| [STRATEGIES.md](STRATEGIES.md)                   | Draft strategies tested on real drafts (the `/app/strategies/` page's data)                |
| [ESPN_MOCK_TEST.md](ESPN_MOCK_TEST.md)           | The nightly live ESPN mock draft test                                                      |
| [SLEEPER_MOCK_TEST.md](SLEEPER_MOCK_TEST.md)     | The nightly Sleeper test: rehearsals on a stand-in Sleeper and a signed-out live check     |
| [REAL-LEAGUE-TEST.md](REAL-LEAGUE-TEST.md)       | Checking every ESPN League page feature on a real league's data                            |

## Building pages

| Doc                                  | What it covers                                                                                                               |
| ------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------- |
| [DESIGN-SYSTEM.md](DESIGN-SYSTEM.md) | The shared look of every dashboard page: tokens, header and menu, buttons, tabs, chart colours, and the rules for a new page |

## Draft features

| Doc                                    | What it covers                                                                                              |
| -------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| [ROOM_LIST_ADP.md](ROOM_LIST_ADP.md)   | How a Sleeper room's list brings the prediction's ADP table up to date                                      |
| [ESPN_RANKINGS.md](ESPN_RANKINGS.md)   | ESPN's own ranking as an ESPN room's list (predictions and auction prices)                                  |
| [KEEPERS.md](KEEPERS.md)               | The keeper calculator (`/app/keepers/`)                                                                     |
| [PRACTICE.md](PRACTICE.md)             | Practice drafts against computer leaguemates (`/app/practice/`)                                             |
| [REWIND.md](REWIND.md)                 | Replaying your past Sleeper drafts against the advice (`/app/rewind/`)                                      |
| [PREP_BOARD.md](PREP_BOARD.md)         | The pre-draft prep board: value tiers, ADP sleepers and movers, notes shown as panel badges (`/app/board/`) |
| [SCOUTING.md](SCOUTING.md)             | The pre-draft scouting report: which leaguemate habits repeat (`/app/scouting/`)                            |
| [DYNASTY_TRADES.md](DYNASTY_TRADES.md) | The dynasty trade value chart and trade checker (`/app/dynasty/`)                                           |

## League page features (`/app/league/`)

| Doc                                    | What it covers                                                               |
| -------------------------------------- | ---------------------------------------------------------------------------- |
| [WAIVERS.md](WAIVERS.md)               | The waiver helper and its backtest                                           |
| [LINEUP.md](LINEUP.md)                 | Lineup advice with win odds against this week's opponent                     |
| [ALERTS.md](ALERTS.md)                 | Phone alerts: the home-screen app, Web Push, what is kept and how to test it |
| [TRADES.md](TRADES.md)                 | The trade analyzer: a proposed trade's value to both teams before it is sent |
| [RIVALRIES.md](RIVALRIES.md)           | Head-to-head rivalries across seasons                                        |
| [TRANSACTIONS.md](TRANSACTIONS.md)     | The transaction report card: every trade and pickup graded, and What if      |
| [LUCK.md](LUCK.md)                     | Schedule luck                                                                |
| [PLAYOFF_ODDS.md](PLAYOFF_ODDS.md)     | Playoff and title odds week by week                                          |
| [POWER_RANKINGS.md](POWER_RANKINGS.md) | Weekly power rankings                                                        |

Adding a doc: put it in this folder, add a line here in the same pull request, and link
it from the part of [ARCHITECTURE.md](ARCHITECTURE.md) it belongs to.
