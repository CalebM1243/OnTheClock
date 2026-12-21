"""BUG (minor): reading a Sleeper league with more than 20 teams keeps a draft slot past
the format's (clamped) team count.

``recommend/keeper_league.format_of`` clamps ``teams`` to 2..20 but checks the slot
against the unclamped count (``1 <= slot <= teams``), so a 24-team league with the user
in seat 22 reads as ``teams=20, slot=22``. The page then posts a slot the API refuses
(``KeeperLeague.slot`` is ``le=20``; ``plan_snake`` wants ``1..teams``). The slot should
be checked against the clamped count (or dropped to ``None``).

Goes in backend/tests/unit.
"""

from __future__ import annotations

from typing import Any

from ontheclock.adapters.sleeper.schemas import SleeperDraft, SleeperLeague
from ontheclock.recommend.keeper_league import format_of
from tests.conftest import load_sleeper

SCENARIO = "league_snake_3rr"
ME = "800000000000000003"


def test_a_slot_past_the_clamped_teams_is_not_kept() -> None:
    raw: dict[str, Any] = load_sleeper(SCENARIO, "league")
    league = SleeperLeague.model_validate(raw | {"total_rosters": 24})
    draft = SleeperDraft.model_validate(load_sleeper(SCENARIO, "draft") | {"draft_order": {ME: 22}})
    fmt = format_of(league, draft, ME)
    assert fmt.teams == 20
    assert fmt.slot is None or fmt.slot <= fmt.teams
