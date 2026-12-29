"""``GET /api/v1/depth-changes`` (issue #2707)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient

from ontheclock.api.depth_changes import SHOWN, answer
from ontheclock.config import Settings
from ontheclock.depth_changes import Change, DepthChanges, Spot
from ontheclock.main import create_app

TODAY = date(2027, 8, 20)


def _row(day: str, *, club: str = "KC", name: str = "Ann Back", after: int | None = 1) -> Change:
    return Change("1", name, "RB", club, None, 3, after, day)


def test_newest_first_within_the_days_asked_for() -> None:
    rows = [_row("2027-07-21"), _row("2027-08-01"), _row("2027-08-19")]
    assert [c.day for c in answer(rows, 30, TODAY)] == ["2027-08-19", "2027-08-01"]
    assert [c.day for c in answer(rows, 1, TODAY)] == []
    assert len(answer(rows, 60, TODAY)) == 3


def test_one_days_rows_are_by_club_and_place() -> None:
    day = "2027-08-19"
    rows = [
        _row(day, club="NYJ", name="C"),
        _row(day, name="B", after=None),
        _row(day, name="A", after=2),
    ]
    assert [c.name for c in answer(rows, 30, TODAY)] == ["A", "B", "C"]


def test_no_more_than_the_most_shown_and_the_newest_are_kept() -> None:
    rows = [_row("2027-08-10")] * SHOWN + [_row("2027-08-19")]
    out = answer(rows, 30, TODAY)
    assert len(out) == SHOWN
    assert out[0].day == "2027-08-19"


def _app() -> TestClient:
    return TestClient(create_app(Settings(environment="test", api_requests_per_minute=1000)))


def test_the_route_says_since_when_and_what_moved() -> None:
    today = datetime.now(UTC).date()
    held = DepthChanges()
    held.look({"1": Spot("Ann Back", "RB", "KC", 3)}, today - timedelta(days=3))
    held.look({"1": Spot("Ann Back", "RB", "KC", 1)}, today - timedelta(days=2))
    held.look({"1": Spot("Ann Back", "RB", "KC", 1)}, today - timedelta(days=1))
    with _app() as api:
        api.app.state.depth_changes = held  # type: ignore[attr-defined]
        body = api.get("/api/v1/depth-changes").json()
        refused = api.get("/api/v1/depth-changes", params={"days": 61})
    assert body["since"] == (today - timedelta(days=3)).isoformat()
    (row,) = body["changes"]
    assert (row["before"], row["after"], row["day"]) == (
        3,
        1,
        (today - timedelta(days=2)).isoformat(),
    )
    assert refused.status_code == 422


def test_before_anything_is_kept() -> None:
    with _app() as api:
        api.app.state.depth_changes = None  # type: ignore[attr-defined]
        assert api.get("/api/v1/depth-changes").json() == {"since": None, "changes": []}
