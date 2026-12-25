"""Yahoo is its own platform: the places that tell ESPN from Sleeper never take it for
ESPN, and the player-list copy carries Yahoo's ids."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.domain.enums import Platform, Position
from ontheclock.domain.models import ScoringSettings
from ontheclock.prediction.cpu_seats import has_cpu_seats
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions.advice import check_advisable
from ontheclock.sessions.kept import KeptCopies
from tests.factories import make_context


def test_sleepers_ids_for_yahoo_find_the_player_and_a_shared_id_finds_nobody() -> None:
    index = SleeperIndex(
        [
            SleeperPlayer("1", "A One", Position.RB, "DET", yahoo_id=40001),
            SleeperPlayer("2", "B Two", Position.WR, "MIA", yahoo_id=40002),
            SleeperPlayer("3", "C Three", Position.WR, "MIA", yahoo_id=40002),
            SleeperPlayer("4", "D Four", Position.QB, "KC"),
        ]
    )
    found = index.by_yahoo_id(40001)
    assert found is not None
    assert found.player_id == "1"
    assert index.by_yahoo_id(40002) is None
    assert index.by_yahoo_id(1) is None


def test_the_player_list_copy_keeps_yahoo_ids_and_reads_an_old_copy(tmp_path: Path) -> None:
    copies = KeptCopies(tmp_path)
    now = datetime(2027, 8, 1, tzinfo=UTC)
    copies.save_players(
        SleeperIndex([SleeperPlayer("1", "A One", Position.RB, "DET", 4, None, 40001)]), now
    )
    loaded = copies.load_players()
    assert loaded is not None
    assert loaded.by_yahoo_id(40001) is not None
    # A copy written before Yahoo had six values per player.
    copies._write("players.json.gz", now, [["1", "A One", "RB", "DET", 4, None]])
    old = copies.load_players()
    assert old is not None
    assert old.players["1"].yahoo_id is None
    assert old.players["1"].espn_id == 4


def test_advice_is_given_for_yahoo_only_when_its_scoring_was_read() -> None:
    read = make_context(platform=Platform.YAHOO, scoring=ScoringSettings(raw={"pass_yd": 0.04}))
    check_advisable(read)
    with pytest.raises(AdviceUnavailableError, match="Yahoo"):
        check_advisable(make_context(platform=Platform.YAHOO))


def test_no_seat_of_a_yahoo_draft_is_taken_to_be_the_computers() -> None:
    context = make_context(platform=Platform.YAHOO)
    assert not has_cpu_seats(context)
