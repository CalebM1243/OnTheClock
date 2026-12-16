# Sleeper fixtures

Raw Sleeper API responses, one folder per scenario. Tests serve these through a mocked
HTTP layer, so the whole adapter (HTTP client, parsing, mapping, polling) runs for real.

| Scenario                | What it covers                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `league_snake_3rr`      | 12-team PPR superflex **keeper** league, snake with **third-round reversal**, 30 picks in. Traded picks (incl. one from a future season and one traded back), a keeper pick, an orphan team with no owner, picks with an empty `picked_by`.                                                                                                                                                                                                                                                                                   |
| `mock_linear`           | 8-team **linear mock draft** with no league (no users/rosters, `slot_to_roster_id: null`, `roster_id: null` on picks), complete. A DEF pick and a free agent.                                                                                                                                                                                                                                                                                                                                                                 |
| `league_auction`        | 10-team **auction** league, 12 players won, `metadata.amount` as strings.                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `mock_real_10x15`       | A **real** Sleeper mock draft (Dec 2026, season 2027): 10 teams, 15 rounds, standard scoring, starting slots and **no bench** listed, CPU picks with an empty `picked_by`. Account and draft ids replaced with made-up ones; player metadata cut to name, position and team. `projections_2026.json` is a slice of Sleeper's real 2026 season projections (the drafted players and anyone likely to be), each row cut to `pts_std` and `adp_std`. Replayed through the whole server by `tests/unit/test_replay_real_mock.py`. |
| `mock_real_10x15_slot9` | A second real Sleeper mock of the same shape (Dec 2026), drafted from slot 9 (two picks close together at the turn), cut the same way. Replayed by the same test.                                                                                                                                                                                                                                                                                                                                                             |

## The others are synthetic

This project's cloud build environment cannot reach `api.sleeper.app`, so these files
were written by hand from Sleeper's public docs and well-known response shapes. Player
ids are made up; names and teams are only for readability. Fields the docs don't cover
(auction `budget` and `amount`, exact `reversal_round` semantics) are our best guess.

To replace them with real recordings, run a Sleeper mock draft (or use a real league
draft) and record it from a machine that can reach Sleeper:

```bash
cd backend
uv run ontheclock sleeper record <draft_id> tests/fixtures/sleeper/<scenario_name>
```

Then point a test at the new folder. Recorded data contains Sleeper usernames; only
commit drafts you are comfortable publishing.
