"""What a strategy may know when it decides a week: only games already played, the
schedule, the preseason projections, and (in one mode) who is active this week.

Fair by construction: every estimate for week ``w`` reads results from weeks before
``w`` only. Past seasons kept no injury news, so news is simulated two ways:

* ``results``: news only as games show it. A player who played his last game is very
  likely to play; one who missed it (hurt, benched, inactive) is unlikely to.
* ``inactives``: the strategy also knows this week's gameday active list (who is
  dressed, :meth:`SeasonStats.is_active`), as if every injury report were read the
  moment it came out. Not who gets snaps: an inactive player won't play, and an active
  one plays by how his team's last game went (:data:`ACTIVE_PLAYED_LAST` ...): a
  dressed backup who never sees the field stays unlikely. Real news is noisier than
  this, so the gap between the two modes is an upper bound on what reacting fast to
  news is worth.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from ontheclock.domain.enums import Position
from ontheclock.waivers.form import chance_to_play, weights
from ontheclock.waivers.stats import SeasonStats


class Outlook(Protocol):
    """What strategies read about players: the backtest's :class:`Knowledge`, or the
    live league's view (:mod:`ontheclock.waivers.live`)."""

    def per_game(self, player_id: str, week: int) -> float: ...

    def expected(self, player_id: str, week: int) -> float: ...

    def outlook(self, player_id: str, week: int, now: int) -> float: ...


class Estimate(StrEnum):
    """How points per game and the chance to play are estimated."""

    FORM = "form"
    """The fitted estimate (:mod:`ontheclock.waivers.form`): recent games and usage
    count more, and the chance to play reads the run of missed games. Lower error than
    ``simple`` on 2025 and 2026 (docs/WAIVERS.md, "In-season projections")."""
    SIMPLE = "simple"
    """The first estimate: projection worth :data:`PRIOR_GAMES` games plus real points,
    and :data:`PLAYED_LAST` / :data:`MISSED_LAST` by his last game. Kept to compare."""


class News(StrEnum):
    RESULTS = "results"
    INACTIVES = "inactives"


PLAYED_LAST = 0.92
"""Chance to play for a player who played his team's last game (``results`` mode)."""
MISSED_LAST = 0.25
"""... and for one who missed it."""
NO_GAME_YET = 0.9
"""Week 1, or no game of his team seen yet: the preseason view."""
ACTIVE_PLAYED_LAST = 0.956
"""``inactives`` mode: chance to play for a player on this week's active list who
played his team's last game. Fitted on 2024 Sleeper weekly stats with these very
definitions (QB/RB/WR/TE whose team plays; his team's last game before the week):
0.956, n 4,290; 2025: 0.957, n 4,944."""
ACTIVE_DRESSED_LAST = 0.114
"""... who was active for his team's last game but never got on the field (a dressed
backup: n 1,709; 2025: 0.095, n 2,439)."""
ACTIVE_BACK = 0.729
"""... who was not active for his team's last game (back from injury: n 665; 2025:
0.692, n 897)."""
RECOVERY_PER_WEEK = 0.15
"""How much a missing player's chance to play grows per week ahead, up to
:data:`PLAYED_LAST`."""
PRIOR_GAMES = 4.0
"""How many games the preseason projection weighs against games played."""
RB_SNAP_GAIN_STANDARD = 6.09
"""Points per game per unit of change in a running back's snap share (his share in his
last game minus his average share before it), for his next game, in standard scoring.
Fitted on 2021-2024 Sleeper weekly stats (next-game points less a games-so-far
estimate, RBs who played the game before). The same fit gives 6.83 in half-PPR and 7.57
in full PPR, so the gain grows by :data:`RB_SNAP_GAIN_PER_RECEPTION` per reception
point. In PPR it held on 2025 and 2026: RBs whose share rose 20 points or more were
under-estimated by 2.7 and 1.7 points a game, by 0.4 and -0.8 with it. A backup whose
role grows after an injury shows it in his snaps a week before his points settle in."""
RB_SNAP_GAIN_PER_RECEPTION = 1.48
"""How much :data:`RB_SNAP_GAIN_STANDARD` grows per point a reception scores; leagues
are read between 0 and 1 point a reception (the range fitted)."""
RB_SNAP_LATER = 0.5
"""Share of the next-game gain kept for games after the next one: the fitted slope for
games 2-5 ahead was about half of the next game's (7.05 next, then 4.05, 4.35, 3.63,
2.74 on 2021-2024; 5.39, then 3.87, 2.27, 4.29, 0.03 on 2025-2026)."""


HANDCUFF_SHARE = 0.27
"""Share of his team's lead running back's points per game that the next back adds
in a game the lead misses. Fitted on 2021-2024 Sleeper weekly stats (each team's top
two running backs by points so far, both with two games or more; the second back's
points less his own average, in games the lead missed against games he played): 0.26
in PPR, 0.27 half-PPR, 0.28 standard, so one share fits every scoring. It held on 2025
and 2026: backups whose lead was out were under-estimated by 6.3 and 3.0 PPR points a
game, by 2.7 and -0.1 with it. Used when the lead's absence is known (same-day news)."""
HANDCUFF_PREDICTED_SHARE = 0.09
"""The same when the lead's absence is only predicted: per point of the lead's chance
to miss, scaled so a lead who missed his team's last game (chance to miss
``1 - MISSED_LAST``) gives this share. Fitted the same way on games after a lead missed
his team's last game (0.084 PPR, 0.088 half, 0.101 standard): many leads come back."""


