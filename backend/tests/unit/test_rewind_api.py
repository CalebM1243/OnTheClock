"""Draft rewind on the server: season files, the pack, the worker's time limit, the
routes, and that a rewind read from (fake) Sleeper equals the backtest harness."""

from __future__ import annotations

import asyncio
import io
import json
import time
import zipfile
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock import sealed
from ontheclock.account_data import caller_key
from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL
from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.backtest.rewind import DraftRewind, rewind_seat
from ontheclock.backtest.run import ACTUAL, ADVICE_NO_ODDS, BacktestConfig, SeasonData, run_backtest
from ontheclock.config import Settings
from ontheclock.domain.draft_order import position_of_pick
from ontheclock.domain.enums import DraftType
from ontheclock.main import create_app
from ontheclock.model_upload import UploadRejectedError
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.models import save_model
from ontheclock.rewind import data as rewind_data
from ontheclock.rewind.data import (
    SeasonNotReadyError,
    SeasonSource,
    build_pack,
    ensure_season,
    install_pack,
    leaks,
    load_season,
    rewind_tables,
    week_file,
    zip_pack,
)
from ontheclock.rewind.service import (
    WORKER_NEEDS_BYTES,
    InlineRunner,
    ProcessRunner,
    RewindJob,
    RewindNoMemoryError,
    RewindService,
    RewindTimeoutError,
    _nfl_weeks,
    run_job,
)
from tests import backtest_helpers as h
from tests.conftest import FakeSleeperAPI
from tests.prediction_helpers import follower

DRAFT = "1250000000000000001"
LEAGUE = "1250000000000000777"
USERS = [f"8000000000000{n:02d}" for n in range(1, 7)]
TEAMS = 6
STARTED = 1756252800000  # 2025-08-27, week 35
ROUTE = f"/api/v1/rewind/sleeper/{DRAFT}"
WEEKS_PLAYED = 4


@pytest.fixture(autouse=True)
def _no_seal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sealed, "SEAL_SHARE", 0.0)


