"""The nightly ESPN mock test's rehearsal (tests/espn_live/bundle.py): the recorded mock
from its first pick, in snake order, with ESPN's own names, and an INIT for an empty
board that the server reads."""

from __future__ import annotations

from ontheclock.adapters.espn.frames import decode_init
from tests.espn_live.bundle import bundle
from tests.espn_replay import snake_team


def test_the_rehearsal_is_the_whole_recorded_mock_in_order() -> None:
    made = bundle()
    teams, rounds = made["teams"], made["rounds"]
    picks = made["picks"]
    assert len(picks) == teams * rounds == 192
    assert [p["team"] for p in picks] == [snake_team(n, teams) for n in range(1, 193)]
    assert len({p["playerId"] for p in picks}) == len(picks)
    assert all(p["name"].strip() and p["position"] != "?" for p in picks)
    assert picks[0]["name"] == "Bijan Robinson"
    assert sum(p["team"] == made["myTeam"] for p in picks) == rounds


def test_the_league_and_init_describe_an_empty_board() -> None:
    made = bundle()
    assert made["league"]["id"] == made["leagueId"]
    assert made["league"]["settings"]["draftSettings"]["leagueSubType"] == "MOCKDRAFT_LOBBY"
    assert len(made["league"]["teams"]) == made["teams"]
    words = made["init"].split()
    assert words[0] == "INIT"
    assert decode_init(words[1], league_id=made["leagueId"]) == ()
