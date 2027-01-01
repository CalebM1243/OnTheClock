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

3. **Players the list no longer places move to the back, with a stand-in table only**
   (issue 483). A player in last season's table who is not in the top 240 of the room's
   list goes behind the deepest player the list places; these players keep their order.
   Before this they kept last season's draft position, and the model went on expecting
   them in the middle rounds. It needs a list of at least 150 players
   (`FILL_MIN_COVERED`), and kickers or defenses stay where they are if the list places
   fewer than 10 of that position.

ESPN drafts use ESPN's ranking, sent by the extension, as the room list
(`adapters/espn/rankings.py`). A draft with no readable list is predicted from the table
alone. The report's `playersFromList` counts the players added from the list.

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

## Players the list no longer places (issue 483, 12-22)

240 real drafts a season (weeks 34 to 36), the pick model trained on 2024 only, both
columns with the refresh above. Log-loss and Brier changes are with minus without the
rule, on picks and players both have; 95% bootstrap over drafts. Script
`measure483.py` in the project files.

| Drafts, table | Top-5 without | Top-5 with | Log-loss change | Availability Brier change |
| --- | --- | --- | --- | --- |
| **2025, 2024 table (stand-in, shipped)** | 37.6% | **50.3%** | **-0.603 [-0.630, -0.575]** | -0.0003 [-0.0004, -0.0001] |
| **2026, 2025 table (stand-in, shipped)** | 39.1% | **50.5%** | **-0.565 [-0.600, -0.531]** | -0.0004 [-0.0007, -0.0001] |
| 2025, own season's table (not shipped) | 53.2% | 53.5% | -0.010 [-0.015, -0.006] | 0.0000 |
| 2026, own season's table (not shipped) | 53.0% | 53.4% | -0.020 [-0.025, -0.015] | 0.0000 |

- **The three December 2027 mocks** (models-train2025, 2026 table as stand-in): top-5
  76.9% to 78.5%, log-loss 2.355 to 2.338, availability Brier unchanged (0.0350).
- **The owner's real ESPN league draft** (182 picks, one draft, `espn483.py`): with a
  stand-in 2025 table, top-5 36.3% to 46.2% and log-loss 3.96 to 3.47 (Brier 0.107 to
  0.109). With its own season's table the rule was slightly worse (top-5 50.0% to
  48.4%, log-loss change +0.049 [-0.046, +0.162]), so the season's own table is left
  alone although it gains on Sleeper drafts. That test is weak either way: the ranking
  was read in December for an August draft, so players who had since dropped out of it
  counted as unlisted.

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

## Names (issue 2464)

A player the table and the list both know takes the list's spelling ("James Cook III"): the
table comes from past drafts, whose names lack it. Matched by id, and no number changes.
ESPN and Yahoo lists are spelled with Sleeper's name, which is the advice's. Practice
drafts take the advice's name for every player the projections know, with or without a list.

## A few late drafts must not replace the season

The weekly decay (`adp_week_decay`, 0.2 on the server's model since 24 Dec) weighed the
older weeks down however few drafts the new week had, so one or two drafts in December
counted for nearly everything. In the 2026 half PPR table one draft held 99.8% of the
weight of 1,151, and a kicker taken once at pick 81 had an average pick of 81. The held-out
scores missed it: they use the table of the week before each draft, and nearly all of
those drafts are in August.

It showed as a kicker put first in round 6 (pick 78) of a 14-team superflex draft with no
list. That table held 198 players for a board of 238 picks. The simulated room never takes
a player it doesn't know, so it ran out of players before the end, anyone could be had
later for nothing, and even a kicker cost nothing early. The kickers' own odds were not
the reason: with the other missing players added and the kickers still unknown, the
kicker falls 16 points behind. Rooms with a list were hurt too, since half of a player's
place is the table's.

`DatasetConfig.adp_kept_drafts` (100) is the floor: the older weeks together never count
for less than 100 drafts, or than they were. In August, with hundreds of drafts a week,
it changes next to nothing. It takes effect when the tables are built, so a models folder
keeps its old ones until then. The same superflex table built again holds 280 players, and
at three such round 6 picks the best kicker or defense goes from 0 to 0.7 points behind
the first option to 26 to 32.

Brier score of "lasts to the next pick" on real Sleeper drafts, 300 simulated runs, the
change against no floor:

| Drafts and tables | No floor | Floor 100 |
| --- | --- | --- |
| 2025, weeks 41 to 52 (160 drafts), the table of the week before | 0.0330 | 0.0000 [-0.0005, +0.0004] |
| 2026, weeks 45 to 52 (51 drafts), the table of the week before | 0.0329 | 0.0000 [-0.0012, +0.0011] |
| 2026, weeks 33 to 36 (36 drafts), the whole 2025 table: what a 2027 draft gets | 0.0342 | **-0.0033 [-0.0041, -0.0026]** |
| The same drafts and table, with the room's list | 0.0186 | **-0.0011 [-0.0015, -0.0007]** |

Floors of 30 and 300 score about the same (-0.0030 and -0.0023 on the third row), so the
exact number matters little.

Whole made-up drafts, the same drafts on the live tables and on the same tables built
again with the floor. We follow the advice, the other teams follow Sleeper's August draft
order with noise, and our finished team is scored in season points on this app's own
projections, about 2,000 a team. Six shapes: 10 to 16 teams, PPR, half PPR and standard,
one quarterback and superflex.

| Room's list | Drafts | Change in our team |
| --- | --- | --- |
| Not read | 38 | **+37 [+27, +49]** |
| Read | 38 | **+17 [+10, +24]** |

In no shape did the average fall. A kicker or defense was taken in the first 10 rounds in
13 drafts of 78 before and 2 after.

Tried and left out: adding the players a scoring format's table lacks from the season's
table over every format. With the new tables it adds nothing (-5 points a draft, -11 to +1, 22 drafts), and on the old ones it made 10-team
superflex drafts worse.