def _stat(n: int, points: float, week: int | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {
        "player_id": f"p{n}",
        "stats": {"pts_std": points, "rec": 0.0},
        "player": {"first_name": "Player", "last_name": str(n),
                   "position": h.position(n).value, "team": "KC"},
    }  # fmt: skip
    if week is not None:
        row["week"] = week
    return row


def proj_payload() -> list[dict[str, Any]]:
    """The made-up projections, with the PPR points the leak check reads."""
    return [
        {**row, "stats": {**row["stats"], "pts_ppr": row["stats"]["pts_std"]}}
        for row in h.payload()
    ]


def week_rows(week: int) -> list[dict[str, Any]]:
    return [_stat(n, h.actual(n) / 17 * (1 + 0.5 * ((n * week) % 3 - 1)), week)
            for n in range(1, h.PLAYERS + 1)]  # fmt: skip


def sleeper_draft(fake: FakeSleeperAPI, *, season: str = "2025", started: int = STARTED) -> None:
    order = h.sensible_order(TEAMS, h.ROUNDS)
    r = fake.responses
    r[f"/draft/{DRAFT}"] = {
        "draft_id": DRAFT, "league_id": LEAGUE, "type": "snake", "status": "complete",
        "season": season, "sport": "nfl", "start_time": started,
        "settings": {"teams": TEAMS, "rounds": h.ROUNDS},
        "metadata": {"scoring_type": "ppr", "name": "Made-up league"},
        "draft_order": {u: i + 1 for i, u in enumerate(USERS)},
        "slot_to_roster_id": {str(i + 1): i + 1 for i in range(TEAMS)},
    }  # fmt: skip
    picks = []
    for k, n in enumerate(order[: TEAMS * h.ROUNDS], start=1):
        place = position_of_pick(k, teams=TEAMS, draft_type=DraftType.SNAKE)
        picks.append({
            "draft_id": DRAFT, "pick_no": k, "round": place.round, "draft_slot": place.slot,
            "roster_id": place.slot, "picked_by": USERS[place.slot - 1],
            "player_id": f"p{n}", "is_keeper": None,
            "metadata": {"first_name": "Player", "last_name": str(n),
                         "position": h.position(n).value, "team": "KC"},
        })  # fmt: skip
    r[f"/draft/{DRAFT}/picks"] = picks
    r[f"/league/{LEAGUE}"] = {
        "league_id": LEAGUE, "season": season, "total_rosters": TEAMS,
        "roster_positions": ["QB", "RB", "WR", "TE", "FLEX", "K", "DEF", "BN"],
        "scoring_settings": {"rec": 1.0}, "settings": {"type": 0},
    }  # fmt: skip
    r["/user/caleb_test"] = {"user_id": USERS[1], "username": "caleb_test"}
    r["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 15}
    r[f"/user/{USERS[1]}/drafts/nfl/2025"] = [
        {k: r[f"/draft/{DRAFT}"][k] for k in
         ("draft_id", "league_id", "type", "status", "season", "sport", "start_time",
          "metadata", "settings")},
        {"draft_id": "99", "type": "auction", "status": "complete", "season": "2025",
         "sport": "nfl", "start_time": STARTED},
        {"draft_id": "98", "type": "snake", "status": "drafting", "season": "2025"},
    ]  # fmt: skip
    r[f"/user/{USERS[1]}/drafts/nfl/2026"] = []
    r[f"/user/{USERS[1]}/leagues/nfl/2025"] = [
        {"league_id": LEAGUE, "name": "Made-up league", "season": "2025"}
    ]
    r[f"/user/{USERS[1]}/leagues/nfl/2026"] = []


@pytest.fixture
def stats_api(fake_sleeper: FakeSleeperAPI) -> dict[str, int]:
    """Sleeper's stats host: season projections and stats, and weeks 1 to 17."""
    calls = {"projections": 0, "stats": 0, "week": 0}

    def answer(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/projections/nfl/2025"):
            calls["projections"] += 1
            return httpx.Response(200, json=proj_payload())
        if path == "/stats/nfl/2025":
            calls["stats"] += 1
            return httpx.Response(200, json=h.payload(stats=True))
        if path.startswith("/stats/nfl/2025/"):
            calls["week"] += 1
            return httpx.Response(200, json=week_rows(int(path.rsplit("/", 1)[1])))
        return httpx.Response(404)

    fake_sleeper.router.get(url__startswith=DEFAULT_PROJECTIONS_URL).mock(side_effect=answer)
    return calls


def write_model_folder(folder: Path, *, test_season: str) -> Path:
    """A pick model folder whose training held ``test_season`` out."""
    save_model(follower(2.0), folder / "archetypes.json")
    plan = {"test_season": test_season, "by_hash": False, "test_share": 0.2}
    info = {"split_plan": plan, "max_rounds": 22, "min_teams": 2, "max_teams": 20}
    (folder / "report.json").write_text(json.dumps({"info": info}))
    return folder


def packed(root: Path, season: str = "2025") -> Path:
    folder = root / season / "pack"
    build_pack(h.adp_drafts(), season, folder)
    return folder


def _api(root: Path) -> TestClient:
    return TestClient(
        create_app(Settings(environment="test", api_requests_per_minute=100_000, rewind_dir=root))
    )


def _inline(api: TestClient, root: Path) -> RewindService:
    service = RewindService(api.app.state.sleeper_client, root, InlineRunner())  # type: ignore[attr-defined]
    api.app.state.rewind = service  # type: ignore[attr-defined]
    return service


# ----------------------------------------------------------------------- routes


def test_a_sleeper_rewind_equals_the_backtest_harness(
    fake_sleeper: FakeSleeperAPI, stats_api: dict[str, int], tmp_path: Path
) -> None:
    sleeper_draft(fake_sleeper)
    packed(tmp_path)
    with _api(tmp_path) as api:
        service = _inline(api, tmp_path)
        response = api.get(ROUTE, params={"user": "caleb_test"})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["seat"] == 2
        assert body["strategy"] == ADVICE_NO_ODDS
        assert body["oddsNote"] == "no pick model held out this season on the server"
        assert set(body["totals"]) == {"best", "projected", "wire"}
        assert body["totals"]["wire"]["weeks"] == 17
        assert len(body["picks"]) == h.ROUNDS
        first = body["picks"][0]
        assert {"pickNo", "real", "advised", "agreed", "valueGap"} <= set(first)
        assert stats_api == {"projections": 1, "stats": 1, "week": 17}
        # The same seat through the harness, on the same files.
        corpus = _corpus_of(service)
        data = load_season(tmp_path, "2025")
        config = BacktestConfig(
            runs=300, strategies=(ADVICE_NO_ODDS, ACTUAL), seats_per_draft=TEAMS,
            lineups="wire", bootstrap=0,
        )  # fmt: skip
        report = run_backtest([*h.adp_drafts(), corpus], data, config)
        row = next(r for r in report.seats if r.seat == 2)
        gain = row.points[ADVICE_NO_ODDS] - row.points[ACTUAL]
        assert body["totals"]["wire"]["gain"] == pytest.approx(gain, abs=0.1)
        # Asked again: the answer is kept, nothing is read twice.
        again = api.get(ROUTE, params={"user": "caleb_test"})
        assert again.json() == body
        assert stats_api == {"projections": 1, "stats": 1, "week": 17}
        (owner,) = {key[0] for key in service._cache}
        assert service.count(owner) == 1


def _corpus_of(service: RewindService) -> Any:
    import asyncio

    async def read() -> Any:
        draft, _ = await service._draft(DRAFT, None, 2)
        return draft

    return asyncio.run(read())


def test_the_list_shows_finished_drafts_and_says_which_cannot_be_rewound(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    sleeper_draft(fake_sleeper)
    with _api(tmp_path) as api:
        response = api.get("/api/v1/rewind/sleeper/drafts", params={"user": "caleb_test"})
    assert response.status_code == 200, response.text
    listed = {d["draftId"]: d for d in response.json()}
    assert set(listed) == {DRAFT, "99"}
    assert listed[DRAFT]["problem"] is None
    assert listed[DRAFT]["name"] == "Made-up league"
    assert listed[DRAFT]["teams"] == TEAMS
    assert listed["99"]["problem"] == "Only snake and linear drafts can be rewound."


@pytest.mark.parametrize(
    ("change", "status", "words"),
    [
        ({"season": "2024"}, 422, "2025 and 2026 drafts only"),
        ({"started": 1754438400000}, 422, "held before them"),  # 2025-08-06
    ],
)
def test_unfair_drafts_are_refused_with_the_reason(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, change: dict[str, Any], status: int, words: str
) -> None:
    sleeper_draft(fake_sleeper, **change)
    with _api(tmp_path) as api:
        _inline(api, tmp_path)
        response = api.get(ROUTE, params={"user": "caleb_test"})
    assert response.status_code == status
    assert words in response.json()["detail"]


def test_errors_say_what_went_wrong(
    fake_sleeper: FakeSleeperAPI, stats_api: dict[str, int], tmp_path: Path
) -> None:
    sleeper_draft(fake_sleeper)
    with _api(tmp_path) as api:
        _inline(api, tmp_path)
        assert api.get(ROUTE).status_code == 422  # whose team?
        assert api.get(ROUTE, params={"user": "nobody"}).status_code == 404
        espn = api.get(f"/api/v1/rewind/espn/{DRAFT}", params={"seat": 1})
        assert espn.status_code == 501
        assert api.get("/api/v1/rewind/yahoo/1", params={"seat": 1}).status_code == 422
        # No pack uploaded yet for the season.
        response = api.get(ROUTE, params={"seat": 1})
        assert response.status_code == 409
        assert "aren't set up" in response.json()["detail"]
        fake_sleeper.responses.pop(f"/draft/{DRAFT}")
        assert api.get(ROUTE, params={"seat": 1}).status_code == 404


def test_a_user_without_a_team_in_the_draft_is_told(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    sleeper_draft(fake_sleeper)
    fake_sleeper.responses["/user/stranger"] = {"user_id": "1", "username": "stranger"}
    with _api(tmp_path) as api:
        _inline(api, tmp_path)
        response = api.get(ROUTE, params={"user": "stranger"})
    assert response.status_code == 404
    assert response.json()["detail"] == "That user had no team in this draft."


def test_without_a_rewind_folder_the_routes_say_so(fake_sleeper: FakeSleeperAPI) -> None:
    sleeper_draft(fake_sleeper)
    api = TestClient(create_app(Settings(environment="test", api_requests_per_minute=100_000)))
    with api:
        response = api.get(ROUTE, params={"seat": 1})
    assert response.status_code == 503


def test_deleting_the_account_drops_its_rewinds(tmp_path: Path) -> None:
    service = RewindService(None, tmp_path, InlineRunner())  # type: ignore[arg-type]
    rewind = rewind_seat(h.draft(draft_hash="acc"), 1, _season_with_weeks(tmp_path))
    me, other = caller_key(1), caller_key(2)
    service._cache[(me, ("sleeper", "1", 1))] = ((), rewind)
    service._cache[(other, ("sleeper", "1", 1))] = ((), rewind)
    assert service.count(me) == 1
    assert service.forget(me) == 1
    assert service.count(me) == 0
    assert service.count(other) == 1


def _season_with_weeks(root: Path) -> Any:
    from tests.unit.test_backtest import _weekly, season

    data = season()
    data.weekly = _weekly(3)
    return data


def test_the_account_page_lists_rewinds_among_what_is_kept(tmp_path: Path) -> None:
    app = create_app(Settings(environment="test", rewind_dir=tmp_path))
    assert "draft-rewinds" in app.state.account_data.names


# ----------------------------------------------------------- season files


def _source(calls: list[str]) -> SeasonSource:
    async def projections(season: str) -> Any:
        calls.append("projections")
        return proj_payload()

    async def stats(season: str) -> Any:
        calls.append("stats")
        return h.payload(stats=True)

    async def week(season: str, n: int) -> Any:
        calls.append(f"w{n}")
        return week_rows(n)

    return SeasonSource(projections, stats, week)


async def test_projections_are_saved_once_and_finished_weeks_are_kept(tmp_path: Path) -> None:
    calls: list[str] = []
    clock = [1_000_000.0]
    await ensure_season(tmp_path, "2026", _source(calls), weeks_played=3, finished=False,
                        now=lambda: clock[0])  # fmt: skip
    assert calls == ["projections", "stats", "w1", "w2", "w3"]
    calls.clear()
    await ensure_season(tmp_path, "2026", _source(calls), weeks_played=3, finished=False,
                        now=lambda: clock[0])  # fmt: skip
    assert calls == []
    # A day later, a week more: the season's totals and the latest weeks are read again,
    # the projections never.
    clock[0] = time.time() + 2 * rewind_data.REFRESH_S
    await ensure_season(tmp_path, "2026", _source(calls), weeks_played=4, finished=False,
                        now=lambda: clock[0])  # fmt: skip
    assert calls == ["stats", "w4"]
    calls.clear()
    await ensure_season(tmp_path, "2026", _source(calls), weeks_played=17, finished=True,
                        now=lambda: clock[0])  # fmt: skip
    assert calls == [f"w{n}" for n in range(5, 18)]
    assert week_file(tmp_path, "2026", 17).is_file()


@pytest.mark.parametrize("season", ["2024", "2027", "../x"])
def test_only_rewound_seasons_have_folders(tmp_path: Path, season: str) -> None:
    with pytest.raises(ValueError, match="not a season"):
        week_file(tmp_path, season, 1)


@pytest.mark.parametrize(
    ("state", "season", "expected"),
    [
        ({"season": "2026", "season_type": "regular", "week": 15}, "2025", (17, True)),
        ({"season": "2026", "season_type": "regular", "week": 15}, "2026", (14, False)),
        ({"season": "2026", "season_type": "regular", "week": 1}, "2026", (0, False)),
        ({"season": "2026", "season_type": "pre", "week": 0}, "2026", (0, False)),
        ({"season": "2026", "season_type": "post", "week": 19}, "2026", (17, True)),
        ({"season": "2026", "season_type": "regular", "week": 30}, "2026", (17, False)),
        ({"season": "2025", "season_type": "regular", "week": 3}, "2026", (0, False)),
        (None, "2025", (17, True)),
        ({"season": "2026", "season_type": "regular", "week": "x"}, "2026", (0, False)),
    ],
)
def test_weeks_played_come_from_the_nfl_state(
    state: Any, season: str, expected: tuple[int, bool]
) -> None:
    assert _nfl_weeks(state, season) == expected


async def test_a_season_without_a_week_played_is_not_ready(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    sleeper_draft(fake_sleeper)
    fake_sleeper.responses["/state/nfl"] = {"season": "2025", "season_type": "pre", "week": 0}
    with _api(tmp_path) as api:
        _inline(api, tmp_path)
        response = api.get(ROUTE, params={"seat": 2})
    assert response.status_code == 409
    assert "No week of the 2025 season" in response.json()["detail"]


def test_projections_that_know_the_season_are_refused(tmp_path: Path) -> None:
    good = STAT_ROWS.validate_python(proj_payload())
    stats = STAT_ROWS.validate_python(h.payload(stats=True))
    assert not leaks(good, stats)
    # Revised in season: the projections are the season's own points, the ADP is not.
    knowing = [
        {**row, "stats": {**row["stats"], "pts_ppr": h.actual(int(row["player_id"][1:]))}}
        for row in proj_payload()
    ]
    assert leaks(STAT_ROWS.validate_python(knowing), stats)
    no_adp = [{**row, "stats": {"pts_ppr": 1.0}} for row in proj_payload()]
    assert leaks(STAT_ROWS.validate_python(no_adp), stats)
    # Without PPR points nothing can be compared: not shown preseason, so refused.
    assert leaks(STAT_ROWS.validate_python(h.payload()), stats)
    folder = tmp_path / "2025"
    packed(tmp_path)
    (folder / "projections.json").write_text(json.dumps(knowing))
    (folder / "stats.json").write_text(json.dumps(h.payload(stats=True)))
    with pytest.raises(Exception, match="updated during the season"):
        load_season(tmp_path, "2025")


def test_a_season_without_its_files_is_not_ready(tmp_path: Path) -> None:
    with pytest.raises(SeasonNotReadyError, match="aren't set up"):
        load_season(tmp_path, "2025")
    packed(tmp_path)
    with pytest.raises(SeasonNotReadyError, match="hasn't been read"):
        load_season(tmp_path, "2025")


# --------------------------------------------------------------------- the pack


def test_a_pack_holds_the_seasons_adp_week_by_week_and_a_held_out_model(tmp_path: Path) -> None:
    models = write_model_folder(tmp_path / "models", test_season="2025")
    folder = tmp_path / "pack"
    other = h.adp_drafts(count=32)
    later = [
        d.model_copy(update={"season": "2026", "draft_hash": f"x{d.draft_hash}"}) for d in other
    ]
    names = build_pack([*other, *later], "2025", folder, models)
    assert sorted(names) == ["adp-book.json", "archetypes.json", "report.json"]
    book = json.loads((folder / "adp-book.json").read_text())
    assert book
    assert all(key.startswith("2025") for key in book)
    assert any("@2025-W33" in key for key in book)


def test_a_model_that_trained_on_the_season_is_not_packed(tmp_path: Path) -> None:
    models = write_model_folder(tmp_path / "models", test_season="2026")
    with pytest.raises(ValueError, match="trained on 2025 drafts"):
        build_pack(h.adp_drafts(), "2025", tmp_path / "pack", models)


def test_a_pack_needs_dated_drafts(tmp_path: Path) -> None:
    undated = [d.model_copy(update={"start_week": None}) for d in h.adp_drafts()]
    with pytest.raises(ValueError, match="no 2025 drafts with a start week"):
        build_pack(undated, "2025", tmp_path / "pack")


def test_an_uploaded_pack_is_checked_and_swapped_in(tmp_path: Path) -> None:
    source = packed(tmp_path / "src")
    zipped = zip_pack(source)
    root = tmp_path / "root"
    assert install_pack(root, "2025", io.BytesIO(zipped)) == ["adp-book.json"]
    assert (root / "2025" / "pack" / "adp-book.json").is_file()
    # Again: the new one replaces it, nothing is left over.
    install_pack(root, "2025", io.BytesIO(zipped))
    assert sorted(p.name for p in (root / "2025").iterdir()) == ["pack"]


def _zip(files: dict[str, bytes]) -> io.BytesIO:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        for name, data in files.items():
            bundle.writestr(name, data)
    buffer.seek(0)
    return buffer


@pytest.mark.parametrize(
    ("files", "words"),
    [
        ({"../adp-book.json": b"{}"}, "not a file a pack holds"),
        ({"evil.py": b""}, "not a file a pack holds"),
        ({"report.json": b"{}"}, "no adp-book.json"),
        ({"adp-book.json": b"not json"}, "could not be read"),
        ({"adp-book.json": b'{"2026": {}}'}, "could not be read|other than 2025"),
        ({"adp-book.json": b"{}", "archetypes.json": b"{}"}, "needs both"),
    ],
)
def test_a_bad_pack_is_refused_and_the_old_one_kept(
    tmp_path: Path, files: dict[str, bytes], words: str
) -> None:
    root = tmp_path / "root"
    install_pack(root, "2025", io.BytesIO(zip_pack(packed(tmp_path / "src"))))
    with pytest.raises(UploadRejectedError, match=words):
        install_pack(root, "2025", _zip(files))
    assert (root / "2025" / "pack" / "adp-book.json").is_file()
    assert not [p for p in (root / "2025").iterdir() if p.name != "pack"]


def test_not_a_zip_is_refused(tmp_path: Path) -> None:
    with pytest.raises(UploadRejectedError, match="not a zip"):
        install_pack(tmp_path, "2025", io.BytesIO(b"nope"))


def test_the_operator_uploads_a_pack_with_the_models_token(tmp_path: Path) -> None:
    settings = Settings(
        environment="test",
        rewind_dir=tmp_path / "root",
        models_token=SecretStr("m" * 40),
        api_requests_per_minute=100_000,
    )
    zipped = zip_pack(packed(tmp_path / "src"))
    with TestClient(create_app(settings)) as api:
        url = "/api/v1/admin/rewind/2025"
        headers = {"Content-Type": "application/zip"}
        assert api.post(url, content=zipped, headers=headers).status_code == 401
        auth = {**headers, "Authorization": f"Bearer {'m' * 40}"}
        response = api.post(url, content=zipped, headers=auth)
        assert response.status_code == 200, response.text
        assert response.json() == {"season": "2025", "files": ["adp-book.json"]}
        assert (
            api.post("/api/v1/admin/rewind/2024", content=zipped, headers=auth).status_code == 422
        )
        plain = {"Authorization": auth["Authorization"], "Content-Type": "text/plain"}
        assert api.post(url, content=zipped, headers=plain).status_code == 415


def test_a_pack_over_the_general_body_ceiling_reaches_the_upload_route(tmp_path: Path) -> None:
    """Packs run past the 2 MB ceiling on request bodies (api/body_limit.py): the
    rewind upload has its own, larger allowance and reads the body itself."""
    from ontheclock.api.body_limit import DEFAULT_LIMIT

    settings = Settings(
        environment="test",
        rewind_dir=tmp_path / "root",
        models_token=SecretStr("m" * 40),
        api_requests_per_minute=100_000,
    )
    big = b"x" * (DEFAULT_LIMIT + 1_000_000)
    auth = {"Content-Type": "application/zip", "Authorization": f"Bearer {'m' * 40}"}
    with TestClient(create_app(settings)) as api:
        response = api.post("/api/v1/admin/rewind/2025", content=big, headers=auth)
    # The route itself answers (not a zip), not the ceiling's 413.
    assert response.status_code == 422, response.text
    assert "zip" in response.json()["detail"]


# ----------------------------------------------------------- the worker process


def _slow(job: RewindJob) -> str:
    time.sleep(30)
    return ""


def _quick(job: RewindJob) -> str:
    return job.season


async def test_a_rewind_past_its_time_ends_the_worker_and_the_next_one_runs() -> None:
    runner = ProcessRunner(_slow, available=lambda: None)
    job = RewindJob("/nowhere", "2025", "{}", 1)
    runner._warm.add("2025")  # no first-read allowance: the plain limit applies
    started = time.monotonic()
    with pytest.raises(RewindTimeoutError):
        await runner.run(job, 1.0)
    assert time.monotonic() - started < 15
    assert runner._pool is None
    runner._work = _quick
    assert await runner.run(job, 20.0) == "2025"
    runner.close()


async def test_an_idle_worker_is_stopped_and_the_next_job_starts_a_new_one() -> None:
    runner = ProcessRunner(_quick, idle_stop_s=0.5, check_s=0.05, available=lambda: None)
    job = RewindJob("/nowhere", "2025", "{}", 1)
    assert await runner.run(job, 20.0) == "2025"
    first = runner._pool
    assert first is not None
    assert runner._warm == {"2025"}
    await asyncio.sleep(0.2)
    assert runner._pool is first  # not idle long enough yet
    await asyncio.sleep(1.0)
    assert runner._pool is None
    assert runner._warm == set()  # the next worker reads the season afresh
    assert await runner.run(job, 20.0) == "2025"
    assert runner._pool is not None
    assert runner._pool is not first
    runner.close()
    assert runner._pool is None
    assert runner._idle is None


async def test_a_job_starting_cancels_the_idle_stop() -> None:
    runner = ProcessRunner(_quick, idle_stop_s=0.6, check_s=0.05, available=lambda: None)
    job = RewindJob("/nowhere", "2025", "{}", 1)
    await runner.run(job, 20.0)
    first = runner._pool
    await asyncio.sleep(0.4)
    await runner.run(job, 20.0)  # resets the idle clock
    await asyncio.sleep(0.4)
    assert runner._pool is first
    await asyncio.sleep(0.6)
    assert runner._pool is None
    runner.close()


async def test_a_live_draft_starting_stops_an_idle_worker_at_once() -> None:
    live = [False]
    runner = ProcessRunner(
        _quick, idle_stop_s=600, check_s=0.05, busy=lambda: live[0], available=lambda: None
    )
    await runner.run(RewindJob("/nowhere", "2025", "{}", 1), 20.0)
    await asyncio.sleep(0.2)
    assert runner._pool is not None  # idle, but no draft and not idle long
    live[0] = True
    await asyncio.sleep(0.3)
    assert runner._pool is None
    runner.close()


async def test_the_worker_isnt_started_short_of_memory() -> None:
    free = [WORKER_NEEDS_BYTES - 1]
    runner = ProcessRunner(_quick, available=lambda: free[0])
    job = RewindJob("/nowhere", "2025", "{}", 1)
    with pytest.raises(RewindNoMemoryError, match="short of memory"):
        await runner.run(job, 20.0)
    assert runner._pool is None
    free[0] = WORKER_NEEDS_BYTES
    assert await runner.run(job, 20.0) == "2025"
    free[0] = 0  # a running worker is kept: the check is for starting one
    assert await runner.run(job, 20.0) == "2025"
    runner.close()


def test_free_memory_is_the_smaller_of_the_machine_and_the_container(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ontheclock.rewind import service

    (tmp_path / "memory.max").write_text("536870912\n")
    (tmp_path / "memory.current").write_text("400000000\n")
    assert service._cgroup_free(tmp_path) == 536870912 - 400000000
    (tmp_path / "memory.max").write_text("max\n")
    assert service._cgroup_free(tmp_path) is None
    assert service._cgroup_free(tmp_path / "missing") is None
    monkeypatch.setattr(service, "free_bytes", lambda: 900)
    monkeypatch.setattr(service, "_cgroup_free", lambda: 500)
    assert service.available_bytes() == 500
    monkeypatch.setattr(service, "_cgroup_free", lambda: None)
    assert service.available_bytes() == 900
    monkeypatch.setattr(service, "free_bytes", lambda: None)
    assert service.available_bytes() is None


def test_short_of_memory_answers_503(tmp_path: Path) -> None:
    from ontheclock.api.rewind import _platform_error

    answer = _platform_error(RewindNoMemoryError("The server is short of memory right now"))
    assert answer.status_code == 503


def test_only_the_tables_a_rewind_can_be_given_are_kept() -> None:
    weeks = [f"2025-W{n:02d}" for n in (20, 30, 32, 33, 35, 36, 37, 40)]
    full = {
        f"{base}@{week}": {"base": base, "week": week}
        for base in ("2025/ppr", "2025")
        for week in weeks
    }
    full |= {"2025/ppr": {}, "2025": {}, "2025/half@2025-W30": {}}
    kept = rewind_tables(full, "2025")
    assert set(kept) == {
        "2025/ppr",
        "2025",
        # before W34 and W35: W33; before W36: W35; before W37: W36. Not W37 or later.
        "2025/ppr@2025-W33",
        "2025/ppr@2025-W35",
        "2025/ppr@2025-W36",
        "2025@2025-W33",
        "2025@2025-W35",
        "2025@2025-W36",
        "2025/half@2025-W30",  # its latest before every week of the window
    }
    # Every draft of the window gets the same table from the kept ones.
    whole, pruned = AdpBook(full), AdpBook(kept)  # type: ignore[arg-type]
    for bucket in ("ppr", "half", "std"):
        for n in range(34, 38):
            week = f"2025-W{n}"
            assert pruned.lookup("2025", bucket, week) == whole.lookup("2025", bucket, week)


def test_the_worker_keeps_one_season_at_a_time(tmp_path: Path) -> None:
    from ontheclock.rewind import service

    _write_season(tmp_path)
    draft = h.draft(draft_hash="one", teams=TEAMS)
    service._LOADED.clear()
    service._LOADED["2026"] = ((), cast("SeasonData", None))
    run_job(RewindJob(str(tmp_path), "2025", draft.model_dump_json(), 3))
    assert list(service._LOADED) == ["2025"]
    service._LOADED.clear()


def test_the_worker_job_gives_the_same_rewind_as_a_direct_call(tmp_path: Path) -> None:
    _write_season(tmp_path)
    draft = h.draft(draft_hash="job", teams=TEAMS)
    raw = run_job(RewindJob(str(tmp_path), "2025", draft.model_dump_json(), 3))
    from ontheclock.rewind.service import rewind_config

    direct = rewind_seat(draft, 3, load_season(tmp_path, "2025"), rewind_config())
    assert DraftRewind.model_validate_json(raw) == direct


def _write_season(root: Path) -> None:
    folder = root / "2025"
    packed(root)
    (folder / "projections.json").write_text(json.dumps(proj_payload()))
    (folder / "stats.json").write_text(json.dumps(h.payload(stats=True)))
    for week in range(1, WEEKS_PLAYED + 1):
        path = week_file(root, "2025", week)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(week_rows(week)))


# ------------------------------------------------------------- the commands


def test_the_pack_command_builds_a_pack_from_the_corpus(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from ontheclock import cli
    from ontheclock.prediction.corpus import write_drafts

    corpus = tmp_path / "corpus"
    write_drafts(corpus, h.adp_drafts())
    models = write_model_folder(tmp_path / "models", test_season="2025")
    out = tmp_path / "pack"
    args = ["backtest", "rewind-pack", "--corpus", str(corpus), "--season", "2025"]
    assert cli.main([*args, "--models", str(models), "--out", str(out)]) == 0
    assert "adp-book.json, archetypes.json, report.json" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="not empty"):
        cli.main([*args, "--out", str(out)])
    bad = write_model_folder(tmp_path / "bad", test_season="2026")
    with pytest.raises(SystemExit, match="trained on 2025"):
        cli.main([*args, "--models", str(bad), "--out", str(tmp_path / "pack2")])


def test_the_push_command_uploads_the_pack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import respx

    from ontheclock import cli

    folder = packed(tmp_path)
    monkeypatch.setenv("ONTHECLOCK_MODELS_TOKEN", "t" * 40)
    base = ["admin", "models", "rewind", str(folder), "--server", "https://otc.example"]
    with respx.mock() as router:
        route = router.post("https://otc.example/api/v1/admin/rewind/2025").mock(
            return_value=httpx.Response(200, json={"season": "2025", "files": ["adp-book.json"]})
        )
        assert cli.main([*base, "--season", "2025"]) == 0
        assert route.calls.last.request.headers["Authorization"] == f"Bearer {'t' * 40}"
        assert zipfile.ZipFile(io.BytesIO(route.calls.last.request.content)).namelist() == [
            "adp-book.json"
        ]
        route.mock(return_value=httpx.Response(404))
        assert cli.main([*base, "--season", "2025"]) == 1
        route.mock(return_value=httpx.Response(422, text="bad pack"))
        assert cli.main([*base, "--season", "2025"]) == 1
        route.mock(side_effect=httpx.ConnectError("down"))
        assert cli.main([*base, "--season", "2025"]) == 1
    assert "rewind routes" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="--season"):
        cli.main(base)
    with pytest.raises(SystemExit, match="must be one of"):
        cli.main([*base, "--season", "2024"])


async def test_no_rewind_starts_while_a_live_draft_is_under_way(tmp_path: Path) -> None:
    from ontheclock.rewind.service import RewindBusyError

    live = [1]
    ran: list[RewindJob] = []

    def work(job: RewindJob) -> str:
        ran.append(job)
        return ""

    service = RewindService(None, tmp_path, InlineRunner(work), live_drafts=lambda: live[0])  # type: ignore[arg-type]
    with pytest.raises(RewindBusyError, match="live draft is under way"):
        await service._run(RewindJob(str(tmp_path), "2025", "{}", 1))
    assert ran == []


def test_the_server_counts_its_live_drafts_for_the_rewinds() -> None:
    from types import SimpleNamespace

    from ontheclock.api.rewind import drafts_under_way

    class Channels:
        def __init__(self, n: int) -> None:
            self.n = n

        def drafts_under_way(self) -> int:
            return self.n

    app = SimpleNamespace(state=SimpleNamespace(live_channels=Channels(2), espn_channels=None))
    assert drafts_under_way(app) == 2  # type: ignore[arg-type]
