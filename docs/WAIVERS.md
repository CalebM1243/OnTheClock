# Waiver helper

The in-season waiver helper (plan approved December 2026: the "Waiver wire helper:
architecture and plan" doc linked from the project). It ranks add/drop moves (and FAAB
bids) by how much each raises a team's rest-of-season value. It is read-only: it never
submits a claim. Advice changes ship only with a measured gain in the backtest below.

Build order: the backtest data and harness first, then the League page on the dashboard.

## Backtest data: past league seasons

A fair backtest replays real leagues week by week, lets the helper run one team's
waivers instead of its real manager, and settles every contested player the way the
league really did (a rival's real $18 bid beats any bid of $18 or less). That needs, for
many real leagues, every week's lineups and points and every add, drop, claim and bid.

The draft corpus can't supply them: it keeps league ids only as hashes. So
`ontheclock sleeper seasons` crawls them separately:

```powershell
# On the PC (the cloud can't reach Sleeper), or as a queued job (`sleeper seasons`):
backend\.venv\Scripts\ontheclock.exe -v sleeper seasons --seed CalebM1243 `
    --season 2025 --out data\sleeper-seasons --max-hours 12 --max-seasons 5000
```

It walks people the way the draft crawl does: a seed user's leagues for each season,
then the managers of every league it keeps, and so on. A league is kept when it is
finished (`status: complete`), redraft or keeper (`--include-dynasty` adds dynasty),
not best ball (`--include-best-ball`), and has 8 to 16 teams (`--min-teams`,
`--max-teams`). For each one it reads:

| Endpoint | Kept as |
| --- | --- |
| `/league/<id>` (from the user's league list, no extra call) | settings (every numeric one: waiver type, FAAB budget, waiver day, playoff weeks, trade deadline), lineup slots, scoring |
| `/league/<id>/rosters` | per team: hashed manager, final roster, wins, losses, points, FAAB used, waiver position |
| `/draft/<id>` and `/picks` | the draft: pick, round, team, player, auction price, keeper |
| `/league/<id>/matchups/<week>` | per week and team: matchup, points, starters, roster, each player's points |
| `/league/<id>/transactions/<week>` | every claim (won and lost, with its FAAB bid), free agent add, trade (with FAAB sent and the number of draft picks) and commissioner move, with the minute it was made and took effect. Pending claims are left out |

Weeks run to the league's last scored week (`last_scored_leg`, at most `--max-week`).
A full season costs about 40 calls; at the default 600 calls a minute that is about 15
seasons a minute. Every run writes a new shard (`seasons-*.jsonl.gz`); a rerun into
the same folder resumes (one rosters call per stored league, to keep walking).

**Privacy.** Stored like the draft corpus: league and manager ids are salted hashes
(the same corpus salt, so a manager can be linked across both), teams are roster
numbers, and nothing else that names a person or league is read (league and team
names, transaction notes, who proposed or accepted a trade). Players are NFL players'
public ids. Times are kept to the minute. Logs and summaries have ids redacted.
Forgotten accounts and leagues are never kept, and `sleeper forget ... --corpus
data\sleeper-seasons --out data\sleeper-seasons-v2` writes a copy without them (it
recognises season shards by name). Format: `ontheclock.inseason.seasons`.

**What it can't see.** Sleeper keeps no old injury news and rewrites old projections,
so replays of 2025 and 2026 see news only through what happened (who played, and how
much). The server's in-season captures (docs/CAPTURES.md) keep real dated projections
and injury status from December 2026 on, for later replays.
