# Survivor pool chances

`lineups/win_chances.py` gives each club's chance to win each week. A game with a point
spread takes its chance from the spread; a later game with none takes it from each club's
strength, worked out from the season's spreads so far (`lineups/nfl_bracket.ratings`,
shared with the playoff pool).

## How it did, 2015 to 2025

Regular season, nflverse `games.csv`. "1 week ahead" uses the game's own spread; 4 and 8
use only the spreads known up to the week of the pick. Ties are left as games not won.
Said is the average chance given to the favoured club; won is how often it won.

| Chance said | 1 week: said / won (games) | 4 weeks | 8 weeks |
|---|---|---|---|
| 50 to 60% | 57 / 56 (1,082) | 55 / 55 (1,153) | 55 / 54 (825) |
| 60 to 70% | 65 / 68 (1,147) | 64 / 67 (798) | 64 / 69 (601) |
| 70 to 80% | 74 / 77 (460) | 74 / 75 (332) | 74 / 68 (247) |
| 80 to 90% | 84 / 90 (185) | 83 / 87 (77) | 83 / 85 (46) |
| over 90% | 92 / 82 (11) | 94 / 67 (3) | 96 / 0 (1) |

Brier score (lower is better), against knowing only who is at home:

| Weeks ahead | Ours | Home field only |
|---|---|---|
| 1 | 0.213 | 0.248 |
| 4 | 0.226 | 0.248 |
| 8 | 0.229 | 0.247 |

Far weeks are clearly better than home field alone, so the page shows them with numbers.
A prior from the season before was tried and gained about 0.001, so it was left out.
