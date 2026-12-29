"""Players a scoring format's ADP table lacks, added from the season's table over every
format, for a draft whose room gave no list.

A superflex table of 198 players for a board of 238 picks left the simulated room with
nobody to take at the end, so waiting looked free and the whole-draft planner put a
kicker first in round 6.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from ontheclock.domain import Position
from ontheclock.engine import DraftEngine
from ontheclock.prediction.adp import (
    FILL_MIN_SHARED,
    AdpTable,
    ListedPlayer,
    RoomList,
    fill_from_season,
)
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.live import LivePredictor, season_table_for
from ontheclock.prediction.simulate import NEVER_TAKEN
from ontheclock.prediction.universe import Universe
from ontheclock.sessions.predictions import ModelStore
from tests.factories import make_context
from tests.prediction_helpers import follower, make_table

SEASON = make_table(60, key="2027")


def short_table(*lacks: str, size: int = 40) -> AdpTable:
    """A format's table: the first ``size`` players of the season's, twice as late, less
    ``lacks``."""
    table = make_table(size, key="2027/ppr-sf")
    entries = tuple(
        e.model_copy(update={"adp": e.adp * 2, "name": f"{e.name} Jr."})
        for e in table.entries
        if e.player_id not in lacks
    )
    return table.model_copy(update={"entries": entries})


def test_the_seasons_other_players_are_added_and_the_known_ones_stay() -> None:
    table = short_table("p010")
    filled = fill_from_season(table, SEASON)
    by_id = {e.player_id: e for e in filled.entries}
    assert set(by_id) == {e.player_id for e in SEASON.entries}
    # Everyone the table knows keeps his numbers and his spelling.
    assert [e for e in filled.entries if e.name.endswith("Jr.")] == list(table.entries)
    # The one left out goes between the players he goes between in the season's table.
    assert by_id["p009"].adp < by_id["p010"].adp < by_id["p011"].adp
    assert (by_id["p010"].name, by_id["p010"].position) == ("Player 10", Position.K)
    # The ones deeper than anyone the table knows go behind him, in the season's order.
    assert [e.player_id for e in filled.entries[-20:]] == [f"p{i:03d}" for i in range(40, 60)]
    assert (filled.key, filled.drafts) == (table.key, table.drafts)
    Universe.from_adp(filled)  # a valid universe


def test_a_table_that_lacks_nobody_or_shares_too_few_stays_as_it_is() -> None:
    whole = make_table(60, key="2027/ppr")
    assert fill_from_season(whole, SEASON) is whole
    tiny = short_table(size=FILL_MIN_SHARED - 1)
    assert fill_from_season(tiny, SEASON) is tiny


def test_only_positions_the_models_know_are_added() -> None:
    odd = SEASON.entries[-1].model_copy(update={"position": Position.LB})
    season = SEASON.model_copy(update={"entries": (*SEASON.entries[:-1], odd)})
    filled = fill_from_season(short_table(), season)
    assert odd.player_id not in {e.player_id for e in filled.entries}


def _room(predictor: LivePredictor) -> tuple[int, int]:
    """(picks the others make after ours, the fewest players they took in a run)."""
    engine = DraftEngine(make_context(teams=8, rounds=6))
    _, taken = predictor.room_to_the_end(engine, "m1", runs=20, rng=np.random.default_rng(1))
    others = [p for p in engine.remaining_picks() if p.manager_id != "m1"]
    return len(others), int((taken < NEVER_TAKEN).sum(axis=1).min())


def test_the_simulated_room_does_not_run_out_of_players_before_the_draft_ends() -> None:
    table = short_table(size=FILL_MIN_SHARED)
    picks, took = _room(LivePredictor(follower(1.0), table, runs=50))
    assert took < picks  # what went wrong: the last picks took nobody
    picks, took = _room(LivePredictor(follower(1.0), table, runs=50, season_adp=SEASON))
    assert took == picks


def test_a_room_that_gave_its_list_is_predicted_as_before() -> None:
    table = short_table("p010", "p020")
    listed = RoomList(
        ListedPlayer(e.player_id, e.adp, e.name, e.position) for e in make_table().entries
    )
    plain = LivePredictor(follower(1.0), table, runs=50)
    filled = LivePredictor(follower(1.0), table, runs=50, season_adp=SEASON)
    assert filled.table_for(listed, "2027") == plain.table_for(listed, "2027")
    engine = DraftEngine(make_context(teams=8, rounds=4))
    report = filled.predict(engine, "m2", rng=np.random.default_rng(1), room_list=listed)
    assert report.players_from_list == 2
    # Without one the season's players are there, and none is said to be from a list.
    report = filled.predict(engine, "m2", rng=np.random.default_rng(1))
    assert report.players_from_list == 0
    assert filled.table_for(None, "2027") == fill_from_season(table, SEASON)
    assert plain.table_for(None, "2027") is table


def test_the_seasons_table_is_the_one_of_the_season_the_table_covers() -> None:
    table = short_table()
    book = AdpBook({"2027": SEASON, "2027/ppr-sf": table, "2026": make_table(key="2026")})
    assert season_table_for(book, table) is SEASON
    assert season_table_for(book, SEASON) is None
    assert season_table_for(AdpBook({"2027/ppr-sf": table}), table) is None


def test_the_server_gives_its_predictor_the_seasons_table(tmp_path: Path) -> None:
    table = short_table().model_copy(update={"key": "2027/std"})
    book = AdpBook({"2027": SEASON, "2027/std": table})
    (tmp_path / "adp.json").write_text(json.dumps(book.to_dict()))
    (tmp_path / "archetypes.json").write_text(json.dumps(follower(1.0).to_dict()))
    predictor = ModelStore(tmp_path).predictor_for(make_context(teams=8, rounds=4))
    assert predictor.adp == table
    assert predictor.table_for(None, "2027") == fill_from_season(table, SEASON)
