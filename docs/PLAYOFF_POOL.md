# Playoff pool: how the chances did on past playoffs

`/app/playoff-pool/` shows each playoff club's chances and each player's expected points
(`lineups/nfl_bracket.py`, `lineups/playoff_pool.py`). It is an estimate. It has not been
tested as a way to win pools.

## The clubs' chances, 2015 to 2025

Each season was held at the evening the bracket was set: the regular season's lines and
scores, the first round's pairings and lines, and no playoff result. 144 playoff clubs. A
coin flip gives every club an even chance in every game.

| | Ours | Coin flip |
|---|---|---|
| Games played: mean miss by club | 0.67 | 0.76 |
| Games played: root mean square miss | 0.79 | 0.90 |
| Brier score, reaching the divisional round | 0.218 | 0.251 |
| Brier score, reaching the conference final | 0.135 | 0.171 |
| Brier score, reaching the Super Bowl | 0.097 | 0.114 |
| Brier score, winning it | 0.064 | 0.068 |

Lower is better. How often a chance came true, all four together:

| Said | Came true | Cases |
|---|---|---|
| under 20% (mean 8%) | 6% | 298 |
| 20 to 40% (mean 29%) | 28% | 118 |
| 40 to 60% (mean 50%) | 55% | 77 |
| 60 to 80% (mean 69%) | 78% | 49 |

## Against two plainer guesses

**"The better seed always wins"**, the whole bracket filled in the evening it is set, same
144 clubs. Its mean miss in games played is as small as ours (0.68 against 0.67), but it is
far surer than it should be: root mean square miss 0.96 against 0.79, and Brier scores of
0.446, 0.181, 0.153 and 0.125 for the four rounds above, against ours 0.218, 0.135, 0.097
and 0.064.

**The closing betting line**, game by game, 133 playoff games. There is no line for a game
whose clubs aren't known yet, so a whole bracket can't be filled from lines alone. "Page"
is what `/app/playoff-pool/` uses: a game's own line where one is posted (in this check, the
first round), else our ratings from the bracket-set evening.

| | Favorite won | Brier, all 133 games | Brier, the 77 after the first round |
|---|---|---|---|
| Better seed | 61% | 0.391 | 0.351 |
| Closing line | 63% | 0.213 | 0.208 |
| Page | 62% | 0.213 | 0.209 |

In the later rounds the page is 0.001 worse than the closing line (95% range 0.018 either
way), with ratings fixed before the first round and a line set days before each game. 133
games can't show a small difference.

The chance given to the favorite of a game, and how often the favorite won:

| Page said (mean) | Won | Games |
|---|---|---|
| 50 to 60% (55%) | 45% | 62 |
| 60 to 70% (65%) | 73% | 44 |
| 70 to 80% (75%) | 83% | 24 |
| over 80% (83%) | 100% | 3 |

The closing line shows the same shape on the same games (57% won 39%, 65% won 71%, 74% won
86%), and each row is within what so few games can do by luck.

The players' points are not tested: they are an average times the expected games.
