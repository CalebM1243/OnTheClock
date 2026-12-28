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

The players' points are not tested: they are an average times the expected games.
