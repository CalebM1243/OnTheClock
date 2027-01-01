"""Whom each leaguemate took first, season by season: in the report for every platform,
and never in ESPN's saved copy."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from ontheclock.api import scouting as scouting_api
from ontheclock.domain.enums import DraftType, Position
from ontheclock.league_copies import Copy, Kind, keep_copy
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.scouting.firsts import MAX_FIRST_SEASONS, first_picks
from ontheclock.scouting.report import Leaguemate, build_report
from tests.conftest import FakeSleeperAPI
from tests.unit.test_scouting import corpus_draft
from tests.unit.test_scouting_espn import LEAGUE, PATH, api, models_dir, snapshot

__all__ = ["models_dir"]

MANAGERS = {1: "a", 2: "b", 3: "c", 4: "d"}


def named(draft: CorpusDraft) -> CorpusDraft:
    picks = tuple(p.model_copy(update={"name": f"Man {p.player_id}"}) for p in draft.picks)
    return draft.model_copy(update={"picks": picks})


def auction(draft: CorpusDraft) -> CorpusDraft:
    """The same board as an auction: the later a player went up, the dearer he was."""
    picks = tuple(p.model_copy(update={"amount": p.pick_no}) for p in draft.picks)
    return draft.model_copy(update={"picks": picks, "draft_type": DraftType.AUCTION})


def test_the_first_three_picks_of_each_season_newest_first() -> None:
    drafts = [named(corpus_draft(s, MANAGERS)) for s in ("2024", "2025")]
    mine = first_picks(drafts, ())["a"]
    assert [(p.season, p.pick_no, p.round) for p in mine] == [
        ("2025", 1, 1),
        ("2025", 8, 2),
        ("2025", 9, 3),
        ("2024", 1, 1),
        ("2024", 8, 2),
        ("2024", 9, 3),
    ]
    assert mine[0].name == "Man 2025-1"
    assert mine[0].position is Position.RB
    assert mine[0].price is None


def test_an_auction_shows_the_dearest_three_with_their_price() -> None:
    mine = first_picks([auction(named(corpus_draft("2025", MANAGERS)))], ())["a"]
    assert [p.price for p in mine] == sorted((p.price for p in mine), reverse=True)  # type: ignore[type-var]
    assert len(mine) == 3
    assert mine[0].price == mine[0].pick_no


def test_no_more_than_five_seasons() -> None:
    drafts = [named(corpus_draft(str(s), MANAGERS)) for s in range(2018, 2026)]
    seasons = {p.season for p in first_picks(drafts, ())["a"]}
    assert len(seasons) == MAX_FIRST_SEASONS
    assert min(seasons) == "2021"


def test_opted_out_people_new_owners_kept_players_and_nameless_picks() -> None:
    old = named(corpus_draft("2024", {**MANAGERS, 3: "gone"}))
    new = named(corpus_draft("2025", MANAGERS, kept={1: 1}))
    found = first_picks([old, new], {"b"})
    assert "b" not in found
    assert {p.season for p in found["c"]} == {"2025"}  # the team changed hands
    assert found["a"][0].pick_no == 8  # the kept first pick isn't one they made
    assert first_picks([corpus_draft("2025", MANAGERS)], ()) == {}  # no names


@pytest.mark.parametrize("platform", ["sleeper", "yahoo", "espn"])
def test_every_platforms_report_carries_them(platform: str) -> None:
    mates = [Leaguemate("1", "a", "Alphas"), Leaguemate("2", "nobody", "New Folk")]
    report = build_report(platform, mates, [named(corpus_draft("2025", MANAGERS))], None)
    by_name = {m.team_name: m for m in report.leaguemates}
    assert [p.pick_no for p in by_name["Alphas"].past_firsts] == [1, 8, 9]
    assert by_name["New Folk"].past_firsts == ()


def test_espns_saved_copy_has_no_player_in_it_and_says_so_after_a_restart(
    fake_sleeper: FakeSleeperAPI,
    models_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    saved: list[bytes] = []
    real = keep_copy

    async def keep(*args: Any) -> None:
        saved.append(args[3])
        await real(*args)

    monkeypatch.setattr(scouting_api, "keep_copy", keep)
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as client:
        body = client.post(PATH, json=snapshot("2025")).json()
        assert client.get(PATH).json() == body
    taken = [p for mate in body["leaguemates"] for p in mate["pastFirsts"]]
    assert taken
    text = saved[0].decode()
    assert "pastFirsts" not in text
    assert not any(p["name"] in text for p in taken)
    with api(fake_sleeper, tmp_path, models_dir=models_dir) as restarted:
        copy = Copy(Kind.SCOUTING, LEAGUE, datetime.now(UTC), saved[0])
        asyncio.run(scouting_api.restore_scouting(restarted.app, "account:1", copy, 0.0))()  # type: ignore[arg-type]
        report = restarted.app.state.espn_scouting.get("account:1", LEAGUE)  # type: ignore[attr-defined]
    assert all(mate.past_firsts == () for mate in report.leaguemates)
    assert scouting_api.FIRSTS_GONE in report.notes
    assert json.loads(text)["leaguemates"]
