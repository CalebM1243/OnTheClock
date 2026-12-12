# The room's list brings the ADP table up to date

The pick models place every player by the ADP table of the drafts they were fitted on
(`adp.json`). A draft for a season the table doesn't cover, such as a mock held in
December for next season or an early-summer draft on models fitted before that
season's drafts were crawled, stands in last season's table (`adp_for`). That table is
a year old. It has none of the new rookies, and every player whose value moved since
is in the wrong place.

The Sleeper draft room's own list (the `adp_*` field of the projections payload the
server already reads, `sessions/room_list.py`) is the platform's current draft order.
Since this change it is used for more than the autopick style:

1. **Players the table lacks are added** (`prediction.adp.fill_from_list`). Their ADP is
   read off a quantile map between list places and table ADPs, fitted on the players
   both have. Their spread and drafted share come from the table's players nearest in
   ADP. Only list places up to 240 are read (past that, Sleeper's list is filler at
   600 to 700), and only QB, RB, WR, TE, K and DEF players are added.
2. **Players the table has move toward the list's order** (`refresh`): all the way for
   a stand-in table from an earlier season (`REFRESH_STAND_IN = 1.0`), half way for the
   draft's own season's table (`REFRESH_SAME_SEASON = 0.5`). Spreads stay.

ESPN drafts have no room list yet and are predicted exactly as before. A Sleeper draft
whose list can't be read is too. The report's `playersFromList` counts the players
added from the list.

## Measurement (12-12, scratch scripts in project files `rookies/`)

Real 2025 Sleeper drafts from the corpus (weeks 34 to 36, usable for training, first
240 by hash), the pick model trained on 2024 drafts only (`models-train2024`), and the
2025 preseason payload's list. One seat per draft gets up to four availability windows
of 300 simulated runs. The room's list is applied to the autopick style in every
variant, as the server already does. "Shared players" are the ones both variants have,
so the availability Brier change compares the same players on the same picks.

**Stand-in table (2025 drafts with the 2024 table, what a 2027 draft gets today):**
19% of real picks were players the table did not have.

| Variant | Unknown picks | Top-1 | Top-5 | Log-loss change, shared picks | Availability Brier change, shared players |
| --- | --- | --- | --- | --- | --- |
| Table as is | 19.3% | 7.6% | 25.9% | | (level 0.142) |
| Add missing only | 4.3% | 7.8% | 27.6% | +0.082 [+0.073, +0.092] | -0.0017 [-0.0020, -0.0015] |
| Add + refresh 0.5 | 2.6% | 9.8% | 31.0% | -0.200 [-0.225, -0.174] | -0.028 [-0.030, -0.027] |
| **Add + refresh 1.0 (shipped)** | 2.6% | **12.5%** | **37.6%** | **-0.736 [-0.775, -0.696]** | **-0.071 [-0.074, -0.068]** |

Top-1 and top-5 count every pick (an unknown player is a miss). The added players'
availability is about right with refresh 1.0: 86% said, 83% real, Brier 0.064.

**The season's own table (2025 drafts with the 2025 table as it stood the week
before each draft, the fair setup the training uses):**

| Variant | Top-1 | Top-5 | Log-loss change, shared picks | Availability Brier change, shared players |
| --- | --- | --- | --- | --- |
| Table as is | 17.6% | 52.0% | | (level 0.067) |
| Add missing only | 17.1% | 51.3% | +0.058 [+0.049, +0.068] | 0.0000 [-0.0001, +0.0001] |
| **Add + refresh 0.5 (shipped)** | **18.5%** | **53.2%** | **-0.025 [-0.039, -0.011]** | **-0.0026 [-0.0031, -0.0020]** |
| Add + refresh 1.0 | 17.9% | 51.2% | +0.055 [+0.030, +0.080] | -0.0018 [-0.0028, -0.0008] |

**Confirmation of the same-season share on drafts not used to choose it** (review of
PR 132): 240 real 2026 drafts (weeks 34 to 36), the pick model fitted on 2024 and 2025
drafts (`models-train2025`), the 2026 table as it stood the week before each draft, and
the 2026 preseason list (`measure2.py`, `SEASON=2026`):

| Variant | Top-1 | Top-5 | Log-loss change, shared picks | Availability Brier change, shared players |
| --- | --- | --- | --- | --- |
| Table as is | 16.5% | 50.6% | | (level 0.070) |
| Add missing only | 16.2% | 50.2% | +0.045 [+0.039, +0.051] | 0.0000 [-0.0001, +0.0001] |
| **Add + refresh 0.5 (shipped)** | **18.6%** | **53.3%** | **-0.067 [-0.081, -0.053]** | **-0.0041 [-0.0047, -0.0035]** |
| Add + refresh 1.0 | 17.5% | 50.7% | +0.027 [+0.003, +0.049] | -0.0035 [-0.0045, -0.0025] |

The same ranking as in 2025, with a larger gain. The 2026 list is also Sleeper's
end-of-preseason list, so the caveat below applies to it too.

**The three saved December 2027 mocks** (models-train2025 with the 2026 table as
stand-in, 2027 payload list, 480 picks, mostly computer autopicks): top-5 69.2% to
76.9%, top-1 28.5% to 30.4%, availability Brier on shared players -0.028. Three drafts
are too few for an interval; the direction agrees with the 2025 test.

Intervals are 95% bootstrap over drafts. Adding players alone makes the log-loss of
the other picks worse because it moves probability to the new players; it is the
refresh that turns the whole result around, and adding alone is not shipped on its own.

Caveats:

- The 2025 payload's list is Sleeper's end-of-preseason list. Drafts in weeks 34 to 36
  are close to it but a little earlier, so the list knows slightly more than the room
  did. Live, the server reads the list as it stands at the draft, so that is the
  setup it reproduces.
- The models were fitted with ADP from the corpus, not Sleeper's list. The refreshed
  ADP is put on the table's scale by the quantile map, so its spread of values is the
  table's.
- The same-season gain is small. A later retrain that sees more of the season's drafts
  could change the best share; the constant is in one place.
