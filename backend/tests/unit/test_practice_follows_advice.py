"""A practice draft in which the person always takes the advice's first choice: every
player the advice names can be found and drafted, even one the pick table lacks (PR 898).

The real :class:`AdviceService` reads made-up projections that hold two kickers and two
defenses (the best of their kind) the table of the pick model has never heard of.
"""

from __future__ import annotations

from datetime import date
from typing import Any, cast

import pytest

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.practice.drafts import PracticeDraft, PracticeDrafts
from ontheclock.practice.league import PracticeSettings
from ontheclock.prediction.live import LivePredictor
from ontheclock.sessions import DraftSession
from ontheclock.sessions.advice import AdviceLimits, AdviceService, ProjectionStore
from ontheclock.sessions.predictions import PredictionLimits, PredictionService
from tests.prediction_helpers import POSITION_CYCLE, follower, make_table

QUICK = AdviceLimits(timeout_seconds=30.0)
LISTED = 300
ADDED = ("x00", "x01", "x02", "x03")  # two kickers, then two defenses


def _row(player_id: str, position: str, points: float, last: str) -> dict[str, Any]:
    return {
        "player_id": player_id,
        "player": {
            "first_name": "Player",
            "last_name": last,
            "position": position,
            "team": "KC",
        },
        "stats": {"pts_std": points, "rec": 40.0},
        "company": "madeup",
        "season": "2027",
        "week": None,
        "updated_at": 1_800_000_000_000,
    }


def projections() -> list[SleeperStatRow]:
    rows = [
        _row(f"p{n:03d}", POSITION_CYCLE[n % len(POSITION_CYCLE)].value, 300.0 - n, str(n))
        for n in range(LISTED)
    ]
    # The added players are the best of their kind, so the advice names them.
    rows += [
        _row("x00", "K", 400.0, "X00"),
        _row("x01", "K", 399.0, "X01"),
        _row("x02", "DEF", 400.0, "X02"),
        _row("x03", "DEF", 399.0, "X03"),
    ]
    return STAT_ROWS.validate_python(rows)


async def following_the_advice(seed: int, lineup: str) -> tuple[PracticeDraft, list[str]]:
    table = make_table(LISTED, key="2027/ppr")
    odds = PredictionService(
        lambda _c: LivePredictor(follower(6.0), table, runs=50, max_rounds=None, team_range=None),
        PredictionLimits(runs=50, workers=1),
    )

    async def fetch(_season: str) -> list[SleeperStatRow]:
        return projections()

    advice = AdviceService(
        ProjectionStore(fetch, QUICK), odds, QUICK, today=lambda: date(2027, 9, 5)
    )
    held = PracticeDrafts(
        odds, None, season=lambda: "2027", seed=seed, extra_players=advice.projected_players
    )
    settings = PracticeSettings(teams=4, bench=6, slot=2, lineup=lineup)  # type: ignore[arg-type]
    draft = await held.create(settings, owner=None, client="c")
    assert isinstance(draft, PracticeDraft)
    named: list[str] = []
    try:
        view = await draft.view()
        while not view.complete:
            assert view.your_turn
            served = await advice.advice(cast(DraftSession, draft), draft.me.platform_id)
            first = served.advice.advice.options[0]
            player_id = first.player_id.removeprefix("sleeper:")
            named.append(player_id)
            # Findable by its name (as the person would look for it), and takable.
            found = await draft.available(query=first.name, limit=5)
            assert player_id in {p.player_id for p in found}, first.name
            view = await draft.pick(player_id)
    finally:
        await advice.close()
        await odds.close()
    return draft, named


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("lineup", ["1qb", "sf"])
async def test_a_draft_that_always_follows_the_advice_takes_every_player_it_names(
    seed: int, lineup: str
) -> None:
    draft, named = await following_the_advice(seed, lineup)
    mine = {
        pick.player.platform_id
        for pick in draft.engine.picks
        if pick.manager.platform_id == draft.me.platform_id
    }
    assert set(named) == mine  # every named player ended up on the person's team
    assert len(named) == len(set(named))
    assert set(named) & set(ADDED), "the advice never named an added player: the test is idle"
