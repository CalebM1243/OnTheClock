"""Whom the other teams of an ESPN keeper league will probably keep (issue #2279): the
rosters of the waivers read, the costs of the last draft."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.recommend.keepers_espn import NoRulesError, espn_everyone
from ontheclock.rewind.espn import EspnDraft
from ontheclock.transactions.draft import DraftPick
from ontheclock.waivers.espn import EspnWaiverSnapshot
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_transactions import _history
from tests.unit.test_espn_keepers import ROUTE, _body, _index, _Players
from tests.unit.test_keepers_everyone import _rows
from tests.unit.test_waiver_espn import LEAGUE

URL = f"/api/v1/keepers/espn/{LEAGUE}/everyone"
CATCH = [{"statId": 53, "points": 1.0}, {"statId": 4, "points": 6.0}]


def _draft(body: dict[str, Any], *, auction: bool = False) -> EspnDraft:
    """Everyone on a team, drafted last season in the round of his place on it."""
    picks = [
        DraftPick(n, i + 1, t["id"], str(p), 10 + i if auction else None, False)
        for n, (i, t, p) in enumerate(
            (i, t, p) for t in body["teams"] for i, p in enumerate(t["players"])
        )
    ]
    return EspnDraft("2026", tuple(picks), {}, {2: 2, 20: 2}, auction, None, None)


def _read(body: dict[str, Any], *, auction: bool = False, **more: Any) -> Any:
    return espn_everyone(
        EspnWaiverSnapshot.model_validate(body),
        _draft(body, auction=auction),
        more.pop("index", _index(body)),
        {3: "Sunday Scaries"},
        keepers=more.pop("keepers", 2),
        drafted=more.pop("drafted", False),
        name="League",
        **more,
    )


def _ruled(keepers: int | None = 2, each: int | None = 2, drafted: bool = False) -> dict[str, Any]:
    return _body(keepers, each, drafted) | {"scoringItems": CATCH}


def test_teams_names_costs_and_the_named() -> None:
    found = _read(_ruled(), rounds_earlier=1)
    read = found.read
    assert (read.format.scoring, read.format.pass_td, read.format.draft_type) == ("ppr", 6, "snake")
    assert read.cost_season == "2026"
    mine = next(t for t in read.teams if t.mine)
    assert mine.name == "Sunday Scaries"
    assert [c.round for c in mine.candidates] == [1, 1]  # rounds 1 and 2, one earlier
    assert len(mine.named) == 2  # no more than may be kept, before the draft: they are kept
    assert read.teams[1].name.startswith("Team ") or read.teams[0].name.startswith("Team ")
    assert found.unmatched == 0


def test_more_than_may_be_kept_or_a_drafted_league_names_nobody() -> None:
    over = _ruled(each=3)  # team 1 holds three, team 2 one
    assert [bool(t.named) for t in _read(over).read.teams] == [
        len(t["players"]) <= 2 for t in over["teams"]
    ]
    assert all(not t.named for t in _read(_ruled(), drafted=True).read.teams)
    assert all(not t.named for t in _read(_ruled(), drafted=None).read.teams)


def test_an_auction_costs_the_price_and_a_stranger_is_counted() -> None:
    body = _ruled(each=3)
    short = SleeperIndex([])
    found = _read(body, auction=True, index=short)
    assert found.read.format.draft_type == "auction"
    assert found.unmatched == sum(len(t["players"]) for t in body["teams"])
    priced = _read(body, auction=True).read.teams[0].candidates
    assert [c.price for c in priced] == [10, 11, 12]


def test_a_read_without_the_scoring_says_so() -> None:
    body = _body(2, 2)
    body.pop("scoringItems", None)
    with pytest.raises(NoRulesError):
        _read(body)


def _client(fake: FakeSleeperAPI) -> TestClient:
    fake.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/projections/").mock(
        side_effect=lambda request: httpx.Response(200, json=_rows(400))
    )
    settings = Settings(
        environment="test", advice_projections="sleeper", api_requests_per_minute=100_000
    )
    return TestClient(create_app(settings))


def _send(api: TestClient, body: dict[str, Any], *, history: bool = True) -> None:
    assert api.post(ROUTE, content=json.dumps(body)).status_code == 200
    if history:
        drafted = [
            {"pick": n + 1, "round": n + 4, "team": 1, "player": p}
            for n, p in enumerate(body["teams"][0]["players"])
        ]
        url = f"/api/v1/espn/leagues/{LEAGUE}/transactions"
        assert api.post(url, json=_history() | {"draft": drafted}).status_code == 200
    index = SleeperIndex(
        [
            SleeperPlayer(str(9000 + p["id"]), p["fullName"], None, None, espn_id=p["id"])
            for p in body["players"]
            if p["id"] > 0
        ]
    )
    api.app.state.espn_news = _Players(index)  # type: ignore[attr-defined]


def test_the_route_guesses_for_every_team(fake_sleeper: FakeSleeperAPI) -> None:
    body = _ruled(each=3)
    with _client(fake_sleeper) as api:
        assert api.get(URL).status_code == 404  # nothing read yet
        _send(api, body)
        out = api.get(URL)
        assert out.status_code == 200, out.text
        said = out.json()
        assert (said["draftType"], said["maxKeepers"], said["costSeason"]) == ("snake", 2, "2026")
        assert len(said["teams"]) == len(body["teams"])
        assert [t["mine"] for t in said["teams"]].count(True) == 1
        assert all(len(t["keepers"]) <= 2 for t in said["teams"])
        assert any(t["keepers"] for t in said["teams"])


@pytest.mark.parametrize(
    ("body", "history", "status"),
    [
        (_ruled(), False, 404),  # no past draft read
        (_ruled(keepers=0), True, 422),  # not a keeper league
        (_body(2, 2), True, 422),  # no scoring sent
    ],
)
def test_the_route_says_why_not(
    fake_sleeper: FakeSleeperAPI, body: dict[str, Any], history: bool, status: int
) -> None:
    with _client(fake_sleeper) as api:
        _send(api, body, history=history)
        assert api.get(URL).status_code == status
