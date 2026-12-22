"""ESPN players matched onto Sleeper's ids."""

from __future__ import annotations

import pytest

from ontheclock.adapters.espn.players import (
    CatalogPlayer,
    PlayerResolver,
    SleeperIndex,
    SleeperPlayer,
    catalog_from,
)
from ontheclock.adapters.espn.schemas import EspnPlayer
from ontheclock.domain.enums import Position
from ontheclock.domain.nfl import name_key
from tests.espn_helpers import espn_players, sleeper_players_payload


@pytest.fixture
def resolver() -> PlayerResolver:
    index = SleeperIndex.from_payload(sleeper_players_payload())
    catalog = catalog_from(EspnPlayer.model_validate(p) for p in espn_players())
    return PlayerResolver(index, catalog)


def test_matched_by_sleepers_record_of_the_espn_id(resolver: PlayerResolver) -> None:
    player = resolver.resolve(4429795)
    assert player.player_key == "sleeper:9221"
    assert player.platform_id == "4429795"
    assert player.name == "Jahmyr Gibbs"
    assert player.position is Position.RB
    assert player.nfl_team == "DET"
    assert resolver.matched_by["espnId"] == 1


def test_matched_by_name_position_and_team(resolver: PlayerResolver) -> None:
    # Sleeper has no ESPN id for him and a free-agent namesake; the team settles it.
    player = resolver.resolve(3054211)
    assert player.player_key == "sleeper:4983"
    assert player.name == "D.J. Moore Jr."
    assert resolver.matched_by["name"] == 1


def test_a_namesake_at_another_position_is_not_a_match(resolver: PlayerResolver) -> None:
    # Josh Allen the quarterback has an ESPN id at Sleeper; the linebacker is a
    # different person with a different id.
    assert resolver.resolve(3121422).player_key == "sleeper:4984"


def test_defenses(resolver: PlayerResolver) -> None:
    player = resolver.resolve(-16008)
    assert player.player_key == "sleeper:DET"
    assert player.position is Position.DEF
    assert player.nfl_team == "DET"
    assert resolver.resolve(-16028).player_key == "sleeper:WAS"


def test_an_unknown_player_keeps_an_espn_key_and_his_espn_name(resolver: PlayerResolver) -> None:
    player = resolver.resolve(4569618)
    assert player.player_key == "espn:4569618"
    assert player.name == "Rookie Nobody"
    assert player.position is Position.RB
    assert player.nfl_team == "JAX"
    assert resolver.unmatched == 1


def test_a_player_nobody_listed(resolver: PlayerResolver) -> None:
    player = resolver.resolve(123)
    assert player.player_key == "espn:123"
    assert player.name == "ESPN player 123"
    assert player.position is None


def test_results_are_kept(resolver: PlayerResolver) -> None:
    first = resolver.resolve(4429795)
    assert resolver.resolve(4429795) is first
    assert resolver.matched_by["espnId"] == 1


def test_without_sleepers_list_players_keep_espn_keys() -> None:
    catalog = catalog_from(EspnPlayer.model_validate(p) for p in espn_players())
    resolver = PlayerResolver(None, catalog)
    assert resolver.resolve(4429795).player_key == "espn:4429795"
    assert resolver.resolve(-16008).player_key == "sleeper:DET"


def test_two_sleeper_players_claiming_one_espn_id_are_not_believed() -> None:
    index = SleeperIndex(
        [
            SleeperPlayer("1", "A B", Position.WR, "DET", espn_id=5),
            SleeperPlayer("2", "C D", Position.WR, "DET", espn_id=5),
        ]
    )
    assert index.by_espn_id(5) is None


def test_two_namesakes_on_one_team_are_not_guessed_between() -> None:
    index = SleeperIndex(
        [
            SleeperPlayer("1", "Mike Williams", Position.WR, "NYJ"),
            SleeperPlayer("2", "Mike Williams", Position.WR, "NYJ"),
        ]
    )
    assert index.by_name("Mike Williams", Position.WR, "NYJ") is None
    resolver = PlayerResolver(index, {9: CatalogPlayer(9, "Mike Williams", Position.WR, "NYJ")})
    assert resolver.resolve(9).player_key == "espn:9"


def test_the_payload_must_be_an_object() -> None:
    with pytest.raises(ValueError, match="not an object"):
        SleeperIndex.from_payload([1, 2])


def test_odd_entries_are_skipped_or_read_leniently() -> None:
    index = SleeperIndex.from_payload(
        {
            "1": {"first_name": "Amon-Ra", "last_name": "St. Brown", "position": "WR",
                  "team": "DET", "espn_id": 4374302},
            "2": {"full_name": "X", "position": "WR", "espn_id": True},
            "3": {"full_name": "Y", "position": "WR", "espn_id": "-4"},
            4: {"full_name": "Z"},
            "5": None,
        }
    )  # fmt: skip
    assert len(index) == 3
    found = index.by_espn_id(4374302)
    assert found is not None
    assert found.name == "Amon-Ra St. Brown"
    assert index.by_name("Amon Ra St Brown", Position.WR, None) is found


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("D.J. Moore Jr.", "DJ Moore"),
        ("Ja'Marr Chase", "JaMarr Chase"),
        ("Kenneth Walker III", "Kenneth Walker"),
        ("Amon-Ra St. Brown", "Amon Ra St Brown"),
        ("José Núñez", "Jose Nunez"),
    ],
)
def test_names_compare_without_punctuation_suffixes_or_accents(a: str, b: str) -> None:
    assert name_key(a) == name_key(b)


def test_the_catalog_is_bounded_and_skips_unknown_positions() -> None:
    many = [EspnPlayer(id=i, fullName=f"P {i}", defaultPositionId=7) for i in range(1, 7000)]
    catalog = catalog_from(many)
    assert len(catalog) == 6000
    assert catalog[1].position is None  # a punter
