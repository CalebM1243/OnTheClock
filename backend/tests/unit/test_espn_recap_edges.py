"""The edges of an ESPN league's recap (issue #2437): the games planned for the last week,
how long a regular-season week may last, a playoff game not played yet, a swap that would
only have tied, and a week in which nobody scored. Made-up leagues."""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

from ontheclock.story.facts import _emptied
from ontheclock.transactions.espn import (
    EspnHistorySnapshot,
    HistoryGame,
    _weekly_games,
    espn_input,
    espn_story_schedule,
    without_later_weeks,
)
from ontheclock.transactions.grade import SeasonData
from tests.unit.test_espn_two_week_recap import SPANS, _book, _game, _snapshot


def _data(snapshot: EspnHistorySnapshot | None = None) -> SeasonData:
    data, _, _ = espn_input(snapshot or _snapshot())
    return data


def test_the_games_planned_for_the_last_week_are_kept() -> None:
    planned = [{"week": week, "home": 1, "away": 2} for week in (17, 18, 19)]
    raw = _snapshot().model_dump(by_alias=True)
    snapshot = EspnHistorySnapshot.model_validate(
        {**raw, "finalScoringPeriod": 18, "pairings": planned}
    )
    assert [p.week for p in without_later_weeks(snapshot).pairings] == [17, 18]


def test_the_last_regular_week_may_not_last_two_weeks() -> None:
    spans = {
        **{str(w): [w] for w in range(1, 14)},
        "14": [14, 15],
        "15": [16, 17],
        "16": [18],
    }
    assert spans != SPANS
    snapshot = _snapshot(spans=spans)
    assert snapshot.regular_weeks == 14
    assert espn_story_schedule(snapshot, _data(snapshot)) is None


def test_a_playoff_game_not_played_yet_is_no_game() -> None:
    def told(home: float, away: float) -> int:
        game = HistoryGame.model_validate(
            {"week": 15, "home": 1, "away": 2, "homeScore": home, "awayScore": away}
        )
        return len(_weekly_games(game, [15], _data(), {}))

    assert told(0, 0) == 0
    assert told(0, 88.5) == 1
    assert told(88.5, 0) == 1


async def test_a_swap_that_would_only_have_tied_did_not_win_it() -> None:
    # Team 1's bench man scored 1.0, what team 2 scored: with him in, a tie.
    book = await _book(_snapshot(points={(3, 1): 0.5, (3, 2): 1.0}))
    swap = _game(book, 3, 1, 2).second.swap
    assert swap is not None
    assert swap.gain == 0.5
    assert not swap.flips
    # A tenth less for team 2, and the same swap would have won it.
    book = await _book(_snapshot(points={(3, 1): 0.5, (3, 2): 0.9}))
    swap = _game(book, 3, 1, 2).second.swap
    assert swap is not None
    assert swap.flips


def test_a_week_in_which_nobody_scored_empties_nobody() -> None:
    # Only a team with no game that week has a roster.
    data = cast("SeasonData", SimpleNamespace(rosters={3: {9: frozenset({"p"})}}))
    assert _emptied(3, {1: 0.0, 2: 0.0}, data) == frozenset()
    # With one score, the empty team's zero is no score.
    assert _emptied(3, {1: 0.0, 2: 50.0}, data) == frozenset({1})
