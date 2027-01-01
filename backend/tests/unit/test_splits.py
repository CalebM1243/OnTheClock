"""With and without a teammate (issue #2876). All rows are made up and counted by hand."""

from __future__ import annotations

from collections.abc import Sequence
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.enums import Position
from ontheclock.waivers import splits
from ontheclock.waivers.service import WaiverService
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import LEAGUE, ROUTE, install
from tests.unit.test_lineup_api import _api, league

__all__ = ["league"]  # the Sleeper fixture, used by name


def row(
    player: str,
    points: float,
    *,
    team: str = "SEA",
    position: str = "WR",
    targets: int = 4,
    snaps: int = 60,
) -> SleeperStatRow:
    stats = {
        "pts_std": points,
        "rec_yd": points * 10,
        "off_snp": snaps,
        "tm_off_snp": 100,
        "rec_tgt": targets,
    }
    return SleeperStatRow.model_validate(
        {"player_id": player, "team": team, "stats": stats, "player": {"position": position}}
    )


def out(player: str, team: str = "SEA", position: str = "WR") -> SleeperStatRow:
    """A row of a man who didn't get into the game."""
    return SleeperStatRow.model_validate(
        {"player_id": player, "team": team, "stats": {}, "player": {"position": position}}
    )


def weeks(*players: Sequence[SleeperStatRow | None]) -> list[list[SleeperStatRow]]:
    """One list a player, week 1 first (``None``: no row that week)."""
    length = max(len(p) for p in players)
    return [[p[w] for p in players if w < len(p) and p[w] is not None] for w in range(length)]  # type: ignore[misc]


def found(*players: Sequence[SleeperStatRow | None]) -> splits.Season:
    return splits.season(weeks(*players), lambda s: s.get("pts_std", 0.0))


# Weeks 1 to 6: "mate" plays 1 to 3 and misses 4 to 6 (week 5 with no row at all).
ME = [row("me", p, targets=t) for p, t in ((6, 3), (8, 4), (10, 5), (20, 9), (22, 10), (24, 11))]
MATE = [row("mate", 12), row("mate", 12), row("mate", 12), out("mate"), None, out("mate")]


def test_the_averages_and_counts_match_a_count_by_hand() -> None:
    (one,) = splits.teammates(found(ME, MATE), "me")
    assert one.player_id == "mate"
    assert (one.beside.games, one.beside.points, one.beside.targets) == (3, 8.0, 4.0)
    assert (one.without.games, one.without.points, one.without.targets) == (3, 22.0, 10.0)
    assert (one.weeks_beside, one.weeks_without) == ((1, 2, 3), (4, 5, 6))


@pytest.mark.parametrize(
    "mate",
    [
        [row("mate", 12)] * 5 + [out("mate")],  # missed one only
        [row("mate", 12)] * 2 + [out("mate")] * 4,  # played two only
        [row("mate", 5)] * 3 + [out("mate")] * 3,  # under six points a game
    ],
)
def test_a_teammate_who_doesnt_matter_is_left_out(mate: list[SleeperStatRow]) -> None:
    assert splits.teammates(found(ME, mate), "me") == []


def test_a_teammate_on_another_club_is_neither_with_nor_without() -> None:
    mate = [row("mate", 12, team="DEN")] * 2 + [row("mate", 12)] * 3 + [out("mate")] * 2
    mine = [row("me", 10)] * 7
    (one,) = splits.teammates(found(mine, mate), "me")
    assert (one.weeks_beside, one.weeks_without) == ((3, 4, 5), (6, 7))


def test_a_traded_player_counts_only_the_games_at_the_shared_club() -> None:
    mine = [row("me", 30, team="DEN")] * 2 + [row("me", 10)] * 3 + [row("me", 14)] * 2
    mate = [row("mate", 12)] * 5 + [out("mate")] * 2
    (one,) = splits.teammates(found(mine, mate), "me")
    assert (one.weeks_beside, one.beside.points) == ((3, 4, 5), 10.0)
    assert (one.weeks_without, one.without.points) == ((6, 7), 14.0)


