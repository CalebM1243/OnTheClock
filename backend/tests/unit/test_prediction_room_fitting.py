"""Fitting the room's sharing: which picks count, which drafts the format start is
fitted on, and that its shares are shares."""

from __future__ import annotations

import numpy as np
import pytest

from ontheclock.prediction import room as room_module
from ontheclock.prediction.models import LogitMixture
from ontheclock.prediction.room import NF, FormatStart, fit_room
from tests.unit.test_prediction_room import _TEAMS, _drafts, _format, _styles


def test_the_format_start_gives_shares_that_add_up_to_one() -> None:
    weights = np.random.default_rng(3).normal(size=(NF, 3))

    shares = FormatStart(weights).log_shares(np.log([0.5, 0.3, 0.2]), np.ones(NF))

    assert np.exp(shares).sum() == pytest.approx(1.0)


def test_every_pick_counts_the_top_listed_player_too() -> None:
    prepared = _drafts(lambda rng, d: [0] * _TEAMS, 2)

    rooms = room_module._collect(_styles(), prepared)

    assert [len(one.picks) for one in rooms] == [len(draft.picks) for draft, _, _ in prepared]


def test_the_format_start_is_fitted_on_the_half_it_is_not_scored_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rooms = [
        room_module._Room((False,) * _TEAMS, np.zeros(NF), ((i, np.zeros(1)),) * 10)
        for i in range(20)
    ]
    fitted: list[set[int]] = []
    scored: dict[int, set[int]] = {}

    def fit(model: LogitMixture, some: list[room_module._Room]) -> FormatStart:
        fitted.append({room.picks[0][0] % 2 for room in some})
        return _format(columns=2)

    def loss(model: LogitMixture, room: room_module._Room, share: float) -> float:
        if model.format_start is not None:
            scored.setdefault(len(fitted) - 1, set()).add(room.picks[0][0] % 2)
        return -share  # sharing always helps, so the format start is tried

    monkeypatch.setattr(room_module, "_collect", lambda model, prepared: rooms)
    monkeypatch.setattr(room_module, "_loss", loss)
    monkeypatch.setattr(room_module, "_fit_format", fit)

    fit_room(_styles(), [])

    assert fitted[:2] == [{1}, {0}]
    assert scored == {0: {0}, 1: {1}}
