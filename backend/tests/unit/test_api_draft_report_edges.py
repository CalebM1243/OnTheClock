"""The draft-report route's error codes and the rounding of what it shows."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api.draft_report import NO_DRAFT, SeasonDraftReport
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.transactions.draft import DraftCard, PickGrade, RoundBest, TeamDraft
from ontheclock.transactions.service import TransactionsNotReadyError

ROUTE = "/api/v1/sleeper/leagues/123/draft-report"


def _grade(no: int, value: float, expected: float) -> PickGrade:
    return PickGrade(
        pick_no=no, slot=no, round=1, team=no, player=str(no), name=f"P{no}",
        position=Position.WR if no == 1 else None, amount=None, keeper=False,
        value=value, expected=expected,
    )  # fmt: skip


def _card() -> DraftCard:
    steal = _grade(1, 50.26, 10.0)  # over 40.26
    bust = _grade(2, 1.0, 13.14)  # over -12.14
    return DraftCard(
        kind="snake",
        teams=2,
        weeks_graded=3,
        picks=(steal, bust),
        curve=((1, 10.04), (2, 13.16)),
        team_drafts=(
            TeamDraft(
                team=1, picks=1, value=50.26, over=40.26, grade="A", rank=1, best=steal, worst=None
            ),
        ),
        steals=(steal,),
        busts=(bust,),
        round_bests=(RoundBest(round=1, best=steal),),
    )


def test_the_report_rounds_what_it_shows() -> None:
    read = datetime(2026, 12, 1, tzinfo=UTC)
    report = SeasonDraftReport.of(_card(), read, {1: "Aces"})
    assert [p.over for p in report.picks] == [40.3, -12.1]
    assert [(c.slot, c.expected) for c in report.curve] == [(1, 10.0), (2, 13.2)]
    assert report.picks[0].position == "WR"
    assert report.picks[1].position is None
    assert report.steals[0].over == 40.3
    assert report.busts[0].over == -12.1
    assert report.team_drafts[0].worst is None
    assert report.team_drafts[0].best is not None
    assert report.round_bests[0].best.name == "P1"
    assert report.team_names == {"1": "Aces"}
    assert report.read_at == read
    assert SeasonDraftReport.of(_card()).team_names == {}


class _Service:
    def __init__(self, exc: Exception | None = None, card: DraftCard | None = None) -> None:
        self.exc = exc
        self.card = card

    async def report(self, league_id: str) -> SimpleNamespace:
        if self.exc is not None:
            raise self.exc
        return SimpleNamespace(team_names={2: "Bees"})

    async def draft(self, league_id: str) -> DraftCard | None:
        return self.card


def _get(service: _Service) -> tuple[int, dict[str, object]]:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as api:
        app.state.transactions = service
        response = api.get(ROUTE)
    return response.status_code, response.json()


@pytest.mark.parametrize(
    ("exc", "status", "detail"),
    [
        (NotFoundError("no such league"), 404, "no such league"),
        (TransactionsNotReadyError("not yet"), 409, "not yet"),
        (UnexpectedPayloadError("junk"), 502, "Unexpected data from Sleeper"),
        (PlatformUnavailableError("down"), 503, "Sleeper is unavailable"),
    ],
)
def test_sleeper_failures_map_to_their_status(exc: Exception, status: int, detail: str) -> None:
    assert _get(_Service(exc)) == (status, {"detail": detail})


def test_no_finished_draft_is_a_conflict_and_a_draft_is_shown() -> None:
    assert _get(_Service()) == (409, {"detail": NO_DRAFT})
    status, body = _get(_Service(card=_card()))
    assert status == 200
    assert body["teamNames"] == {"2": "Bees"}
    assert body["weeksGraded"] == 3