def test_a_bye_is_neither() -> None:
    mine = [row("me", 10)] * 3 + [None] + [row("me", 10)] * 2
    mate = [row("mate", 12)] * 3 + [None] + [out("mate")] * 2
    (one,) = splits.teammates(found(mine, mate), "me")
    assert one.weeks_without == (5, 6)


def test_week_18_is_listed_and_not_averaged() -> None:
    mine = [row("me", 10)] * 17 + [row("me", 50)]
    mate = [row("mate", 12)] * 14 + [out("mate")] * 4
    season = found(mine, mate)
    (one,) = splits.teammates(season, "me")
    assert (one.without.games, one.without.points) == (3, 10.0)
    assert 18 in season.players["me"].games


def test_a_game_he_left_early_counts_and_says_so() -> None:
    mine = [row("me", 10, snaps=80), row("me", 2, snaps=5)]
    games = found(mine).players["me"].games
    assert [g.left_early for _, g in sorted(games.items())] == [False, True]


def test_at_most_six_best_first_and_no_kickers() -> None:
    mine = [row("me", 10)] * 6
    mates = [[row(f"m{n}", 6 + n)] * 4 + [out(f"m{n}")] * 2 for n in range(8)]
    kicker = [row("k", 20, position="K")] * 4 + [out("k", position="K")] * 2
    listed = splits.teammates(found(mine, *mates, kicker), "me")
    assert [t.player_id for t in listed] == ["m7", "m6", "m5", "m4", "m3", "m2"]


def test_the_largest_differences_of_the_season() -> None:
    mine = [row("me", 6)] * 3 + [row("me", 22)] * 3
    listed = splits.largest(found(mine, MATE))
    assert [(player, t.player_id) for player, t in listed] == [("me", "mate")]


LISTED = {
    "me": SimpleNamespace(
        player_id="me", name="Me Person", team="SEA", espn_id=11, position=Position.WR
    ),
    "mate": SimpleNamespace(
        player_id="mate", name="Mate Person", team="SEA", espn_id=None, position=Position.WR
    ),
}


def _serve(monkeypatch: pytest.MonkeyPatch, api: Any, me: Sequence[SleeperStatRow]) -> None:
    rows = weeks(me, MATE)

    async def played(self: WaiverService, year: str, week: int) -> Any:
        return lambda: rows, 1

    monkeypatch.setattr(WaiverService, "played_rows", played)
    api.app.state.sleeper_players = SimpleNamespace(positions=lambda: LISTED)


def test_the_route_answers_one_player_in_the_scoring_asked(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _api() as api:
        _serve(monkeypatch, api, ME)
        standard = api.get("/api/v1/players/me/splits?scoring=std").json()
        ppr = api.get("/api/v1/players/me/splits?scoring=ppr").json()
    (one,) = standard["teammates"]
    assert (one["player"]["name"], one["withHim"]["points"], one["withoutHim"]["games"]) == (
        "Mate Person",
        8.0,
        3,
    )
    assert [g["week"] for g in standard["games"]] == [1, 2, 3, 4, 5, 6]
    assert ppr["teammates"][0]["player"]["playerId"] == "mate"


def test_a_sleeper_league_and_the_seasons_list(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(fake_sleeper)
    with _api() as api:
        _serve(monkeypatch, api, ME)
        one = api.get(f"{ROUTE}/players/me/splits")
        top = api.get("/api/v1/nfl/splits?scoring=std").json()
    assert one.status_code == 200, LEAGUE
    assert [r["player"]["name"] for r in top["rows"]] == ["Me Person"]
    assert top["rows"][0]["teammate"]["player"]["name"] == "Mate Person"


def test_somebody_who_hasnt_played_has_nothing_to_show(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _api() as api:
        _serve(monkeypatch, api, ME)
        body = api.get("/api/v1/players/nobody/splits").json()
    assert (body["teammates"], body["games"], body["closed"]) == ([], [], None)


def test_outside_the_season_it_says_so(
    league: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    league.responses["/state/nfl"] = {"season": "2027", "season_type": "pre", "week": 1}
    with _api() as api:
        _serve(monkeypatch, api, ME)
        assert api.get("/api/v1/players/me/splits").json()["closed"]
        assert api.get("/api/v1/nfl/splits").json()["closed"]
