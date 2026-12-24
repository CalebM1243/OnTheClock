# Draft advice sanity check

`ontheclock sanity run` drafts whole simulated drafts with the live pick advice and
flags rosters a person would call silly: three kickers, four quarterbacks in a one-QB
league, an empty starting slot. It runs in CI on every backend change, so a change to
the value calculation that makes silly rosters fails there instead of in a live draft.

It is a **test, not a rule**. The advice has no position rules or count caps; its
rosters come from one value calculation (see ARCHITECTURE.md, "Pick advice"). Nothing
here feeds back into the advice.

## What it drafts

For every league in a grid, a few seeded drafts. In each, one seat (a different board
column each draft) follows the advice's first option exactly as the server gives it:
`advise_draft` on the projections, with availability odds from a `LivePredictor`
(this reuses the backtest's `AdviceDrafter`). The other seats draft the way the pick
model expects people to: every pick is one draw from the same simulation the odds come
from (`--opponents model`), or the backtest's best-by-ADP auto-drafter
(`--opponents adp`). `--seats all` has every seat follow the advice.

**Auctions** (`sanity/auction.py`, leagues with `auction=True`, $200 a team) are held
instead of drafted. The advice seat bids as a person following the panel would: up to
the advice's most to bid on the player up, if he is among the 30 options the panel is
sent, and nothing on anyone else; it puts up the advice's first player to nominate,
else the one worth most to it. The other seats value each player at the room's price
(the price model the advice uses) times a log-normal factor of their own (sd 0.25),
bid only on players their roster has a use for (the auto-drafter's guard rails:
kickers and defenses only for the last spots, two quarterbacks in a one-QB league),
and put up the best player by ADP that fits them. A sale goes to the highest bid at
$1 over the second; the one who puts a player up opens at $1, ties go to him, then in
seat order. No odds: auctions have none.

- **Projections:** a Sleeper season projections payload (`--projections`, never
  committed), or a made-up board (`--synthetic`, what CI uses). The made-up board's
  point curves are Sleeper's 2025 season projections at fixed position ranks, and its
  four ADP lists (PPR, half, standard, 2QB) follow Sleeper's 2025 lists position by
  position: the n-th tight end goes about where the real n-th tight end goes. (An
  earlier hand-made market drafted backup tight ends 50-80 picks too early and made
  the advice look like it hoarded them; on the real board it does not.)
- **Pick model:** with `--models`, the trained model and its ADP tables (the server's
  own); outside the boards it was trained on, the advice gets no odds, as live.
  Without `--models`, the untrained _autopick_ style (the room's ranking with roster
  sense, kickers and defenses late) on the payload's own ADP list.
- **Grids:** `quick` (12 leagues that between them vary every setting: 10/12/14 teams,
  1-QB/superflex/2-QB, PPR/half/standard, TE premium, keepers, no kicker, two flexes,
  one Sleeper mock read through the Sleeper adapter from the settings a real mock
  carries (starting slots, no bench count, no league: a live mock read that way once
  looked like a team of ten starters with no bench and ended with six quarterbacks),
  one ESPN league read through the ESPN adapter (ESPN's default 16-round lineup and its
  standard scoring as a real ESPN room listed it, `sanity/espn_scoring.py`: the whole
  table in Sleeper's stat keys, D/ST points from their own column), bench 5 to 10)
  and `full` (every mix of size, lineup, scoring and bench 5/7/9, plus the odd
  settings for each size, and for each size two ESPN leagues: the default one and an
  OP (superflex) half-PPR league with a TE premium and a keeper per team, and two
  auctions: one-QB PPR and superflex half-PPR: 114 leagues). The quick grid has a
  12-team one-QB PPR auction too.

## What fails

Per advised team (`sanity/checks.py`):

| Finding                                                                                                                                                                                                                            | Kind           |
| ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------- |
| a kicker or defense two over its starting slots (3 K with 1 K slot)                                                                                                                                                                | absurd         |
| a kicker in a league that starts none                                                                                                                                                                                              | absurd         |
| quarterbacks three over the starters in 1-QB (4 QB); four over in superflex or 2-QB (6 QB)                                                                                                                                         | absurd         |
| tight ends three over the starters                                                                                                                                                                                                 | absurd         |
| a starting slot left empty                                                                                                                                                                                                         | absurd         |
| a kicker or defense in the first third of the draft, more than a round before his ADP, who would probably have lasted to the team's next turn or was taken more than two rounds before his ADP                                     | absurd         |
| the advice raised an error or gave no option                                                                                                                                                                                       | absurd         |
| one kicker or defense over its slots                                                                                                                                                                                               | odd, limit 10% |
| a kicker or defense in the first half of the draft (round 8 at the latest), more than a round of picks before his own ADP, who would probably have lasted to the team's next turn or was taken more than two rounds before his ADP | odd, limit 5%  |
| quarterbacks two over the starters in 1-QB (3, unless in an auction the cheapest cost $2 or less), three over with two starting (5); tight ends two over (3, unless in an auction the cheapest cost $2 or less)                    | odd, limit 10% |
| a bench of three or more with no RB or WR                                                                                                                                                                                          | odd, limit 10% |
| auction: a kicker or defense bought for more than $10 of $200                                                                                                                                                                      | odd, limit 5%  |
| auction: more than $20 of $200 left unspent                                                                                                                                                                                        | odd, limit 10% |

In an auction the order players are bought in says little (a kicker can go for $1 at
any time), so the "first third" and "first half" checks are left out there, and what
a kicker or defense cost stands in for them.

On a real board, a fifth (2025) to a third (2026) of one-QB auction teams (12 teams,
PPR, bench of 6) end with a third quarterback, bought for $1 or $2 near the end. That
was the check being wrong, not the advice, so a one-QB auction team whose cheapest
quarterback cost $2 or less is no longer "QB +2" (`Limits.cheap_extra`; a dearer third
stays odd and a fourth stays absurd). 160 auctions per season were run twice:
once as the advice bids, and once with quarterbacks struck from the advice seat's
panel after its second. The teams that had kept a third quarterback scored less on
the real weeks when held to two:

- 2025 board, 29 teams, 17 weeks: 15 points less with waiver lineups, 33 with
  projected lineups, 29 in best ball.
- 2026 board, 54 teams, 13 weeks: 18 points less with waiver lineups and 27 with
  projected lineups; best ball came out even.

Read these as a direction two seasons agree on, not as a size. The runs are paired by
auction, but the same few players decide many pairs: in 2026 the third quarterback
was Nix in 33 of the 54, and in 2025 mostly one of four (Maye, Purdy, Prescott,
Lawrence). So one season's interval is narrower than the evidence behind it.

Late in an auction a third quarterback at $1 is cheap cover for byes and injuries, and
the $1 back or receiver bought in his place did less on the real weeks. A fourth
quarterback (absurd) came up on 3 of the 320 teams: too few to say either way.

Superflex auctions (12 teams, half PPR, bench of 7) do the same with tight ends: about
a quarter of the teams end with a third one, always bought for $1 or $2, and on the
2026 board the superflex auctions of the full grid failed on "TE +2" (33 of 144
teams). The same paired runs, with tight ends struck from the advice seat's panel
after its second, found no cost to keeping him, so in any auction a team whose
cheapest tight end cost $2 or less is no longer "TE +2" (`Limits.cheap_extra`; a
dearer third stays odd and a fourth stays absurd). With it those auctions pass (1 of
144):

- 2026 board, 37 of 160 teams, 13 weeks: held to two, 2 points more with waiver
  lineups, 1 less with projected lineups, even in best ball. Level.
- 2025 board, 36 of 160 teams, 17 weeks: held to two, 16 points less with waiver
  lineups, 17 with projected lineups and 33 in best ball, mostly from Goedert (the
  third tight end in 22 of the 36).

Read this as "no cost to keeping him", not as a gain. As with the quarterbacks, the
same few players decide many pairs: the 2025 gap is mostly one player (Goedert's
season), and in 2026 the third tight end was mostly Henry, Strange or Hockenson. One
season's interval is narrower than the evidence behind it. What both seasons agree on
is that a cheap third tight end is not a sign of a broken value calculation. In
one-QB auctions (12 teams, PPR, bench of 6) a third tight end is rare: 2 of 80 teams
on the 2026 board.

**Absurd** findings fail the league on any one occurrence: Caleb's bar for three
kickers or defenses is "like 1 in a million". **Odd** findings can be right now and
then (a second defense when the value says so), so a league fails only when the share
of advised teams showing one is over its limit beyond doubt: a one-sided binomial test
at p < 0.01. With six teams that is three of them over a 10% limit, never one. From a
bench of 12 on, the absurd pile-ups count as odd ("deep-bench pile-up", limit 50%):
with twenty bench spots a third kicker can be the best use of a late pick.

Leagues are a few drafts each, so the same test also runs over **every advised team
of the run** for each odd kind: one league can't show that 30% of teams carry a second
kicker, the whole grid (96 teams in CI) can, from about 19%.

With two quarterbacks starting, a third and fourth are the usual bye and injury cover
(24 of the 32 NFL starters are on rosters), so four is not flagged (decided 12-11).
Likewise with a tight end premium and a flex, the flex usually goes to a second tight
end, so a third tight end counts like a third back behind two starters (flagged from
four).

A bench of nine or more has room for a backup at every position and a spare
quarterback or tight end besides, so one more of each is not flagged (a third QB in
1-QB with ten bench spots, taken with the last two picks, is ordinary). And a kicker
or defense counts as early up to round 8 at most, however deep the draft: the market
takes the first kicker around pick 100, so round 10 of 20 is not early (set 12-12 by
judgment, after PR 58 at f311d81 failed only the 20-round league on those two; Caleb
kept both on 12-12: fewer rules, and let the value calculation decide).

Since PR 100 an early kicker or defense is odd only when he was also taken more than a
round of picks before his own ADP in the league (`Limits.early_by_rounds`; each
advised pick's distance from the market is in `SeatResult.ahead_of_market`). The
top kicker's ADP on Sleeper's PPR list is about pick 100, so in a 12-team league the
market takes him in round 8 or 9; taking him there when the odds say he will not be
back is what the value calculation should do, and the check used to flag it. Caleb,
12-12: a round-8 kicker is fine if that is where he usually goes and he would not be
there next round; a round-6 kicker in a normal 12-team PPR league means the value
calculation is wrong. A player the market does not list counts as taken ahead of
it. If a league with unusual kicker scoring is added to the grid, the bars will need
the scoring's say; none of today's leagues has one.

Since the look-ahead fix that followed (12-12), both bars, odd and absurd, ask one
more thing: was he at least as likely as not to still be there at the team's next
turn, by the odds the advice had (`Limits.would_last`, `SeatResult.would_last`)? A
kicker is early only when nothing pressed: he was taken more than a round before his
ADP _and_ would probably have lasted. Two things showed it was needed, on the full
grid:

- The ADP is where rooms of people take a player, scaled to the league's size. The
  simulated opponents are autopicking seats, which go down one list whatever the
  league's size, so in a 14-team room the top kicker (ADP 107 in 14-team picks) is
  gone by pick 100, a round before his ADP says. The advice took him at picks 80 to
  92 with a 10 to 40% chance of his lasting to its next turn. That is the value
  calculation reading the room, not a kicker in round 6 for no reason.
- A 23-round draft's first third ends in round 8, where the market takes the top
  kicker. So the absurd bar now also lets a kicker pass who was taken at his ADP or
  whom the room was about to take. A kicker in round 4 whom nobody wanted yet is as
  absurd as before.

An advice without odds knows nothing of the room, and its pick counts as one that
would have lasted.

Those odds are the advice's own, so they only excuse a pick up to two rounds of picks
before the player's ADP (`Limits.excused_within_rounds`). A kicker or defense taken
earlier than that is early whatever the odds said. The 14-team cases above were 15 to
27 picks ahead of the ADP, inside two rounds of 14.

Exit status 0 when every league and the grid-wide tests pass, 1 otherwise.

**CI blocks on it.** The step fails the job when a league or a grid-wide test fails,
and prints its report in the job summary either way. It was report-only
(`continue-on-error: true`) until the advice passed, which it has since PR 58: one
kicker and one defense in every advised team of the quick grid, on the made-up board
and on the real 2025 one.

## Running it

```sh
# What CI runs (about a minute on four cores):
uv run ontheclock sanity run --synthetic --drafts 8 --workers 4

# On real projections and the trained model (a few minutes per 10 drafts x 114 leagues
# on 8 workers):
uv run ontheclock sanity run --projections <season-projections.json> \
    --models <models-dir> --grid full --drafts 10 --workers 8 --out sanity.json

# One league, again (every draft is seeded from --seed and the league's name):
uv run ontheclock sanity run --synthetic --league 12t-1qb-ppr-bn7 --drafts 20
```

Use a full season payload: Sleeper's 2026 payload saved in December 2026 is partial
(some players and every kicker project near 0), the 2025 one is whole.

Each league prints its mean roster (players per position), the median round of the
first kicker and defense, every odd finding with its share and p-value, and each
absurd team with its seed, seat and roster by round. `--out` writes it all as JSON.

## Guards

Every draft has a deadline (`--draft-timeout-s`, 300 s; a draft takes a few
seconds). In one process a draft past it stops and its advised team is reported as
failed; with `--workers` a stuck worker ends the pool and the run raises. The CI job
has its own timeout. `--time-budget-min` starts no new draft after that long, and the
report says it stopped early (and does not pass).