def rb_snap_gain(points_per_reception: float) -> float:
    """The next-game snap-share gain in a league scoring ``points_per_reception``."""
    ppr = min(1.0, max(0.0, points_per_reception))
    return RB_SNAP_GAIN_STANDARD + RB_SNAP_GAIN_PER_RECEPTION * ppr


@dataclass(frozen=True)
class Knowledge:
    stats: SeasonStats
    news: News = News.RESULTS
    prior_games: float = PRIOR_GAMES
    """The projection's weight in games (``simple`` estimate only)."""
    estimate: Estimate = Estimate.FORM
    usage: float = 0.0
    """Weight on the running-back snap-share signal: 1 for the fitted gain
    (:func:`rb_snap_gain` in the league's scoring), 0 for none. An experiment, off until
    the backtest shows a gain."""
    handcuff: float = 0.0
    """Weight on the lead-back-out signal: 1 for :data:`HANDCUFF_SHARE`, 0 for none. An
    experiment, off until the backtest shows a gain."""
    _cache: dict[tuple[str, int], float] = field(default_factory=dict, repr=False, compare=False)
    _depth: dict[int, dict[str, tuple[str, ...]]] = field(
        default_factory=dict, repr=False, compare=False
    )
    _trends: dict[tuple[str, int], float] = field(default_factory=dict, repr=False, compare=False)
    _history: dict[tuple[str, int], tuple[int | None, float]] = field(
        default_factory=dict, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if self.news is News.INACTIVES and not self.stats.has_active_lists:
            raise ValueError(
                "inactives news needs the gameday active list (gms_active) for every week"
            )

    def per_game(self, player_id: str, week: int, *, later: bool = False) -> float:
        """Expected points in a game he plays, from the preseason projection and his
        real games before ``week``, each game counting as much as the projection's
        ``prior_games`` share. ``later``: for a game after week ``week``'s, where the
        snap-share signal counts :data:`RB_SNAP_LATER` as much."""
        key = (player_id, week)
        if (known := self._cache.get(key)) is None:
            known = self._cache[key] = self._base(player_id, week)
        if self.usage == 0.0:
            return known
        if (trend := self._trends.get(key)) is None:
            trend = self._trends[key] = self.usage * self._gain * self._snap_trend(player_id, week)
        return known + (RB_SNAP_LATER * trend if later else trend)

    @property
    def _gain(self) -> float:
        return rb_snap_gain(self.stats.points_per_reception)

    def _base(self, player_id: str, week: int) -> float:
        if self.estimate is Estimate.FORM:
            return self._form(player_id, week)
        prior = self.stats.preseason.get(player_id)
        played = [
            pts
            for w in range(1, min(week, self.stats.weeks + 1))
            if (pts := self.stats.week_points(w).get(player_id)) is not None
        ]
        if prior is None:
            return sum(played) / len(played) if played else 0.0
        return (self.prior_games * prior + sum(played)) / (self.prior_games + len(played))

    def _form(self, player_id: str, week: int) -> float:
        """The :data:`Estimate.FORM` points per game: each game before ``week`` worth a
        mix of his points and his opportunity points, weighted down by age, against the
        (scaled) projection worth a position's ``prior_games``."""
        w = weights(self.stats.positions.get(player_id))
        num = den = 0.0
        for played in range(1, min(week, self.stats.weeks + 1)):
            if (pts := self.stats.week_points(played).get(player_id)) is None:
                continue
            opportunity = self.stats.opportunity_points(player_id, played)
            value = (
                pts
                if opportunity is None
                else (w.result_share * pts + (1.0 - w.result_share) * opportunity)
            )
            weight = w.recency ** (week - 1 - played)
            num += weight * value
            den += weight
        prior = self.stats.preseason.get(player_id)
        if prior is None:
            return num / den if den else 0.0
        return (w.prior_games * w.prior_scale * prior + num) / (w.prior_games + den)

    def _form_chance(self, player_id: str, week: int, now: int) -> float:
        """The :data:`Estimate.FORM` chance he plays ``week`` (his team plays it), from
        his team's games before ``now``."""
        key = (player_id, now)
        if (history := self._history.get(key)) is None:
            team_games = [w for w in range(1, now) if self.stats.has_game(player_id, w)]
            played = [w for w in team_games if player_id in self.stats.week_points(w)]
            if not team_games:
                history = (None, 0.0)
            else:
                streak = 0
                for w in reversed(team_games):
                    if player_id in self.stats.week_points(w):
                        break
                    streak += 1
                history = (streak, len(played) / len(team_games))
            self._history[key] = history
        return chance_to_play(history[0], history[1], week - now)

    def _snap_trend(self, player_id: str, week: int) -> float:
        """A running back's snap share in his last game before ``week`` less his
        average before it; 0 for other positions, before two games, or when his last
        game wasn't his team's last one (a missed game says more than his snaps)."""
        if self.stats.positions.get(player_id) is not Position.RB:
            return 0.0
        last = next((w for w in range(week - 1, 0, -1) if self.stats.has_game(player_id, w)), None)
        if last is None or (latest := self.stats.snap_share(player_id, last)) is None:
            return 0.0
        earlier = [
            share
            for w in range(1, last)
            if (share := self.stats.snap_share(player_id, w)) is not None
        ]
        return latest - sum(earlier) / len(earlier) if earlier else 0.0

    def plays(self, player_id: str, week: int) -> float:
        """Chance he plays in ``week``: 0 on a bye; otherwise by the news mode."""
        if not self.stats.has_game(player_id, week):
            return 0.0
        inactives = self.news is News.INACTIVES
        if inactives and not self.stats.is_active(player_id, week):
            return 0.0
        if not inactives and self.estimate is Estimate.FORM:
            return self._form_chance(player_id, week, week)
        for w in range(week - 1, 0, -1):
            if self.stats.has_game(player_id, w):
                played = player_id in self.stats.week_points(w)
                if not inactives:
                    return PLAYED_LAST if played else MISSED_LAST
                if played:
                    return ACTIVE_PLAYED_LAST
                return ACTIVE_DRESSED_LAST if self.stats.is_active(player_id, w) else ACTIVE_BACK
        return NO_GAME_YET

    def outlook(self, player_id: str, week: int, now: int) -> float:
        """Expected points in a later ``week``, as known when deciding week ``now``:
        nothing from week ``now`` on is read (his team as last seen before ``now``,
        his games before ``now``). A player who missed his last game is taken to come
        back step by step (:data:`RECOVERY_PER_WEEK`)."""
        if week <= now:
            return self.expected(player_id, now)
        chance = self._chance_later(player_id, week, now)
        if chance == 0.0:
            return 0.0
        return chance * (
            self.per_game(player_id, now, later=True) + self._handcuff(player_id, week, now)
        )

    def expected(self, player_id: str, week: int) -> float:
        """Expected points in ``week``."""
        chance = self.plays(player_id, week)
        if chance == 0.0:
            return 0.0
        return chance * (self.per_game(player_id, week) + self._handcuff(player_id, week, week))

    def _chance_later(self, player_id: str, week: int, now: int) -> float:
        """Chance he plays in a ``week`` after ``now``, as known at ``now``."""
        team = self.stats.team_before(player_id, now)
        if team is None or not 1 <= week <= self.stats.weeks:
            return 0.0
        if team not in self.stats.teams_playing[week - 1]:
            return 0.0
        if self.estimate is Estimate.FORM and self.news is News.RESULTS:
            return self._form_chance(player_id, week, now)
        if self.stats.has_game(player_id, now):
            known = self.plays(player_id, now)
        else:  # a bye now: what his last game said
            known = Knowledge(
                self.stats, News.RESULTS, self.prior_games, estimate=Estimate.SIMPLE
            ).plays(player_id, now + 1)
        return min(PLAYED_LAST, known + RECOVERY_PER_WEEK * (week - now))

    def _handcuff(self, player_id: str, week: int, now: int) -> float:
        """For his team's second running back: a share of the lead back's points per
        game, by the chance the lead misses ``week`` as known at ``now``
        (:data:`HANDCUFF_SHARE` when known, :data:`HANDCUFF_PREDICTED_SHARE` when
        predicted). Lead and second by points in games before ``now``."""
        if self.handcuff == 0.0 or self.stats.positions.get(player_id) is not Position.RB:
            return 0.0
        team = self.stats.team_before(player_id, now)
        backs = self._backs(now).get(team or "", ())
        if len(backs) < 2 or backs[1] != player_id:
            return 0.0
        lead = backs[0]
        if week <= now and self.news is News.INACTIVES:  # known: he plays or he doesn't
            out = 0.0 if self.stats.is_active(lead, week) else HANDCUFF_SHARE
        else:
            plays = self.plays(lead, week) if week <= now else self._chance_later(lead, week, now)
            out = HANDCUFF_PREDICTED_SHARE * (1.0 - plays) / (1.0 - MISSED_LAST)
        return self.handcuff * out * self._base(lead, now)

    def _backs(self, now: int) -> dict[str, tuple[str, ...]]:
        """Each team's running backs with two games or more before ``now``, by their
        points in those games, most first."""
        if (known := self._depth.get(now)) is not None:
            return known
        totals: dict[str, list[tuple[float, str]]] = {}
        for player, position in self.stats.positions.items():
            if position is not Position.RB:
                continue
            games = [
                pts
                for w in range(1, min(now, self.stats.weeks + 1))
                if (pts := self.stats.week_points(w).get(player)) is not None
            ]
            team = self.stats.team_before(player, now)
            if len(games) >= 2 and team is not None:
                totals.setdefault(team, []).append((sum(games), player))
        depth = {
            team: tuple(p for _, p in sorted(entries, key=lambda e: (-e[0], e[1])))
            for team, entries in totals.items()
        }
        self._depth[now] = depth
        return depth
