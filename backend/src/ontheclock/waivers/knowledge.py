"""What a strategy may know when it decides a week: only games already played, the
schedule, the preseason projections, and (in one mode) who is active this week.

Fair by construction: every estimate for week ``w`` reads results from weeks before
``w`` only. News is read three ways:

* ``results``: news only as games show it. A player who played his last game is very
  likely to play; one who missed it (hurt, benched, inactive) is unlikely to.
* ``inactives``: the strategy also knows this week's gameday active list (who is
  dressed, :meth:`SeasonStats.is_active`), as if every injury report were read the
  moment it came out. Not who gets snaps: an inactive player won't play, and an active
  one plays by how his team's last game went (:data:`ACTIVE_PLAYED_LAST` ...): a
  dressed backup who never sees the field stays unlikely. Real news is noisier than
  this, so the gap between the two modes is an upper bound on what reacting fast to
  news is worth.
* ``reports``: the official injury reports and weekly roster status
  (:mod:`ontheclock.waivers.reports`). Wednesday claims read them through last week;
  :meth:`Knowledge.before_sunday` (the second look and the lineup) reads this week's too,
  never the game-day inactive list.

With Sleeper's weekly projections (:attr:`Knowledge.this_week`), the week being played
reads them instead (:mod:`ontheclock.waivers.week_projections`); later weeks don't change.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Protocol

from ontheclock.domain.enums import Position
from ontheclock.waivers import reports as rp
from ontheclock.waivers.form import (
    GAP_KEPT,
    NO_PROJECTION_SHARE,
    FormWeights,
    chance_to_play,
    pull_to_level,
    weights,
)
from ontheclock.waivers.stats import LEVEL_PLAYERS, SeasonStats
from ontheclock.waivers.week_projections import ThisWeek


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
    REPORTS = "reports"


PLAYED_LAST = 0.92
"""Chance to play for a player who played his team's last game (``results`` mode)."""
MISSED_LAST = 0.25
"""... and for one who missed it."""
NO_GAME_YET = 0.9
"""Week 1, or no game of his team seen yet: the preseason view."""
ACTIVE_PLAYED_LAST = 0.951
"""``inactives`` mode: chance to play for a player on this week's active list who
played his team's last game. Fitted on 2024 Sleeper weekly stats with these very
definitions (QB/RB/WR/TE whose team plays; his team's last game before the week):
0.951, n 5,765; 2025: 0.953, n 5,749."""
ACTIVE_DRESSED_LAST = 0.080
"""... who was active for his team's last game but never got on the field (a dressed
backup: n 4,077; 2025: 0.073, n 4,154)."""
ACTIVE_BACK = 0.577
"""... who was not active for his team's last game (back from injury: n 477; 2025:
0.590, n 547)."""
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
    reports: rp.SeasonReports | None = field(default=None, repr=False, compare=False)
    """The season's injury reports and rosters (``reports`` news only)."""
    this_week: ThisWeek | None = field(default=None, repr=False, compare=False)
    """Sleeper's projection for the week being played; ``None``: our own estimate."""
    kickoff: bool = False
    """This week's news is out (see :meth:`before_sunday`)."""
    form_weights: Mapping[Position, FormWeights] | None = None
    """``None``: the ``form`` estimate's own :data:`~ontheclock.waivers.form.FORM_WEIGHTS`."""
    correct_kickers: bool = True
    """``False``: no pull of kickers and defenses to their position's level (issue #605),
    to measure the correction."""
    _cache: dict[tuple[str, int], float] = field(default_factory=dict, repr=False, compare=False)
    _trends: dict[tuple[str, int], float] = field(default_factory=dict, repr=False, compare=False)
    _history: dict[tuple[str, int], tuple[int | None, float]] = field(
        default_factory=dict, repr=False, compare=False
    )
    _levels: dict[tuple[Position, int], float] = field(
        default_factory=dict, repr=False, compare=False
    )
    _chances: dict[tuple[bool, str, int, int], float] = field(
        default_factory=dict, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if self.news is News.INACTIVES and not self.stats.has_active_lists:
            raise ValueError(
                "inactives news needs the gameday active list (gms_active) for every week"
            )
        if self.news is News.REPORTS and self.reports is None:
            raise ValueError("reports news needs the season's injury reports and rosters")

    @property
    def _reports(self) -> rp.SeasonReports:
        if self.reports is None:  # __post_init__ refuses this in reports news
            raise ValueError("no injury reports")
        return self.reports

    def for_claims(self) -> Knowledge:
        """What a claim may read: without Sleeper's kickoff number, unless the run lets
        claims read it."""
        if self.this_week is None or self.this_week.claims_read:
            return self
        return replace(self, this_week=None)

    def before_sunday(self) -> Knowledge:
        """What is known after this week's injury report, before most games: the same
        knowledge except in ``reports`` news and with weekly projections."""
        if self.news is not News.REPORTS and self.this_week is None:
            return self
        return replace(self, kickoff=True)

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
        """The :data:`Estimate.FORM` points per game: :meth:`_blend`, and for a kicker
        or defense only :data:`~ontheclock.waivers.form.GAP_KEPT` of its distance from
        the position's level that week."""
        value = self._blend(player_id, week)
        position = self.stats.positions.get(player_id)
        if position is None or not self.correct_kickers or (kept := GAP_KEPT.get(position)) is None:
            return value
        return pull_to_level(value, self._level(position, week), kept)

    def _level(self, position: Position, week: int) -> float:
        """Mean of the position's :data:`~ontheclock.waivers.stats.LEVEL_PLAYERS` best
        estimates before ``week``."""
        if (level := self._levels.get((position, week))) is None:
            best = sorted(
                (self._blend(p, week) for p, at in self.stats.positions.items() if at is position),
                reverse=True,
            )[:LEVEL_PLAYERS]
            level = self._levels[position, week] = sum(best) / len(best) if best else 0.0
        return level

    def _blend(self, player_id: str, week: int) -> float:
        """A player's own numbers: each game before ``week`` worth a
        mix of his points and his opportunity points, weighted down by age, against the
        (scaled) projection worth a position's ``prior_games``. Without a projection a
        low prior stands in (:data:`~ontheclock.waivers.form.NO_PROJECTION_SHARE`); with
        no game either, 0."""
        position = self.stats.positions.get(player_id)
        w = weights(position, self.form_weights)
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
        if (projected := self.stats.preseason.get(player_id)) is not None:
            return (w.prior_games * w.prior_scale * projected + num) / (w.prior_games + den)
        if not den:
            return 0.0
        if (stand_in := self._stand_in(position)) is None:
            return num / den
        # It only takes away: a mop-up game is not raised to what a regular scores.
        return min(num / den, (w.prior_games * stand_in + num) / (w.prior_games + den))

    def _stand_in(self, position: Position | None) -> float | None:
        """The prior for a player of ``position`` without a projection; ``None`` when
        his games are to count in full."""
        if position is None or (share := NO_PROJECTION_SHARE.get(position)) is None:
            return None
        level = self.stats.position_level(position)
        return None if level is None else share * level

    def _form_chance(self, player_id: str, week: int, now: int) -> float:
        """The :data:`Estimate.FORM` chance he plays ``week`` (his team plays it), from
        his team's games before ``now``."""
        missed, share = self.history(player_id, now)
        return chance_to_play(missed, share, week - now)

    def results_chance(self, player_id: str, week: int, now: int) -> float:
        """The ``results`` news chance he plays ``week``, as known before week ``now``."""
        return self._form_chance(player_id, week, now)

    def history(self, player_id: str, now: int) -> tuple[int | None, float]:
        """His team's games before week ``now``: how many in a row he has just missed
        (``None``: no game yet) and the share of them he played."""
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
        return history

    def _reported(self, player_id: str, week: int, now: int) -> float:
        """``reports`` news: chance he plays ``week``, deciding week ``now``: 0 on a
        bye; defences play whenever their team does."""
        if self._reports.on_bye(player_id, now if self.kickoff else now - 1 or 1, week):
            return 0.0
        if self.stats.positions.get(player_id) is Position.DEF:
            return 1.0
        key = (self.kickoff, player_id, week, now)
        if (known := self._chances.get(key)) is None:
            known = self._chances[key] = self._fitted(player_id, week, now)
        return known

    def _fitted(self, player_id: str, week: int, now: int) -> float:
        known_reports = self._reports
        missed, share = known_reports.history(self.stats, player_id, now)
        if self.kickoff and week == now:
            features = rp.this_week_features(known_reports, player_id, now, missed, share)
            return rp.chance(rp.THIS_WEEK, features)
        if self.kickoff:
            read, model = now, rp.AHEAD_KICKOFF
        elif now == 1:  # no report to read yet
            return chance_to_play(missed, share, week - now)
        else:
            read, model = now - 1, rp.AHEAD_WEDNESDAY
        known = rp.state(known_reports, player_id, read, missed, share)
        return rp.chance(model, rp.ahead_features(known, week - read))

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
        if self.news is News.REPORTS:
            return self._reported(player_id, week, week)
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
        return chance * self.per_game(player_id, now, later=True)

    def expected(self, player_id: str, week: int) -> float:
        """Expected points in ``week``, the week being played."""
        if self.this_week is None or not (self.kickoff or self.this_week.claims_read):
            return self._own_expected(player_id, week)
        number = self.this_week.number(player_id, week)
        if number != 0.0 or self.kickoff or self.this_week.is_out(player_id, week):
            return number
        # Before the injury report a 0 may be Sunday's inactive list: not known yet.
        if own := self._own_expected(player_id, week):  # 0 on a bye
            self.this_week.replaced.add((player_id, week))
        return own

    def _own_expected(self, player_id: str, week: int) -> float:
        chance = self.plays(player_id, week)
        if chance == 0.0:
            return 0.0
        return chance * self.per_game(player_id, week)

    def _chance_later(self, player_id: str, week: int, now: int) -> float:
        """Chance he plays in a ``week`` after ``now``, as known at ``now``."""
        team = self.stats.team_before(player_id, now)
        if team is None or not 1 <= week <= self.stats.weeks:
            return 0.0
        if team not in self.stats.teams_playing[week - 1]:
            return 0.0
        if self.news is News.REPORTS:
            return self._reported(player_id, week, now)
        if self.estimate is Estimate.FORM and self.news is News.RESULTS:
            return self._form_chance(player_id, week, now)
        if self.stats.has_game(player_id, now):
            known = self.plays(player_id, now)
        else:  # a bye now: what his last game said
            known = Knowledge(
                self.stats, News.RESULTS, self.prior_games, estimate=Estimate.SIMPLE
            ).plays(player_id, now + 1)
        return min(PLAYED_LAST, known + RECOVERY_PER_WEEK * (week - now))
