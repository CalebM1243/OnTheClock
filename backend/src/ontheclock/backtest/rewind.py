"""Draft rewind: one seat of one past draft, replayed with the advice making its picks,
pick by pick beside what the manager really took, and the two teams scored on the
real season (docs/REWIND.md).

It is the backtest (:mod:`ontheclock.backtest.run`) for a single seat, built from the
same pieces, so a rewind's gain is the number ``ontheclock backtest run`` gives for the
same seat and settings (a test holds the two equal). The same fairness rules hold:

* projections only from a payload checked to be preseason (:data:`CLEAN_SEASONS`), and
  only for drafts held in the weeks it fits (not before it was made);
* ADP from drafts of earlier weeks only (``AdpBook.table_for``);
* pick odds only from a model that never trained on the draft (else no odds, said so);
* every other team takes what it really took (a stand-in by ADP when the seat already
  has him), and the real manager's players leave the board at their real pick;
* the seat is placed against the league's real other teams.

What it adds over the backtest is detail: per pick, the real player and the advised
one, what each would have added to the team by the advice's own draft-day reckoning,
and what each scored that season (hindsight, labelled as such), and the season scored
three ways (best ball, lineups set by projections, and with the waiver-wire stand-in),
so a reader does not trust a gain that only hindsight shows.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from ontheclock.backtest.replay import context_for, left_out, ranking_from, replay
from ontheclock.backtest.run import (
    ADVICE,
    ADVICE_NO_ODDS,
    BacktestConfig,
    ReportModel,
    SeasonData,
    _check_split,
    _drafter,
    _League,
    _lineup_inputs,
    _positions,
)
from ontheclock.backtest.scoring import WireWeeks, ranks, team_weeks
from ontheclock.backtest.strategies import AdviceDrafter
from ontheclock.domain.enums import Position
from ontheclock.domain.models import PlayerRef
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.live import (
    PredictionUnavailableError,
    check_predictable,
    live_max_rounds,
)

CLEAN_SEASONS: Mapping[str, tuple[str, str]] = {
    "2025": ("2025-W34", "2025-W37"),
    "2026": ("2026-W34", "2026-W37"),
}
"""Seasons whose saved Sleeper projections are preseason (docs/BACKTEST.md, "Dating a
projections payload"), and the ISO weeks a draft must start in to be rewound against
them: from the week the payload's ADP dates it to (late August) to the season's first
week. A draft held earlier would get projections that know news from after it. Older
payloads were revised during their season and know how it went, so their drafts are
refused rather than given a flattering number."""

WAYS = ("best", "projected", "wire")
"""The ways a rewound draft is scored: the backtest's lineups but ``replay``, which the
rewind page does not show."""


class RewindRefusedError(ValueError):
    """This draft can't be rewound fairly. The message is for the person: it names no
    path and says why."""


def refusal(draft: CorpusDraft, seat: int) -> str | None:
    """Why ``draft`` can't be rewound for column ``seat``, in words for the person;
    ``None`` when it can."""
    window = CLEAN_SEASONS.get(draft.season)
    if window is None:
        seasons = " and ".join(sorted(CLEAN_SEASONS))
        return (
            f"Rewinds cover {seasons} drafts only. The projections saved for"
            f" {draft.season} were updated during that season, so the advice would know"
            " how it went."
        )
    if draft.start_week is None:
        return "This draft has no start date, so we can't tell what was known when it began."
    if draft.start_week < window[0]:
        return (
            f"The {draft.season} projections we have are from late August; this draft was"
            " held before them, so the advice would know news from after it."
        )
    if draft.start_week > window[1]:
        return (
            f"This draft was held after the {draft.season} season began; rewinds cover drafts"
            " held before the first games."
        )
    reason = left_out(draft, include_mocks=True)
    if reason is not None:
        return f"This draft can't be replayed faithfully ({reason})."
    if not 1 <= seat <= draft.teams:
        return f"There is no team {seat} in a {draft.teams}-team draft."
    return None


class RewindPlayer(ReportModel):
    player_id: str
    name: str
    position: Position | None
    nfl_team: str | None
    season_points: float
    """What he scored that season in the league's scoring (all weeks scored). Hindsight:
    nobody knew it on draft day."""
    advice_value: float | None
    """What the advice said, at this pick, he would add to the team (projected season
    points, ``Option.team_value``); ``None`` when he was not among its options (gone
    from the board, or far down its list)."""


class RewindPick(ReportModel):
    pick_no: int
    round: int
    real: RewindPlayer
    """Who the manager really took."""
    advised: RewindPlayer
    """Who the advice took in the replay (the same player when it agreed)."""
    agreed: bool
    value_gap: float | None
    """How far the advice's score for the real pick fell below its score for its own
    (``Option.behind_best``: what he adds to the team plus what the team's following
    picks are expected to add, on draft day). ``None`` when the real pick was not among
    the options the advice scored that far (gone, or far down its list)."""


class RewindTotals(ReportModel):
    lineups: str
    """How each week's lineup was set (see ``BacktestConfig.lineups``)."""
    weeks: int
    real_points: float
    advised_points: float
    gain: float
    """``advised_points - real_points``: the backtest's points gain for this seat."""
    gain_per_week: float
    real_place: float
    advised_place: float
    """Place in the league by season points against the real other teams (1 = most)."""
    real_win_rate: float | None = None
    advised_win_rate: float | None = None
    real_playoffs: float | None = None
    advised_playoffs: float | None = None
    real_title: float | None = None
    advised_title: float | None = None
    """Head to head over random schedules (``None``: no head-to-head for this league)."""


class DraftRewind(ReportModel):
    season: str
    week: str | None
    teams: int
    rounds: int
    seat: int
    strategy: str
    """``advice`` (with pick odds) or ``advice-no-odds``."""
    odds_note: str | None
    """Why the advice ran without pick odds, if it did."""
    scoring: str
    """How teams were scored, in words."""
    picks: tuple[RewindPick, ...]
    totals: dict[str, RewindTotals]
    """By lineups (``best``, ``projected``, ``wire``; only ``best`` without weekly stats)."""
    substitutions: int
    """Other teams' picks that needed a stand-in because the advice took their player."""
    gone: int
    """The real manager's players that left the board at his pick though the advice had
    not taken them."""
    fell_back: int
    """Picks the advice had no option for (made by ADP instead)."""


def odds_problem(draft: CorpusDraft, data: SeasonData, config: BacktestConfig) -> str | None:
    """Why the pick odds can't be used fairly on ``draft``, or ``None`` if they can."""
    if data.model is None:
        return "no pick model held out this season on the server"
    try:
        _check_split(data, config)
    except ValueError:
        return "the pick model was fitted on this season's drafts"
    if data.split is not None and data.split.role(draft) == "train":
        return "the pick model was trained on this draft"
    try:
        check_predictable(
            context_for(draft),
            max_rounds=live_max_rounds(data.max_rounds),
            team_range=data.team_range,
        )
    except PredictionUnavailableError:
        return "this board is outside what the pick model was fitted on"
    return None


def _player(
    pid: str,
    players: Mapping[str, PlayerRef],
    draft: CorpusDraft,
    points: Mapping[str, float],
    value: float | None,
) -> RewindPlayer:
    known = players.get(pid)
    pick = next((p for p in draft.picks if p.player_id == pid), None)
    return RewindPlayer(
        player_id=pid,
        name=known.name if known else (pick.name if pick else pid),
        position=known.position if known else (pick.position if pick else None),
        nfl_team=known.nfl_team if known else (pick.nfl_team if pick else None),
        season_points=round(points.get(pid, 0.0), 2),
        advice_value=None if value is None else round(value, 2),
    )


def _picks(
    draft: CorpusDraft,
    seat: int,
    advised: Sequence[str],
    turns: Sequence[Mapping[str, tuple[float, float | None]]],
    players: Mapping[str, PlayerRef],
    points: Mapping[str, float],
) -> tuple[RewindPick, ...]:
    mine = [pick for pick in draft.picks if pick.team == seat]
    out = []
    for pick, chosen, options in zip(mine, advised, turns, strict=True):
        real_value, real_behind = options.get(pick.player_id, (None, None))
        advised_value, advised_behind = options.get(chosen, (None, None))
        gap = None
        if real_behind is not None and advised_behind is not None:
            gap = round(real_behind - advised_behind, 2)
        out.append(
            RewindPick(
                pick_no=pick.pick_no,
                round=pick.round,
                real=_player(pick.player_id, players, draft, points, real_value),
                advised=_player(chosen, players, draft, points, advised_value),
                agreed=chosen == pick.player_id,
                value_gap=gap,
            )
        )
    return tuple(out)


def rewind_seat(
    draft: CorpusDraft, seat: int, data: SeasonData, config: BacktestConfig | None = None
) -> DraftRewind:
    """Rewind column ``seat`` of ``draft`` (see the module). ``config`` carries the
    advice's settings, the pick odds' runs, the seed and the schedules, as for a
    backtest (its ``lineups`` is ignored: every way is scored). Raises
    :class:`RewindRefusedError` for a draft that can't be rewound fairly."""
    config = config or BacktestConfig()
    reason = refusal(draft, seat)
    if reason is None and draft.season != data.season:
        reason = f"The server's {data.season} season data can't score a {draft.season} draft."
    table = data.book.table_for(draft)
    if reason is None and table is None:
        reason = "There are no draft positions (ADP) from before this draft to replay it with."
    if reason is not None or table is None:
        raise RewindRefusedError(reason)
    odds_note = odds_problem(draft, data, config)
    strategy = ADVICE if odds_note is None else ADVICE_NO_ODDS
    players = data.players()
    baselines = data.baselines(draft.ppr, draft.te_premium, draft.scoring_table)
    weeks = data.actual(draft.ppr, draft.te_premium, draft.scoring_table)
    ranking = ranking_from(
        (entry.player_id for entry in table.entries),
        players,
        extra=[one.player_id.removeprefix("sleeper:") for one in baselines],
    )
    positions = _positions(draft, players)
    drafter, _ = _drafter(strategy, draft, seat, data, config, ranking, table)
    if not isinstance(drafter, AdviceDrafter):  # pragma: no cover - both are advice
        raise TypeError("the rewind replays the advice")
    drafter.turns = []
    played = replay(draft, seat, drafter, players=players, ranking=ranking)
    real = replay(draft, 1, None, players=players, ranking=ranking).rosters

    totals: dict[str, RewindTotals] = {}
    for lineups in WAYS if data.weekly else ("best",):
        mode = replace(config, lineups=lineups)
        projected, wire = _lineup_inputs(draft, data, mode, baselines)

        def score(
            roster: Sequence[str],
            projected: Mapping[str, float] | None = projected,
            wire: WireWeeks | None = wire,
        ) -> list[float]:
            return team_weeks(draft.roster_slots, roster, positions, weeks, projected, wire)

        league = _League.of(draft, {team: score(roster) for team, roster in real.items()}, mode)
        totals[lineups] = _totals(lineups, seat, league, score(played.rosters[seat]))

    season_points = {pid: sum(week.get(pid, 0.0) for week in weeks) for pid in positions}
    return DraftRewind(
        season=draft.season,
        week=draft.start_week,
        teams=draft.teams,
        rounds=draft.rounds,
        seat=seat,
        strategy=strategy,
        odds_note=odds_note,
        scoring=data.scoring_for("wire"),
        picks=_picks(draft, seat, played.seat_picks, drafter.turns, players, season_points),
        totals=totals,
        substitutions=played.substitutions,
        gone=len(played.gone),
        fell_back=drafter.fell_back,
    )


def _totals(lineups: str, seat: int, league: _League, mine: list[float]) -> RewindTotals:
    real_weeks = league.weeks[seat]
    real_points, advised_points = sum(real_weeks), sum(mine)
    scores = {team: sum(w) for team, w in league.weeks.items()}
    real_odds = league.season(seat, real_weeks)
    advised_odds = league.season(seat, mine)
    played = max(len(mine), 1)
    return RewindTotals(
        lineups=lineups,
        weeks=len(mine),
        real_points=round(real_points, 2),
        advised_points=round(advised_points, 2),
        gain=round(round(advised_points, 2) - round(real_points, 2), 2),
        gain_per_week=round((advised_points - real_points) / played, 2),
        real_place=ranks(scores)[seat],
        advised_place=ranks({**scores, seat: advised_points})[seat],
        real_win_rate=None if real_odds is None else real_odds.win_rate,
        advised_win_rate=None if advised_odds is None else advised_odds.win_rate,
        real_playoffs=None if real_odds is None else real_odds.playoffs,
        advised_playoffs=None if advised_odds is None else advised_odds.playoffs,
        real_title=None if real_odds is None else real_odds.title,
        advised_title=None if advised_odds is None else advised_odds.title,
    )
