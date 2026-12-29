from __future__ import annotations

import copy
import json
import logging
import re
import time
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Protocol

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from ontheclock.accounts import AccountStore
from ontheclock.adapters.ratelimit import SHARED_BURST
from ontheclock.adapters.sleeper import PollingConfig
from ontheclock.api.security import ClientRateLimit
from ontheclock.config import Settings
from ontheclock.domain.enums import Platform
from ontheclock.main import create_app
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.live import AvailabilityReport
from ontheclock.prediction.models import save_model
from ontheclock.privacy import ExclusionList
from ontheclock.research.store import ResearchStore
from ontheclock.sessions import DraftSession
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import findings as findings_module
from ontheclock.sessions.advice import AdviceBusyError
from ontheclock.sessions.history import EspnHistory, PlatformHistory, SleeperHistory
from tests.conftest import FakeSleeperAPI, load_sleeper
from tests.prediction_helpers import (
    add_adp_season,
    follower,
    make_table,
    write_sleeper_models,
)
from tests.research_helpers import keep_findings, made_up_finding


@pytest.fixture
def api(fake_sleeper: FakeSleeperAPI) -> Iterator[TestClient]:
    app = create_app(Settings(environment="test"))
    with TestClient(app) as client:
        yield client


def test_healthz(api: TestClient) -> None:
    response = api.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["environment"] == "test"
    assert response.json()["commit"] == "unknown"
    assert response.json()["models"] == "missing"
    assert response.json()["liveDrafts"] == 0  # nobody is following a draft
    assert response.json()["liveNews"] == "off"  # paid news checks are off by default


STATUS = "s" * 40


@pytest.mark.parametrize(
    ("sent", "details"),
    [
        (None, False),
        ("Bearer " + "x" * 40, False),
        ("Basic " + STATUS, False),
        ("Bearer " + STATUS, True),
        ("Bearer " + "a" * 40, True),  # the admin token
        ("Bearer " + "m" * 40, True),  # the models token
    ],
)
def test_with_a_status_token_healthz_shows_details_only_to_it(
    fake_sleeper: FakeSleeperAPI, sent: str | None, details: bool
) -> None:
    """Issue #225: the drafts under way, health and alerts are not for everyone."""
    settings = Settings(
        environment="test",
        status_token=STATUS,  # type: ignore[arg-type]
        admin_token="a" * 40,  # type: ignore[arg-type]
        models_token="m" * 40,  # type: ignore[arg-type]
    )
    with TestClient(create_app(settings)) as api:
        answer = api.get("/healthz", headers={} if sent is None else {"Authorization": sent})
    assert answer.status_code == 200  # Railway's own probe still sees a healthy server
    if details:
        assert answer.json()["liveDrafts"] == 0
        assert "commit" in answer.json()
    else:
        assert answer.json() == {"status": "ok"}


def test_a_short_status_token_is_refused_in_production() -> None:
    settings = Settings(environment="production", status_token="short")  # type: ignore[arg-type]
    assert "ONTHECLOCK_STATUS_TOKEN" in (settings.api_token_problem or "")


def test_the_status_token_may_not_be_the_api_token_in_production() -> None:
    # It lives in a GitHub secret: the API key there would grant the whole API.
    key = "k" * 40
    same = Settings(environment="production", api_token=key, status_token=key)  # type: ignore[arg-type]
    assert same.api_token_problem == (
        "ONTHECLOCK_STATUS_TOKEN must not be the same as ONTHECLOCK_API_TOKEN"
    )
    other = Settings(environment="production", api_token=key, status_token="s" * 40)  # type: ignore[arg-type]
    assert other.api_token_problem is None


def test_healthz_says_which_commit_answers_and_whether_it_has_models(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    # What the deploy checks after every upload (deploy/ci-deploy.sh).
    commit = "ab" * 32
    half = tmp_path / "half"
    half.mkdir()
    (half / "adp.json").write_text("{}")
    full = tmp_path / "full"
    full.mkdir()
    for name in ("archetypes.json", "adp.json"):
        (full / name).write_text("{}")
    # Files that are not models: a deployed server reads them at startup and says so.
    for folder, expected in ((None, "missing"), (half, "missing"), (full, "unreadable")):
        settings = Settings(environment="test", deployed_commit=commit, models_dir=folder)
        with TestClient(create_app(settings)) as client:
            body = client.get("/healthz").json()
        assert body["commit"] == commit
        assert body["models"] == expected
        assert str(tmp_path) not in json.dumps(body)  # no path is shown


def test_healthz_says_whether_past_drafts_are_used(tmp_path: Path) -> None:
    # No exclusion list: nobody's past drafts are read. The image sets one by default.
    cases: tuple[tuple[dict[str, object], str], ...] = (
        ({}, "off"),
        ({"profile_exclusions_file": tmp_path / "list"}, "on"),
        ({"profile_exclusions_file": tmp_path / "list", "history_seasons": 0}, "off"),
    )
    for extra, expected in cases:
        settings = Settings(environment="test", **extra)  # type: ignore[arg-type]
        with TestClient(create_app(settings)) as client:
            assert client.get("/healthz").json()["history"] == expected
    assert not (tmp_path / "list").exists()  # looking makes no file


def test_a_deployed_server_reads_its_models_at_startup(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    # Models and code are deployed separately: a deployed server must show in /healthz
    # that this code can read the models it found, before any prediction asks.
    commit = "cd" * 32
    with TestClient(
        create_app(Settings(environment="test", deployed_commit=commit, models_dir=models_dir))
    ) as client:
        assert client.get("/healthz").json()["models"] == "present"
        store_loaded = client.app.state.models_status  # type: ignore[attr-defined]
    assert store_loaded == "present"
    for name, text in (
        ("archetypes.json", "[]"),  # valid JSON, wrong shape: AttributeError inside
        ("archetypes.json", '"x"'),
        ("archetypes.json", "5"),
        ("archetypes.json", '{"not": "a model"}'),
        ("adp.json", "garbage"),
    ):
        (models_dir / name).write_text(text)
        with TestClient(
            create_app(Settings(environment="test", deployed_commit=commit, models_dir=models_dir))
        ) as client:
            assert client.get("/healthz").json()["models"] == "unreadable", name
    with TestClient(
        create_app(
            Settings(environment="test", deployed_commit=commit, models_dir=models_dir / "no")
        )
    ) as client:
        assert client.get("/healthz").json()["models"] == "missing"


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        ("6EB7E0E", "6eb7e0e"),
        (" " + "0123456789abcdef" * 4 + "\n", "0123456789abcdef" * 4),
        ("", None),
        ("main", None),
        ("abc", None),
        ("<script>", None),
        ("a" * 65, None),
    ],
)
def test_only_a_commit_id_is_kept_as_the_deployed_commit(given: str, kept: str | None) -> None:
    assert Settings(environment="test", deployed_commit=given).deployed_commit == kept


def test_the_server_does_not_log_every_outgoing_url(
    fake_sleeper: FakeSleeperAPI, caplog: pytest.LogCaptureFixture
) -> None:
    """httpx writes one INFO line per request with the full URL. On the server that is
    a line per poll, and some URLs name an account."""
    fake_sleeper.load_scenario("league_snake_3rr")
    noisy = ("httpx", "httpcore", "httpx2", "httpcore2")
    for name in noisy:
        caplog.set_level(logging.NOTSET, logger=name)  # put back when the test ends
    app = create_app(Settings(environment="test"))
    with caplog.at_level(logging.INFO), TestClient(app) as c:
        for name in noisy:
            assert logging.getLogger(name).level >= logging.WARNING
        assert c.get(CONTEXT).status_code == 200
    assert fake_sleeper.calls
    assert "HTTP Request" not in caplog.text
    assert "1180000000000000101" not in caplog.text


def test_draft_context(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    response = api.get("/api/v1/sleeper/drafts/1180000000000000101/context")
    assert response.status_code == 200
    body = response.json()
    assert body["settings"]["draftType"] == "snake"
    assert body["leagueKind"] == "keeper"
    assert len(body["managers"]) == 12


def test_draft_picks(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_auction")
    response = api.get("/api/v1/sleeper/drafts/1180000000000000303/picks")
    assert response.status_code == 200
    picks = response.json()
    assert len(picks) == 12
    assert picks[0]["auctionAmount"] == 62
    assert picks[0]["player"]["playerKey"] == "sleeper:5000"


def test_league_draft(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    response = api.get("/api/v1/sleeper/leagues/1180000000000000001/draft")
    assert response.status_code == 200
    assert response.json()["draftId"] == "1180000000000000101"


@pytest.mark.parametrize(
    ("failures", "payload", "status"),
    [
        ([], None, 404),  # unknown draft
        ([503, 503, 503], None, 503),  # Sleeper down
        ([], {"draft_id": "42"}, 502),  # Sleeper changed its API
    ],
)
def test_errors_map_to_http(
    api: TestClient,
    fake_sleeper: FakeSleeperAPI,
    failures: list[int],
    payload: object,
    status: int,
) -> None:
    fake_sleeper.failures.extend(failures)
    if payload is not None:
        fake_sleeper.responses["/draft/42"] = payload
    assert api.get("/api/v1/sleeper/drafts/42/context").status_code == status


def test_a_pick_that_does_not_fit_the_draft_is_a_502_not_a_crash(
    api: TestClient, fake_sleeper: FakeSleeperAPI
) -> None:
    fake_sleeper.load_scenario("mock_linear")
    draft_id = "1180000000000000202"
    picks = copy.deepcopy(load_sleeper("mock_linear", "picks"))
    picks[2]["pick_no"] = 4000  # far past the last pick
    fake_sleeper.responses[f"/draft/{draft_id}/picks"] = picks
    response = api.get(f"/api/v1/sleeper/drafts/{draft_id}/picks")
    assert response.status_code == 502
    assert "pick 4000 does not fit draft" in response.json()["detail"]


def test_league_without_drafts_is_a_404(api: TestClient, fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.responses["/league/77/drafts"] = []
    assert api.get("/api/v1/sleeper/leagues/77/draft").status_code == 404


# ----------------------------------------------------------------------- id checks


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/sleeper/drafts/x/context",
        "/api/v1/sleeper/drafts/12%3Fy/picks",  # an encoded "?" would change the query
        "/api/v1/sleeper/drafts/..%2F..%2Fuser%2F1/context",
        "/api/v1/sleeper/drafts/12%2Fpicks/context",
        "/api/v1/sleeper/drafts/-1/picks",
        "/api/v1/sleeper/drafts/" + "1" * 26 + "/context",
        "/api/v1/sleeper/leagues/12%20/draft",
        "/api/v1/sleeper/leagues/abc/draft",
    ],
)
def test_ids_that_are_not_numbers_never_reach_sleeper(
    api: TestClient, fake_sleeper: FakeSleeperAPI, path: str
) -> None:
    response = api.get(path)
    assert response.status_code in (404, 422)  # 404 when the path no longer matches a route
    assert fake_sleeper.calls == []


# --------------------------------------------------------------------------- token


def make_api(**settings: object) -> TestClient:
    return TestClient(create_app(Settings(environment="test", **settings)))  # type: ignore[arg-type]


CONTEXT = "/api/v1/sleeper/drafts/1180000000000000101/context"


@pytest.mark.parametrize(
    ("header", "status"),
    [
        (None, 401),
        ("Bearer wrong", 401),
        ("Bearer ", 401),
        ("Bearer s3cret-token-extra", 401),
        ("Basic s3cret-token", 401),
        ("s3cret-token", 401),
        ("Bearer s3cret-token", 200),
        ("bearer s3cret-token", 200),  # the scheme name is case-insensitive
    ],
)
def test_token_is_required_when_one_is_set(
    fake_sleeper: FakeSleeperAPI, header: str | None, status: int
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    headers = {} if header is None else {"Authorization": header}
    with make_api(api_token="s3cret-token") as client:
        response = client.get(CONTEXT, headers=headers)
        assert response.status_code == status
        if status == 401:
            assert response.headers["WWW-Authenticate"] == "Bearer"
            assert "s3cret" not in response.text
            assert fake_sleeper.calls == []  # refused before any work
        assert client.get("/healthz").status_code == 200  # the probe needs no token


def test_non_ascii_token_guess_is_refused_not_an_error(fake_sleeper: FakeSleeperAPI) -> None:
    with make_api(api_token="s3cret-token") as client:
        response = client.get(CONTEXT, headers={b"Authorization": b"Bearer caf\xe9"})
        assert response.status_code == 401


def test_production_without_a_token_is_closed(
    fake_sleeper: FakeSleeperAPI, caplog: pytest.LogCaptureFixture
) -> None:
    """A fresh deploy must not be an open proxy to Sleeper."""
    fake_sleeper.load_scenario("league_snake_3rr")
    with caplog.at_level("WARNING"):
        app = create_app(Settings(environment="production", api_token=None))
    assert any("ONTHECLOCK_API_TOKEN is set" in r.message for r in caplog.records)
    with TestClient(app) as client:
        response = client.get(CONTEXT)
        assert response.status_code == 503
        assert "ONTHECLOCK_API_TOKEN" in response.json()["detail"]
        assert client.get(CONTEXT, headers={"Authorization": "Bearer x"}).status_code == 503
        assert fake_sleeper.calls == []
        assert client.get("/healthz").status_code == 200  # the deploy's health check passes


LONG_TOKEN = "made-up-test-token-0123456789-abcdefghij"


def test_production_with_a_token_works(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    app = create_app(Settings(environment="production", api_token=LONG_TOKEN))  # type: ignore[arg-type]
    with TestClient(app) as client:
        assert client.get(CONTEXT).status_code == 401
        ok = client.get(CONTEXT, headers={"Authorization": f"Bearer {LONG_TOKEN}"})
        assert ok.status_code == 200


@pytest.mark.parametrize("blank", ["", "   ", "\t\n"])
@pytest.mark.parametrize("header", [None, "Bearer", "Bearer ", "Bearer    ", "bearer"])
def test_a_blank_token_is_no_token_so_production_stays_closed(
    fake_sleeper: FakeSleeperAPI,
    monkeypatch: pytest.MonkeyPatch,
    blank: str,
    header: str | None,
) -> None:
    """A variable left empty in the host's settings page must not open the API to
    anyone who sends an empty ``Authorization: Bearer``."""
    fake_sleeper.load_scenario("league_snake_3rr")
    monkeypatch.setenv("ONTHECLOCK_API_TOKEN", blank)
    monkeypatch.setenv("ONTHECLOCK_ENVIRONMENT", "production")
    settings = Settings()  # read from the environment, as a deploy does
    assert settings.api_token is None
    with TestClient(create_app(settings)) as client:
        headers = {} if header is None else {"Authorization": header}
        assert client.get(CONTEXT, headers=headers).status_code == 503
        assert fake_sleeper.calls == []


def test_a_blank_token_given_directly_is_no_token_either() -> None:
    assert Settings(environment="test", api_token="").api_token is None  # type: ignore[arg-type]
    assert Settings(environment="test", api_token=SecretStr("  ")).api_token is None
    kept = Settings(environment="test", api_token="  padded-token  ").api_token  # type: ignore[arg-type]
    assert kept is not None
    assert kept.get_secret_value() == "padded-token"


def test_an_empty_bearer_never_matches_even_if_an_empty_token_got_in(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    """Second lock on the same door: the check itself refuses an empty token."""
    with make_api(api_token="s3cret-token") as client:
        client.app.state.settings = Settings.model_construct(  # type: ignore[attr-defined]
            environment="test", api_token=SecretStr("")
        )
        for header in ("Bearer", "Bearer ", "Bearer   "):
            assert client.get(CONTEXT, headers={"Authorization": header}).status_code == 401
        assert fake_sleeper.calls == []


@pytest.mark.parametrize("token", ["x", "s3cret-token", "a" * 31])
def test_production_refuses_to_start_with_a_short_token(token: str) -> None:
    settings = Settings(environment="production", api_token=token)  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="too short for production") as caught:
        create_app(settings)
    assert token not in str(caught.value)  # the message never shows the token
    assert f"has {len(token)} characters and needs at least 32" in str(caught.value)


def test_short_tokens_are_fine_outside_production_and_32_is_enough_in_it() -> None:
    assert Settings(environment="local", api_token="short").api_token_problem is None  # type: ignore[arg-type]
    assert Settings(environment="production", api_token="a" * 32).api_token_problem is None  # type: ignore[arg-type]
    assert Settings(environment="production", api_token=None).api_token_problem is None
    create_app(Settings(environment="production", api_token="a" * 32))  # type: ignore[arg-type]


def test_the_token_is_not_shown_when_settings_are_printed() -> None:
    settings = Settings(environment="test", api_token="s3cret-token")  # type: ignore[arg-type]
    assert "s3cret" not in repr(settings)
    assert "s3cret" not in settings.model_dump_json()


# ------------------------------------------------------------------ request limits


def test_each_client_has_its_own_request_limit(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    app = create_app(Settings(environment="test", api_requests_per_minute=3))
    with TestClient(app, client=("10.0.0.1", 5000)) as one:
        assert [one.get(CONTEXT).status_code for _ in range(5)] == [200, 200, 200, 429, 429]
        refused = one.get(CONTEXT)
        assert refused.status_code == 429
        assert 1 <= int(refused.headers["Retry-After"]) <= 20
        calls = len(fake_sleeper.calls)
        one.get(CONTEXT)
        assert len(fake_sleeper.calls) == calls  # a refused request costs Sleeper nothing
        assert one.get("/healthz").status_code == 200  # the probe is never limited
        other = TestClient(app, client=("10.0.0.2", 5000))
        assert other.get(CONTEXT).status_code == 200  # someone else is unaffected


def test_wrong_tokens_do_not_use_up_the_request_limit(fake_sleeper: FakeSleeperAPI) -> None:
    """The token check runs first, so guesses are refused as 401 every time."""
    with make_api(api_token="s3cret-token", api_requests_per_minute=2) as client:
        assert [client.get(CONTEXT).status_code for _ in range(4)] == [401] * 4


def test_sleeper_budget_is_shared_by_every_request(fake_sleeper: FakeSleeperAPI) -> None:
    """One budget for the whole process: when it is used up the API says 503 at once
    instead of sending more to Sleeper."""
    fake_sleeper.load_scenario("league_snake_3rr")
    settings = Settings(environment="test", sleeper_calls_per_minute=1, sleeper_max_wait_seconds=0)
    with TestClient(create_app(settings)) as client:
        # Only the saved-up burst goes out at once; after it every call is refused.
        answers = [client.get(CONTEXT) for _ in range(40)]
        refused = [r for r in answers if r.status_code == 503]
        assert refused, "the budget was never used up"
        assert "too many requests queued" in refused[0].json()["detail"]
        assert answers[-1].status_code == 503
        sent = len(fake_sleeper.calls)
        assert sent == SHARED_BURST
        assert client.get(CONTEXT).status_code == 503
        assert len(fake_sleeper.calls) == sent  # nothing more went out
        state = client.app.state  # type: ignore[attr-defined]
        assert state.sleeper_limiter.refused >= 2
        assert state.sleeper_limiter.requests == SHARED_BURST


def test_limits_cannot_be_configured_away() -> None:
    with pytest.raises(ValidationError):
        Settings(sleeper_calls_per_minute=5000)  # above what Sleeper allows
    with pytest.raises(ValidationError):
        Settings(sleeper_calls_per_minute=0)
    with pytest.raises(ValidationError):
        Settings(api_requests_per_minute=0)
    with pytest.raises(ValidationError):
        Settings(sleeper_max_wait_seconds=-1)


# ------------------------------------------------------------- the per-client bucket


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_bucket_allows_a_burst_then_refills_steadily() -> None:
    clock = Clock()
    limit = ClientRateLimit(60, monotonic=clock)
    assert [limit.retry_after("a") for _ in range(60)] == [None] * 60
    assert limit.retry_after("a") == pytest.approx(1.0)
    clock.now = 0.5
    assert limit.retry_after("a") == pytest.approx(0.5)
    clock.now = 1.0
    assert limit.retry_after("a") is None  # one request a second from here on
    assert limit.retry_after("a") == pytest.approx(1.0)
    clock.now = 10_000.0  # a long break never banks more than one minute's worth
    assert [limit.retry_after("a") for _ in range(61)].count(None) == 60


def test_bucket_tracks_clients_separately() -> None:
    limit = ClientRateLimit(1, monotonic=Clock())
    assert limit.retry_after("a") is None
    assert limit.retry_after("b") is None
    assert limit.retry_after("a") == pytest.approx(60.0)


def test_bucket_memory_is_bounded() -> None:
    clock = Clock()
    limit = ClientRateLimit(1, max_clients=3, monotonic=clock)
    for name in "abc":
        assert limit.retry_after(name) is None
    assert limit.retry_after("a") is not None  # still remembered, and now the newest
    assert limit.retry_after("d") is None  # pushes out "b", the one seen longest ago
    assert len(limit) == 3
    assert limit.retry_after("b") is None  # forgotten: starts afresh (and pushes out "c")
    assert limit.retry_after("a") is not None  # the busy client was never forgotten
    for n in range(10_000):
        limit.retry_after(f"client-{n}")
    assert len(limit) == 3


@pytest.mark.parametrize(("per_minute", "max_clients"), [(0, 10), (5, 0), (-1, -1)])
def test_bucket_rejects_settings_that_disable_it(per_minute: int, max_clients: int) -> None:
    with pytest.raises(ValueError, match="must be >= 1"):
        ClientRateLimit(per_minute, max_clients=max_clients)


# ----------------------------------------------------------------- live drafts

LIVE_ID = "1180000000000000101"
LIVE = f"/api/v1/sleeper/drafts/{LIVE_ID}/live"
PICKS_PATH = f"/draft/{LIVE_ID}/picks"
FAST = PollingConfig(picks_seconds=0.01, draft_seconds=0.05, idle_seconds=0.01)


def live_api(polling: PollingConfig = FAST, **settings: object) -> TestClient:
    # These tests ask many times in a row; the per-client limit has its own tests.
    values = {
        "environment": "test",
        "api_requests_per_minute": 100_000,
        "sleeper_retry_backoff_seconds": 0,
        **settings,
    }
    return TestClient(create_app(Settings(**values), polling=polling))  # type: ignore[arg-type]


class _Answer(Protocol):
    """What the test client answers with. Starlette's client is built on ``httpx2``
    when that is installed and on ``httpx`` otherwise; the tests take either."""

    @property
    def status_code(self) -> int: ...
    @property
    def text(self) -> str: ...


def wait_for[R: _Answer](get: Callable[[], R], wanted: Callable[[R], bool]) -> R:
    """Ask until the answer is the wanted one. Bounded: a feed that never gets there
    fails the test instead of hanging it."""
    for _ in range(400):
        response = get()
        if wanted(response):
            return response
        time.sleep(0.01)
    raise AssertionError(
        f"never happened; last answer {response.status_code} {response.text[:200]}"
    )


def test_live_draft_is_the_board_from_the_shared_feed(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api() as api:
        response = api.get(LIVE)
        assert response.status_code == 200
        body = response.json()
        assert body["feed"] == "following"
        assert body["feedError"] is None
        snapshot = body["snapshot"]
        assert snapshot["context"]["draftId"] == LIVE_ID
        assert snapshot["status"] == "drafting"
        assert snapshot["picksMade"] == len(snapshot["picks"]) == 30
        assert snapshot["onTheClock"]["pickNo"] == 31
        assert not snapshot["stale"]

        # The league is read once, however many people ask.
        for _ in range(5):
            assert api.get(LIVE).status_code == 200
        league_calls = [c for c in fake_sleeper.calls if c.startswith("/league/")]
        assert len(league_calls) == len(set(league_calls)) == 3
        hub = api.app.state.draft_hub  # type: ignore[attr-defined]
        assert len(hub) == hub.following == 1


def test_live_draft_answers_204_until_something_changes(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    all_picks = list(fake_sleeper.responses[PICKS_PATH])
    fake_sleeper.responses[PICKS_PATH] = all_picks[:10]
    with live_api() as api:
        first = api.get(LIVE).json()["snapshot"]
        assert first["picksMade"] == 10
        version = first["version"]
        unchanged = api.get(LIVE, params={"since": version})
        assert unchanged.status_code == 204
        assert unchanged.content == b""
        assert api.get(LIVE, params={"since": version - 1}).status_code == 200

        fake_sleeper.responses[PICKS_PATH] = all_picks[:12]
        changed = wait_for(
            lambda: api.get(LIVE, params={"since": version}), lambda r: r.status_code == 200
        )
        snapshot = changed.json()["snapshot"]
        assert snapshot["picksMade"] == 12
        assert snapshot["version"] > version
        assert api.get(LIVE, params={"since": -1}).status_code == 422


def test_a_finished_draft_says_so_even_to_a_client_that_is_up_to_date(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api() as api:
        version = api.get(LIVE).json()["snapshot"]["version"]
        fake_sleeper.responses[f"/draft/{LIVE_ID}"] = fake_sleeper.responses[
            f"/draft/{LIVE_ID}"
        ] | {"status": "complete"}
        done = wait_for(lambda: api.get(LIVE), lambda r: r.json()["feed"] == "finished")
        final = done.json()["snapshot"]
        assert final["status"] == "complete"
        # Never a 204 now: "finished" is news even if the board is the one they have.
        assert api.get(LIVE, params={"since": final["version"]}).status_code == 200
        assert final["version"] >= version
        # A finished draft costs no more calls.
        time.sleep(0.05)
        calls = len(fake_sleeper.calls)
        assert api.get(LIVE).json()["feed"] == "finished"
        time.sleep(0.05)
        assert len(fake_sleeper.calls) == calls


def test_an_auctions_block_is_served_as_the_feed_reads_it(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_auction")
    draft_path = "/draft/1180000000000000303"
    block = "/api/v1/sleeper/drafts/1180000000000000303/block"
    with live_api() as api:
        nobody = api.get(block)
        assert nobody.status_code == 200
        assert (nobody.json()["block"], nobody.json()["at"]) == (None, None)
        draft = fake_sleeper.responses[draft_path]
        fake_sleeper.responses[draft_path] = draft | {
            "status": "drafting",
            "metadata": draft["metadata"]
            | {
                "nominated_player_id": None,
                "nominating_slot": "6",
                "last_action_at": "1797120600000",
            },
        }
        said = wait_for(lambda: api.get(block), lambda r: r.json()["nominatingSlot"] is not None)
        assert (said.json()["block"], said.json()["nominatingSlot"]) == (None, 6)
        draft = fake_sleeper.responses[draft_path]
        fake_sleeper.responses[draft_path] = draft | {
            "metadata": draft["metadata"]
            | {
                "nominated_player_id": "4034",
                "highest_offer": "7",
                "offering_slot": "2",
                "nominating_slot": "5",
                "timer_end_at": "2026-12-13T00:12:48.330089Z",
                "last_action_at": "1797120697507",
            }
        }
        body = wait_for(lambda: api.get(block), lambda r: r.json()["block"] is not None).json()
        assert body["block"] == {
            "platformId": "4034",
            "playerKey": "sleeper:4034",
            "bid": 7,
            "bidderSlot": 2,
            "nominatorSlot": 5,
            "endsAt": "2026-12-13T00:12:48.330089Z",
        }
        assert body["at"] == "2026-12-13T00:11:37.507000Z"
        sent_at = datetime.fromisoformat(body["sentAt"])
        assert abs((datetime.now(UTC) - sent_at).total_seconds()) < 5


def test_a_snake_draft_has_nobody_on_the_block(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api() as api:
        body = api.get(LIVE.replace("/live", "/block")).json()
        assert (body["block"], body["at"]) == (None, None)


def test_a_draft_that_was_already_over_is_served_as_finished(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("mock_linear")
    with live_api() as api:
        body = api.get("/api/v1/sleeper/drafts/1180000000000000202/live").json()
        assert body["feed"] == "finished"
        assert body["snapshot"]["status"] == "complete"
        assert body["snapshot"]["picksLeft"] == 0


def test_an_unknown_live_draft_is_a_404_and_is_not_asked_about_again_at_once(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    with live_api() as api:
        missing = api.get("/api/v1/sleeper/drafts/42/live")
        assert missing.status_code == 404
        calls = len(fake_sleeper.calls)
        assert calls == 1
        for _ in range(5):
            assert api.get("/api/v1/sleeper/drafts/42/live").status_code == 404
        assert len(fake_sleeper.calls) == calls
        assert api.get("/api/v1/sleeper/drafts/abc/live").status_code == 422
        assert len(fake_sleeper.calls) == calls


def test_when_sleeper_goes_away_the_last_board_is_served_and_marked(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    polling = PollingConfig(
        picks_seconds=0.01,
        draft_seconds=0.05,
        idle_seconds=0.01,
        degrade_after_failures=2,
        give_up_after_failures=4,
        max_backoff_seconds=0.02,
    )
    with live_api(polling) as api:
        assert api.get(LIVE).json()["snapshot"]["stale"] is False
        fake_sleeper.broken[PICKS_PATH] = 503
        stale = wait_for(lambda: api.get(LIVE), lambda r: r.json()["snapshot"]["stale"])
        assert stale.json()["snapshot"]["picksMade"] == 30  # the last board it saw
        stopped = wait_for(lambda: api.get(LIVE), lambda r: r.json()["feed"] == "stopped")
        body = stopped.json()
        assert "gave up" in body["feedError"]
        # The feed runs inside the client's redaction: its error text names no id but
        # the draft's own, which the caller asked about.
        assert "/draft/<id>/picks" in body["feedError"]
        assert not re.search(r"\d{6,}", body["feedError"].replace(LIVE_ID, ""))
        assert body["snapshot"]["picksMade"] == 30
        # Nothing polls a feed that gave up.
        calls = len(fake_sleeper.calls)
        time.sleep(0.05)
        assert len(fake_sleeper.calls) == calls


def test_only_so_many_drafts_are_followed_and_the_refusal_says_when_to_retry(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    other = "1180000000000000999"
    draft = copy.deepcopy(fake_sleeper.responses[f"/draft/{LIVE_ID}"])
    fake_sleeper.responses[f"/draft/{other}"] = draft | {"draft_id": other, "league_id": None}
    fake_sleeper.responses[f"/draft/{other}/picks"] = []
    with live_api(max_live_drafts=1) as api:
        assert api.get(LIVE).status_code == 200
        calls = [c for c in fake_sleeper.calls if other in c]
        refused = api.get(f"/api/v1/sleeper/drafts/{other}/live")
        assert refused.status_code == 503
        assert refused.headers["Retry-After"] == "60"
        assert "already reading 1 drafts" in refused.json()["detail"]
        assert "Sleeper is unavailable" not in refused.json()["detail"]
        assert [c for c in fake_sleeper.calls if other in c] == calls == []
        assert api.get(LIVE).status_code == 200  # the one it follows is unaffected


def test_a_first_read_that_takes_too_long_asks_the_client_to_come_back(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.broken[PICKS_PATH] = 503  # the context loads, the board never does
    with live_api(live_ready_timeout_seconds=0.05) as api:
        slow = api.get(LIVE)
        assert slow.status_code == 503
        assert slow.headers["Retry-After"] == "2"
        assert "still being read" in slow.json()["detail"]
        # It kept trying meanwhile: once Sleeper answers, the same request works.
        del fake_sleeper.broken[PICKS_PATH]
        ready = wait_for(lambda: api.get(LIVE), lambda r: r.status_code == 200)
        assert ready.json()["snapshot"]["picksMade"] == 30


def test_live_drafts_need_the_token_too(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api(api_token="s3cret-token") as api:
        assert api.get(LIVE).status_code == 401
        assert fake_sleeper.calls == []
        ok = api.get(LIVE, headers={"Authorization": "Bearer s3cret-token"})
        assert ok.status_code == 200


def test_shutting_down_stops_every_feed(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api() as api:
        assert api.get(LIVE).status_code == 200
        hub = api.app.state.draft_hub  # type: ignore[attr-defined]
        session = hub.get(LIVE_ID)
        assert session is not None
        assert not session.ended
    assert session.ended
    assert len(hub) == 0
    calls = len(fake_sleeper.calls)
    time.sleep(0.05)
    assert len(fake_sleeper.calls) == calls


# ------------------------------------------------ the budget kept for live drafts


def test_lookups_use_their_share_and_live_polling_does_not(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api(sleeper_calls_per_minute=600, sleeper_background_share=0.25) as api:
        state = api.app.state  # type: ignore[attr-defined]
        shared, background = state.sleeper_limiter, state.sleeper_background_limiter
        assert shared.per_minute == 600
        assert background.per_minute == 150

        # With no draft followed, a lookup uses the whole budget, not the lookups' share.
        assert api.get(CONTEXT).status_code == 200
        assert shared.requests > 0
        assert background.requests == 0
        assert api.get(LIVE).status_code == 200  # follows a draft from here on
        time.sleep(0.05)
        lookups = background.requests
        shared_before = shared.requests
        assert api.get(CONTEXT).status_code == 200
        assert background.requests > lookups  # with a draft followed: a turn at both
        assert shared.requests > shared_before

        before = background.requests
        assert api.get(LIVE).status_code == 200
        time.sleep(0.05)
        assert background.requests == before  # following a draft uses only the shared one


def test_a_flood_of_lookups_cannot_starve_a_live_draft(fake_sleeper: FakeSleeperAPI) -> None:
    """The background share is used up at once (nothing may wait), and the draft that is
    being followed still gets its polls through."""
    fake_sleeper.load_scenario("league_snake_3rr")
    all_picks = list(fake_sleeper.responses[PICKS_PATH])
    fake_sleeper.responses[PICKS_PATH] = all_picks[:10]
    with live_api(
        sleeper_calls_per_minute=840,
        sleeper_background_share=0.01,
        sleeper_max_wait_seconds=0.5,
        sleeper_share_reads=False,  # else the same lookup repeated costs nothing
    ) as api:
        version = api.get(LIVE).json()["snapshot"]["version"]
        # Lookups may go in a burst (a lookup is five calls), then their share is spent.
        answers = [api.get(CONTEXT).status_code for _ in range(8)]
        assert answers[:2] == [200, 200]
        assert answers.count(503) >= 3
        assert api.app.state.sleeper_background_limiter.refused >= 3  # type: ignore[attr-defined]
        fake_sleeper.responses[PICKS_PATH] = all_picks[:11]
        changed = wait_for(
            lambda: api.get(LIVE, params={"since": version}), lambda r: r.status_code == 200
        )
        assert changed.json()["snapshot"]["picksMade"] == 11
        assert changed.json()["snapshot"]["stale"] is False


def test_the_number_of_live_drafts_follows_from_the_budget() -> None:
    # Defaults: 600 a minute, 30% for lookups, 54 a minute per followed draft (picks
    # every 2 s, the draft every 30 s, and up to 20 reads a minute on hints).
    defaults = Settings()
    assert defaults.sleeper_background_calls_per_minute == pytest.approx(180)
    assert defaults.live_drafts_limit == 7  # 420 // 54
    assert Settings(max_live_drafts=5).live_drafts_limit == 5
    assert Settings(sleeper_calls_per_minute=200).live_drafts_limit == 2
    assert Settings(sleeper_calls_per_minute=840, max_live_drafts=100).live_drafts_limit == 10
    # A budget too small for even one: still one, and the limiter keeps the total honest.
    assert Settings(sleeper_calls_per_minute=10).live_drafts_limit == 1
    for bad in (
        {"sleeper_background_share": 0},
        {"sleeper_background_share": 1},
        {"max_live_drafts": 0},
        {"max_live_drafts": 101},
        {"live_idle_seconds": 1},
        {"live_idle_seconds": 100_000},
        {"live_ready_timeout_seconds": 0},
        {"sleeper_retry_backoff_seconds": -1},
    ):
        with pytest.raises(ValidationError):
            Settings(**bad)  # type: ignore[arg-type]


def test_the_app_follows_drafts_within_its_settings(fake_sleeper: FakeSleeperAPI) -> None:
    with live_api(max_live_drafts=4, live_idle_seconds=77, live_ready_timeout_seconds=3) as api:
        limits = api.app.state.draft_hub.limits  # type: ignore[attr-defined]
        assert limits.max_sessions == 4 + 100  # reading limit 4, fed drafts their own 100
        assert limits.max_fed == 100
        # a draft refused for want of a place raises the alert in the app as built
        assert api.app.state.draft_hub._on_refused == api.app.state.monitor.places_full  # type: ignore[attr-defined]
        assert limits.idle_seconds == 77
        assert limits.ready_timeout_seconds == 3


# ----------------------------------------------------------------- predictions

AVAILABILITY = f"/api/v1/sleeper/drafts/{LIVE_ID}/availability"


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    """What `predict train --out` writes, with a tiny model and made-up ADP."""
    folder = tmp_path / "models"
    folder.mkdir()
    save_model(follower(8.0), folder / "archetypes.json")
    book = AdpBook({"2027": make_table(260, key="2027")})
    (folder / "adp.json").write_text(json.dumps(book.to_dict(history=False)))
    (folder / "report.json").write_text(json.dumps({"info": {"max_rounds": 22}}))
    return folder


def test_availability_for_a_team_in_a_followed_draft(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    all_picks = list(fake_sleeper.responses[PICKS_PATH])
    fake_sleeper.responses[PICKS_PATH] = all_picks[:10]
    with live_api(models_dir=models_dir, prediction_runs=200) as api:
        response = api.get(AVAILABILITY, params={"slot": 3})
        assert response.status_code == 200, response.text
        report = response.json()
        board = api.get(LIVE).json()["snapshot"]
        assert report["draftId"] == LIVE_ID
        assert report["managerId"] == board["context"]["slotToManagerId"]["3"]
        assert report["engineVersion"] == board["version"]
        assert (report["runs"], report["adpKey"], report["modelName"]) == (
            200,
            "2027",
            "follower8.0",
        )
        assert report["nextPickNo"] > 10
        assert len(report["players"]) == 150  # the default `top`
        assert {"playerId", "name", "position", "adp", "pNext", "pFollowing"} <= set(
            report["players"][0]
        )
        assert len(report["opponents"]) == 11
        few = api.get(AVAILABILITY, params={"slot": 3, "top": 5}).json()
        assert [p["playerId"] for p in few["players"]] == [
            p["playerId"] for p in report["players"][:5]
        ]
        everyone = api.get(AVAILABILITY, params={"slot": 3, "top": 1000}).json()
        assert 150 < len(everyone["players"]) <= 260  # all the table knows that is left

        # Asking again costs nothing until the draft changes, whoever asks.
        service = api.app.state.predictions  # type: ignore[attr-defined]
        assert service.simulations == 1
        version = report["engineVersion"]
        unchanged = api.get(AVAILABILITY, params={"slot": 3, "since": version})
        assert (unchanged.status_code, unchanged.content) == (204, b"")
        assert api.get(AVAILABILITY, params={"slot": 3, "since": version - 1}).json() == report
        assert service.simulations == 1
        assert api.get(AVAILABILITY, params={"slot": 7}).json()["managerId"] != report["managerId"]
        assert service.simulations == 2

        fake_sleeper.responses[PICKS_PATH] = all_picks[:12]
        changed = wait_for(
            lambda: api.get(AVAILABILITY, params={"slot": 3, "since": version}),
            lambda r: r.status_code == 200,
        ).json()
        assert changed["engineVersion"] > version
        # One feed serves the board and the predictions.
        hub = api.app.state.draft_hub  # type: ignore[attr-defined]
        assert len(hub) == 1


def test_availability_says_which_team_or_draft_it_cannot_answer_for(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api(models_dir=models_dir, prediction_runs=200) as api:
        missing = api.get(AVAILABILITY, params={"slot": 13})
        assert missing.status_code == 404
        assert missing.json()["detail"] == "no team in slot 13 of this draft"
        for params in (
            {},
            {"slot": 0},
            {"slot": 65},
            {"slot": 3, "top": 0},
            {"slot": 3, "since": -1},
        ):
            assert api.get(AVAILABILITY, params=params).status_code == 422
        unknown = api.get("/api/v1/sleeper/drafts/42/availability", params={"slot": 1})
        assert unknown.status_code == 404
        assert api.app.state.predictions.simulations == 0  # type: ignore[attr-defined]


def test_a_draft_the_models_were_not_fitted_on_is_refused_with_the_reason(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    draft = copy.deepcopy(fake_sleeper.responses[f"/draft/{LIVE_ID}"])
    draft["metadata"]["scoring_type"] = "dynasty_ppr"
    fake_sleeper.responses[f"/draft/{LIVE_ID}"] = draft
    with live_api(models_dir=models_dir, prediction_runs=200) as api:
        refused = api.get(AVAILABILITY, params={"slot": 3})
        assert refused.status_code == 409
        assert refused.json()["detail"] == "dynasty drafts are not predicted yet"
        assert "Retry-After" not in refused.headers
        assert api.get(LIVE).status_code == 200  # the board is still served


def test_a_server_without_models_follows_drafts_but_has_no_predictions(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api() as api:
        answer = api.get(AVAILABILITY, params={"slot": 3})
        assert answer.status_code == 503
        assert answer.json()["detail"] == "predictions are not set up on this server"
        assert "Retry-After" not in answer.headers
        assert api.get(LIVE).status_code == 200
    # A folder that is set but empty is a reason too, and names no path.
    with live_api(models_dir=tmp_path / "nothing-here") as api:
        answer = api.get(AVAILABILITY, params={"slot": 3})
        assert answer.status_code == 503  # the server's fault, not the draft's
        assert answer.json()["detail"] == "the server's models folder has no archetypes.json"
        assert "Retry-After" not in answer.headers


@pytest.mark.parametrize("text", ['{"kind": "nothing we know"}', "[]"])
def test_a_models_folder_that_cannot_be_read_is_the_servers_fault(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, text: str
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    (models_dir / "archetypes.json").write_text(text)
    with live_api(models_dir=models_dir) as api:
        for _ in range(2):
            answer = api.get(AVAILABILITY, params={"slot": 3})
            assert answer.status_code == 503
            assert answer.json()["detail"] == "the server's models could not be read"


def test_predictions_count_against_the_client_that_asked(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api(models_dir=models_dir, prediction_runs=200) as api:
        service = api.app.state.predictions  # type: ignore[attr-defined]
        asked_by: list[str | None] = []
        real = service.availability

        async def watched(
            session: DraftSession, manager_id: str, *, client: str | None = None
        ) -> AvailabilityReport:
            asked_by.append(client)
            report: AvailabilityReport = await real(session, manager_id, client=client)
            return report

        monkeypatch.setattr(service, "availability", watched)
        assert api.get(AVAILABILITY, params={"slot": 3}).status_code == 200
        assert asked_by == ["testclient"]


def test_a_report_that_is_not_ready_in_time_says_when_to_ask_again(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api(
        models_dir=models_dir, prediction_runs=200, prediction_timeout_seconds=0.000_001
    ) as api:
        api.get(LIVE)
        busy = api.get(AVAILABILITY, params={"slot": 3})
        assert busy.status_code == 503
        assert busy.headers["Retry-After"] == "2"
        assert "try again in a moment" in busy.json()["detail"]
        # The simulation carried on; the retry finds its report.
        ready = wait_for(
            lambda: api.get(AVAILABILITY, params={"slot": 3}), lambda r: r.status_code == 200
        )
        assert ready.json()["runs"] == 200
        assert api.app.state.predictions.simulations == 1  # type: ignore[attr-defined]


def test_prediction_settings_have_limits_and_a_blank_folder_is_no_folder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    defaults = Settings()
    assert defaults.models_dir is None
    assert (defaults.prediction_runs, defaults.prediction_workers) == (3000, 2)
    assert defaults.prediction_timeout_seconds == 10
    assert defaults.prediction_per_client == 2
    assert defaults.api_requests_per_minute == 240  # room for a client that polls
    monkeypatch.setenv("ONTHECLOCK_MODELS_DIR", "  ")
    assert Settings().models_dir is None  # not "the folder the server started in"
    monkeypatch.setenv("ONTHECLOCK_MODELS_DIR", "/srv/models")
    assert Settings().models_dir == Path("/srv/models")
    for bad in (
        {"prediction_runs": 10},
        {"prediction_runs": 10**9},
        {"prediction_workers": 0},
        {"prediction_workers": 99},
        {"prediction_timeout_seconds": 0},
        {"prediction_timeout_seconds": 600},
        {"prediction_per_client": 0},
        {"prediction_per_client": 65},
    ):
        with pytest.raises(ValidationError):
            Settings(**bad)  # type: ignore[arg-type]


def test_the_app_predicts_within_its_settings(models_dir: Path) -> None:
    with live_api(
        models_dir=models_dir,
        prediction_runs=500,
        prediction_workers=3,
        prediction_timeout_seconds=7,
        prediction_per_client=5,
        max_live_drafts=4,
        espn_max_feeds=10,
    ) as api:
        limits = api.app.state.predictions.limits  # type: ignore[attr-defined]
        assert (limits.runs, limits.workers, limits.timeout_seconds) == (500, 3, 7)
        # Room for every Sleeper draft and every ESPN feed (twice over, as the hubs
        # keep sessions): an ESPN draft dropped while followed is simulated again
        # at every ask.
        assert limits.max_drafts == 2 * (4 + 100 + 10)
        assert limits.idle_seconds == 300  # live_idle_seconds: none kept once idle
        assert (limits.per_client, limits.capacity) == (5, 9)  # 3 working, 6 waiting


# ------------------------------------------------- predictions from past drafts

LAST_YEAR = "1050000000000000001"  # the fixture league's previous_league_id
ANNA, BEN = "800000000000000001", "800000000000000002"
OTHER_DRAFT = "740000000000000001"


@pytest.fixture
def sleeper_models(tmp_path: Path) -> Path:
    """Models that know the Sleeper fixtures' players, this season and last."""
    folder = write_sleeper_models(tmp_path / "sleeper-models")
    add_adp_season(folder, "2026/ppr-sf")
    return folder


def a_league_with_a_past(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    fake_sleeper.add_other_draft({ANNA: 3, BEN: 7}, draft_id=OTHER_DRAFT, league_type=1)


def test_served_predictions_start_from_the_managers_past_drafts(
    fake_sleeper: FakeSleeperAPI, sleeper_models: Path, tmp_path: Path
) -> None:
    a_league_with_a_past(fake_sleeper)
    list_file, salt_file = tmp_path / "exclusions", tmp_path / "salt"
    # Everyone but Anna and Ben asked to be left out (which also keeps this test to a
    # dozen paced calls).
    exclusions = ExclusionList.load(list_file, salt_file=salt_file)
    accounts = sorted(load_sleeper("league_snake_3rr", "draft")["draft_order"])
    for account in accounts:
        if account not in (ANNA, BEN):
            exclusions.add(account)
    exclusions.save(list_file)
    with live_api(
        models_dir=sleeper_models,
        prediction_runs=200,
        profile_exclusions_file=list_file,
        profile_salt_file=salt_file,
    ) as api:
        first = api.get(AVAILABILITY, params={"slot": 1})
        assert first.status_code == 200
        assert first.json()["history"] is not None  # at least "still being read"
        for _ in range(1500):  # the reads are paced; bounded all the same
            ready = api.get(AVAILABILITY, params={"slot": 1})
            assert ready.status_code == 200
            if ready.json()["history"]["draftsUsed"]:
                break
            time.sleep(0.01)
        history = ready.json()["history"]
        assert (history["draftsUsed"], history["otherLeagueDrafts"]) == (2, 1)
        assert (history["managersMatched"], history["managersTotal"]) == (2, 12)
        assert {m["weight"] for m in history["managers"] if m["matched"]} == {0.27}
        assert ready.json()["engineVersion"] == first.json()["engineVersion"]
        looked_up = [call for call in fake_sleeper.calls if call.startswith("/user/")]
        assert len(looked_up) == 4  # Anna and Ben, two seasons each
        assert all(ANNA in call or BEN in call for call in looked_up)
        # Read once: more requests and another team cost Sleeper nothing more.
        assert api.get(AVAILABILITY, params={"slot": 5}).json()["history"] == history
        assert len([c for c in fake_sleeper.calls if c.startswith("/user/")]) == 4
        assert "8000000000000000" not in ready.text


@pytest.mark.parametrize("seasons_off", [False, True])
def test_without_an_exclusion_list_or_seasons_no_past_drafts_are_read(
    fake_sleeper: FakeSleeperAPI, sleeper_models: Path, tmp_path: Path, seasons_off: bool
) -> None:
    """A server that can't know who asked to be left out leaves everyone out."""
    a_league_with_a_past(fake_sleeper)
    with live_api(
        models_dir=sleeper_models,
        prediction_runs=200,
        history_seasons=0 if seasons_off else 3,
        profile_exclusions_file=tmp_path / "exclusions" if seasons_off else None,
    ) as api:
        answer = api.get(AVAILABILITY, params={"slot": 1})
        assert answer.status_code == 200
        assert answer.json()["history"] is None
        assert api.app.state.predictions._history is None  # type: ignore[attr-defined]
    assert not [call for call in fake_sleeper.calls if call.startswith("/user/")]
    assert f"/league/{LAST_YEAR}" not in fake_sleeper.calls


def test_history_settings_have_limits_and_blank_files_are_no_files(
    monkeypatch: pytest.MonkeyPatch, sleeper_models: Path, tmp_path: Path
) -> None:
    defaults = Settings()
    assert (defaults.profile_exclusions_file, defaults.profile_salt_file) == (None, None)
    assert (defaults.history_seasons, defaults.history_timeout_seconds) == (3, 180)
    monkeypatch.setenv("ONTHECLOCK_PROFILE_EXCLUSIONS_FILE", " ")
    monkeypatch.setenv("ONTHECLOCK_PROFILE_SALT_FILE", "")
    assert (Settings().profile_exclusions_file, Settings().profile_salt_file) == (None, None)
    monkeypatch.setenv("ONTHECLOCK_PROFILE_EXCLUSIONS_FILE", "/srv/exclusions")
    assert Settings().profile_exclusions_file == Path("/srv/exclusions")
    for bad in (
        {"history_seasons": -1},
        {"history_seasons": 6},
        {"history_timeout_seconds": 0},
        {"history_timeout_seconds": 601},
    ):
        with pytest.raises(ValidationError):
            Settings(**bad)  # type: ignore[arg-type]
    with live_api(
        models_dir=sleeper_models,
        profile_exclusions_file=tmp_path / "exclusions",
        profile_salt_file=tmp_path / "salt",
        history_seasons=2,
        history_timeout_seconds=45,
    ) as api:
        service = api.app.state.predictions  # type: ignore[attr-defined]
        assert service.limits.history_timeout_seconds == 45
        history = service._history
        assert isinstance(history, PlatformHistory)
        reader, espn = history.readers[Platform.SLEEPER], history.readers[Platform.ESPN]
        assert isinstance(reader, SleeperHistory)
        assert isinstance(espn, EspnHistory)
        assert reader.settings.seasons == espn.settings.seasons == 2
        assert reader.settings.salt_file == espn.settings.salt_file == tmp_path / "salt"
    # Without models there is nothing for past drafts to start.
    with live_api(profile_exclusions_file=tmp_path / "exclusions") as api:
        assert api.app.state.predictions._history is None  # type: ignore[attr-defined]


# ------------------------------------------------------------- the live channel

CHANNEL = f"/api/v1/sleeper/drafts/{LIVE_ID}/channel"


def read_until(socket: WebSocketTestSession, wanted: Callable[[dict[str, Any]], bool]) -> Any:
    """The next message that is the wanted one (bounded: a channel that never sends it
    fails the test)."""
    for _ in range(50):
        message = socket.receive_json()
        if wanted(message):
            return message
    raise AssertionError("the wanted message never came")


def test_the_channel_pushes_the_board_and_predictions_as_picks_are_made(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    all_picks = list(fake_sleeper.responses[PICKS_PATH])
    fake_sleeper.responses[PICKS_PATH] = all_picks[:10]
    with (
        live_api(models_dir=models_dir, prediction_runs=200) as api,
        api.websocket_connect(CHANNEL) as socket,
    ):
        socket.send_json({"slot": 3, "top": 5})
        board = socket.receive_json()
        assert (board["type"], board["feed"]) == ("live", "following")
        assert board["snapshot"]["picksMade"] == 10
        # The body /live gives, that the channel takes pick hints, and how often it
        # says something at least (a beat when nothing is new).
        sent_at = datetime.fromisoformat(board.pop("sentAt"))  # when it went out
        assert abs((datetime.now(UTC) - sent_at).total_seconds()) < 60
        assert board == {
            "type": "live",
            "takesVisibility": True,
            "takesHints": True,
            "beatSeconds": 5.0,
            **api.get(LIVE).json(),
        }
        # A draft under way is followed: an automatic deploy waits for it to end.
        assert api.get("/healthz").json()["liveDrafts"] == 1
        first = read_until(socket, lambda m: m["type"] == "availability")["report"]
        assert first["engineVersion"] == board["snapshot"]["version"]
        assert len(first["players"]) == 5
        asked = api.get(AVAILABILITY, params={"slot": 3, "top": 5}).json()
        assert asked == first  # and the body /availability gives

        fake_sleeper.responses[PICKS_PATH] = all_picks[:12]  # two picks are made
        socket.send_text('{"kind":"pickSeen"}')  # as the draft page would say: taken, no close
        moved = read_until(
            socket, lambda m: m["type"] == "live" and m["snapshot"]["picksMade"] == 12
        )
        later = read_until(
            socket,
            lambda m: (
                m["type"] == "availability"
                and m["report"]["engineVersion"] == moved["snapshot"]["version"]
            ),
        )
        assert later["report"]["managerId"] == first["managerId"]
        service = api.app.state.predictions  # type: ignore[attr-defined]
        assert len(api.app.state.live_channels) == 1  # type: ignore[attr-defined]
    assert service.simulations <= 3  # one per state of the board it was asked about


def test_the_channel_takes_the_api_token_in_the_hello(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api(api_token="s3cret-token") as api:
        for hello in ({}, {"token": "wrong"}):
            with api.websocket_connect(CHANNEL) as socket:
                socket.send_json(hello)
                with pytest.raises(WebSocketDisconnect) as refused:
                    socket.receive_json()
            assert (refused.value.code, refused.value.reason) == (
                4401,
                "Missing or wrong API key.",
            )
        assert fake_sleeper.calls == []  # nothing was followed for them
        with api.websocket_connect(CHANNEL) as socket:
            socket.send_json({"token": "s3cret-token"})
            assert socket.receive_json()["type"] == "live"
    # A production server with no token set is closed, on the channel as everywhere.
    with live_api(environment="production") as api, api.websocket_connect(CHANNEL) as socket:
        socket.send_json({})
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 4503


def test_the_channel_refuses_what_the_requests_refuse(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with live_api() as api:
        # An id that is not a number never reaches Sleeper: the handshake is refused.
        with (
            pytest.raises(WebSocketDisconnect),
            api.websocket_connect("/api/v1/sleeper/drafts/..%2Fuser/channel"),
        ):
            pass
        assert fake_sleeper.calls == []
        with api.websocket_connect("/api/v1/sleeper/drafts/42/channel") as socket:
            socket.send_json({})
            with pytest.raises(WebSocketDisconnect) as missing:
                socket.receive_json()
        assert missing.value.code == 4404
        with api.websocket_connect(CHANNEL) as socket:
            socket.send_json({"slot": 40})
            with pytest.raises(WebSocketDisconnect) as no_team:
                socket.receive_json()
        assert (no_team.value.code, no_team.value.reason) == (
            4404,
            "no team in slot 40 of this draft",
        )


def test_channel_connections_count_as_requests_and_have_their_own_limits(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")

    def refusal(api: TestClient) -> tuple[int, str]:
        with api.websocket_connect(CHANNEL) as socket:
            socket.send_json({})
            with pytest.raises(WebSocketDisconnect) as refused:
                socket.receive_json()
        return refused.value.code, refused.value.reason

    with live_api(api_requests_per_minute=2) as api:
        for _ in range(2):
            with api.websocket_connect(CHANNEL) as socket:
                socket.send_json({})
                assert socket.receive_json()["type"] == "live"
        assert refusal(api) == (4429, "too many requests; try again in a minute")
    with (
        live_api(channel_connections_per_client=1) as api,
        api.websocket_connect(CHANNEL) as socket,
    ):
        socket.send_json({})
        assert socket.receive_json()["type"] == "live"
        assert refusal(api) == (4429, "too many connections")
        limits = api.app.state.live_channels.limits  # type: ignore[attr-defined]
        assert (limits.max_connections, limits.per_client) == (300, 1)
    defaults = Settings()
    assert defaults.channel_connections == 300
    assert defaults.channel_connections_per_client == 20
    for bad in (
        {"channel_connections": 0},
        {"channel_connections": 10**6},
        {"channel_connections_per_client": 0},
        {"channel_connections_per_client": 10**4},
    ):
        with pytest.raises(ValidationError):
            Settings(**bad)  # type: ignore[arg-type]


# ------------------------------------------------------------------------ advice

ADVICE = f"/api/v1/sleeper/drafts/{LIVE_ID}/advice"
PROJECTIONS_URL = "https://api.sleeper.com/projections/"


@pytest.fixture(autouse=True)
def in_the_fixtures_season(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fixture drafts are of the 2027 season, and advice is for the season being
    played and the next: these tests must not start failing when the calendar moves."""
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 9, 5))
    monkeypatch.setattr(findings_module, "_today", lambda: date(2027, 9, 5))


def projection_rows() -> list[dict[str, Any]]:
    """Made-up season projections: the fixture draft's own players (drafted, so only
    needed as teammates) and the made-up ADP table's ``p000..`` as the board."""
    rows = []
    for pick in load_sleeper("league_snake_3rr", "picks"):
        rows.append(
            {
                "player_id": pick["player_id"],
                "player": {"position": pick["metadata"]["position"], "last_name": "Drafted"},
                "stats": {"pts_std": 250.0, "rec": 40.0},
                "season": "2027",
                "company": "madeup",
            }
        )
    cycle = ["RB", "WR", "QB", "TE", "K", "DEF"]  # as the ADP table's positions cycle
    for n in range(120):
        rows.append(
            {
                "player_id": f"p{n:03d}",
                "player": {"position": cycle[n % 6], "first_name": "Player", "last_name": str(n)},
                "stats": {"pts_std": 240.0 - n, "rec": 30.0},
                "season": "2027",
                "company": "madeup",
            }
        )
    return rows


def serve_projections(
    fake: FakeSleeperAPI, payload: Any = None, status: int = 200
) -> list[httpx.Request]:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=projection_rows() if payload is None else payload)

    fake.router.get(url__startswith=PROJECTIONS_URL).mock(side_effect=answer)
    return seen


def test_a_server_gives_no_advice_unless_it_is_told_where_projections_come_from(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    asked = serve_projections(fake_sleeper)
    with live_api() as api:
        answer = api.get(ADVICE, params={"slot": 3})
        assert answer.status_code == 503
        assert answer.json()["detail"] == "pick advice is not set up on this server"
        assert "Retry-After" not in answer.headers
        assert api.get(LIVE).status_code == 200
    assert asked == []  # the unpublished endpoint is never called unasked
    assert Settings().advice_projections == "off"


def test_advice_for_a_team_in_a_followed_draft(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    asked = serve_projections(fake_sleeper)
    with live_api(advice_projections="sleeper") as api:
        response = api.get(ADVICE, params={"slot": 3})
        assert response.status_code == 200, response.text
        body = response.json()
        board = api.get(LIVE).json()["snapshot"]
        advice = body["advice"]
        assert advice["draftId"] == LIVE_ID
        assert advice["managerId"] == board["context"]["slotToManagerId"]["3"]
        assert advice["engineVersion"] == board["version"]
        assert advice["rosterWithoutProjection"] == []
        # No models on this server: advice all the same, and it says what is missing.
        assert body["noOddsBecause"] == "predictions are not set up on this server"
        assert advice["oddsEngineVersion"] is None
        assert advice["advice"]["lookedAhead"] is False
        options = advice["advice"]["options"]
        assert len(options) == 30  # the default `top`
        assert advice["advice"]["candidates"] == 120
        assert {"playerId", "name", "position", "points", "teamValue", "score"} <= set(options[0])
        assert all(option["playerId"].startswith("sleeper:p") for option in options)
        assert body["injuries"] == {}
        assert body["projections"] == {
            "season": "2027",
            "source": "madeup",
            "asOf": None,
            "players": 150,
            # The league's own rules that these made-up rows have no stats for.
            "rulesNotApplied": {"bonus_rec_te": 0.5, "pass_int": -2.0},
            "standardStatsUnpaid": body["projections"]["standardStatsUnpaid"],
            "standsInFor": None,  # the draft's own season's projections
            "unread": False,
            "daysOld": None,
            "readAt": body["projections"]["readAt"],
        }
        assert body["projections"]["readAt"] is not None
        assert "sack" in body["projections"]["standardStatsUnpaid"]
        # The made-up league pays a point per catch.
        best = max(options, key=lambda option: option["points"])
        assert best["points"] == pytest.approx(240.0 + 30.0)

        few = api.get(ADVICE, params={"slot": 3, "top": 3}).json()
        assert [o["playerId"] for o in few["advice"]["advice"]["options"]] == [
            o["playerId"] for o in options[:3]
        ]
        assert few["advice"]["advice"]["candidates"] == 120

        # Asking again costs nothing until the draft changes, and one read of the
        # projections serves every team.
        service = api.app.state.advice  # type: ignore[attr-defined]
        assert service.calculations == 1
        version = advice["engineVersion"]
        unchanged = api.get(ADVICE, params={"slot": 3, "since": version})
        assert (unchanged.status_code, unchanged.content) == (204, b"")
        other = api.get(ADVICE, params={"slot": 7}).json()
        assert other["advice"]["managerId"] != advice["managerId"]
        assert service.calculations == 2
        assert len(asked) == 1
        assert asked[0].url.host == "api.sleeper.com"

        missing = api.get(ADVICE, params={"slot": 40})
        assert (missing.status_code, missing.json()["detail"]) == (
            404,
            "no team in slot 40 of this draft",
        )
        everyone = api.get(ADVICE, params={"slot": 3, "top": 200}).json()
        assert len(everyone["advice"]["advice"]["options"]) == 60  # all the advice lists
        unknown = "/api/v1/sleeper/drafts/999/advice"
        assert api.get(unknown, params={"slot": 3}).status_code == 404
        assert api.get(ADVICE).status_code == 422  # which team?
        assert api.get(ADVICE, params={"slot": 3, "top": 0}).status_code == 422


def test_a_draft_of_a_season_long_gone_gets_no_advice_and_costs_no_read(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Any draft can be asked about, and its season decides which projections are read.
    fake_sleeper.load_scenario("league_snake_3rr")
    asked = serve_projections(fake_sleeper)
    monkeypatch.setattr(advice_module, "_today", lambda: date(2031, 8, 20))
    with live_api(advice_projections="sleeper") as api:
        for _ in range(3):
            answer = api.get(ADVICE, params={"slot": 3})
            assert answer.status_code == 409
            assert answer.json()["detail"] == (
                "there is advice for drafts of the 2031 and 2032 seasons only"
            )
            assert "Retry-After" not in answer.headers
        assert api.get(LIVE).status_code == 200  # the board is served all the same
    assert asked == []


def test_advice_uses_the_pick_predictions_when_the_server_has_models(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.responses[PICKS_PATH] = list(fake_sleeper.responses[PICKS_PATH])[:10]
    serve_projections(fake_sleeper)
    with live_api(advice_projections="sleeper", models_dir=models_dir, prediction_runs=200) as api:
        body = api.get(ADVICE, params={"slot": 3}).json()
        advice = body["advice"]
        assert body["noOddsBecause"] is None
        assert advice["oddsEngineVersion"] == advice["engineVersion"]
        assert advice["advice"]["lookedAhead"] is True
        assert advice["advice"]["options"][0]["nextBest"] is not None
        # The same simulation serves /availability: nothing is worked out twice.
        report = api.get(AVAILABILITY, params={"slot": 3}).json()
        assert report["engineVersion"] == advice["oddsEngineVersion"]
        assert api.app.state.predictions.simulations == 1  # type: ignore[attr-defined]


def test_advice_says_when_it_has_no_projections_to_go_on(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    nobody = [{"player_id": "1", "stats": {"adp_ppr": 999.0}, "season": "2027"}]
    serve_projections(fake_sleeper, nobody)
    with live_api(advice_projections="sleeper") as api:
        answer = api.get(ADVICE, params={"slot": 3})
        assert answer.status_code == 409
        assert answer.json()["detail"] == "there are no projections for the 2027 season yet"
        assert "Retry-After" not in answer.headers


def test_when_the_projections_cannot_be_read_the_client_is_told_to_come_back_later(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    asked = serve_projections(fake_sleeper, {"error": "moved"})
    with live_api(advice_projections="sleeper") as api:
        for _ in range(3):
            answer = api.get(ADVICE, params={"slot": 3})
            assert answer.status_code == 503
            assert answer.headers["Retry-After"] == "60"
            assert answer.json()["detail"] == (
                "projections for 2027 could not be read (UnexpectedPayloadError)"
            )
        assert len(asked) == 1  # not asked again for every request
        assert api.get(LIVE).status_code == 200  # the board is still served


def test_advice_that_is_not_ready_in_time_says_when_to_ask_again(
    fake_sleeper: FakeSleeperAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper)

    async def busy(*args: object, **kwargs: object) -> None:
        raise AdviceBusyError("the advice is still being worked out; try again in a moment")

    with live_api(advice_projections="sleeper") as api:
        monkeypatch.setattr(api.app.state.advice, "advice", busy)  # type: ignore[attr-defined]
        answer = api.get(ADVICE, params={"slot": 3})
        assert (answer.status_code, answer.headers["Retry-After"]) == (503, "2")


def test_advice_needs_the_token_too(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper)
    with live_api(advice_projections="sleeper", api_token="s3cret-token") as api:
        assert api.get(ADVICE, params={"slot": 3}).status_code == 401
        headers = {"Authorization": "Bearer s3cret-token"}
        assert api.get(ADVICE, params={"slot": 3}, headers=headers).status_code == 200


def drafted_rows() -> list[dict[str, Any]]:
    """The made-up projections with a draft position for each player of the board
    (``p000`` goes first): what the check of the research ranks players by."""
    rows = projection_rows()
    for row in rows:
        if row["player_id"].startswith("p"):
            row["stats"]["adp_ppr"] = float(int(row["player_id"][1:]) + 1)
    return rows


def test_a_server_with_a_research_folder_applies_findings_that_pass_the_check(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper, drafted_rows())
    folder = tmp_path / "research"
    keep_findings(ResearchStore(folder), made_up_finding("p000", -0.02), season="2027")
    with live_api(advice_projections="sleeper") as api:
        without = api.get(ADVICE, params={"slot": 3, "top": 200}).json()
    assert without["research"] is None  # no folder: the answer has nothing to say
    with live_api(advice_projections="sleeper", research_dir=folder) as api:
        response = api.get(ADVICE, params={"slot": 3, "top": 200})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["research"] == {
            "used": True,
            "findings": 1,
            "players": 1,
            "newest": "2027-08-20",
            "leftOutAsOld": 0,
            "leftOutAsMisdated": 0,
            "leftOutAsStale": 0,
            "leftOutAsDisputed": 0,
            "reason": None,
        }

        def points(answer: dict[str, Any]) -> float:
            options = answer["advice"]["advice"]["options"]
            (option,) = [one for one in options if one["playerId"] == "sleeper:p000"]
            return float(option["points"])

        assert points(without) == pytest.approx(240.0 + 30.0)
        assert points(body) == pytest.approx((240.0 + 30.0) * 0.98)
    assert sorted(path.name for path in folder.iterdir()) == ["2027"]  # only read


def test_research_the_server_will_not_use_is_explained_in_the_answer(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper, drafted_rows())
    keep_findings(
        ResearchStore(tmp_path),
        made_up_finding("p000", -0.02).model_copy(update={"as_of": date(2027, 8, 10)}),
        season="2027",
    )
    with live_api(
        advice_projections="sleeper", research_dir=tmp_path, research_max_age_days=7
    ) as api:
        body = api.get(ADVICE, params={"slot": 3}).json()
        assert body["research"] == {
            "used": False,
            "findings": 0,
            "players": 0,
            "newest": None,
            "leftOutAsOld": 1,
            "leftOutAsMisdated": 0,
            "leftOutAsStale": 0,
            "leftOutAsDisputed": 0,
            "reason": "the research for 2027 is more than 7 days old",
        }
        assert body["advice"]["advice"]["options"]  # advice all the same


def test_research_settings_have_limits() -> None:
    assert (Settings().research_dir, Settings().research_max_age_days) == (None, 21)
    for days in (0, 367):
        with pytest.raises(ValidationError):
            Settings(research_max_age_days=days)


def test_advice_settings_have_limits() -> None:
    with live_api(
        advice_projections="sleeper",
        advice_projections_hours=2,
        advice_timeout_seconds=3,
        advice_per_client=7,
        sleeper_projections_url="https://example.test/",
    ) as api:
        limits = api.app.state.advice.limits  # type: ignore[attr-defined]
        assert (limits.projections_ttl_seconds, limits.timeout_seconds, limits.per_client) == (
            7200.0,
            3.0,
            7,
        )
    for bad in (
        {"advice_projections": "espn"},
        {"advice_projections_hours": 0},
        {"advice_projections_hours": 1000},
        {"advice_timeout_seconds": 0},
        {"advice_per_client": 0},
    ):
        with pytest.raises(ValidationError):
            Settings(**bad)


def test_the_channel_pushes_advice_to_a_client_that_asks_for_it(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    all_picks = list(fake_sleeper.responses[PICKS_PATH])
    fake_sleeper.responses[PICKS_PATH] = all_picks[:10]
    asked = serve_projections(fake_sleeper)
    with (
        live_api(advice_projections="sleeper", models_dir=models_dir, prediction_runs=200) as api,
        api.websocket_connect(CHANNEL) as socket,
    ):
        socket.send_json({"slot": 3, "advice": True, "adviceTop": 5})
        board = socket.receive_json()
        assert board["type"] == "live"
        first = read_until(socket, lambda m: m["type"] == "advice")
        assert first["advice"]["engineVersion"] == board["snapshot"]["version"]
        assert len(first["advice"]["advice"]["options"]) == 5
        assert first["noOddsBecause"] is None
        # The body /advice gives, with the message's type.
        polled = api.get(ADVICE, params={"slot": 3, "top": 5}).json()
        assert first == {**polled, "type": "advice"}

        fake_sleeper.responses[PICKS_PATH] = all_picks[:12]  # two picks are made
        moved = read_until(
            socket, lambda m: m["type"] == "live" and m["snapshot"]["picksMade"] == 12
        )
        # Advice for the new board may come first on the odds of the old one (worked
        # out before the picks), then again once the odds for this board are in.
        later = read_until(
            socket,
            lambda m: (
                m["type"] == "advice"
                and m["advice"]["engineVersion"] == moved["snapshot"]["version"]
                and m["advice"]["oddsEngineVersion"] == moved["snapshot"]["version"]
            ),
        )
        assert later["advice"]["managerId"] == first["advice"]["managerId"]
        taken = {f"sleeper:{pick['player_id']}" for pick in all_picks[:12]}
        assert not taken & {option["playerId"] for option in later["advice"]["advice"]["options"]}
    assert len(asked) == 1  # one read of the projections for all of it


def test_the_channel_says_when_the_server_gives_no_advice(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    asked = serve_projections(fake_sleeper)
    with live_api() as api, api.websocket_connect(CHANNEL) as socket:
        socket.send_json({"slot": 3, "advice": True})
        assert socket.receive_json()["type"] == "live"
        refused = read_until(socket, lambda m: m["type"] == "adviceUnavailable")
        assert refused == {
            "type": "adviceUnavailable",
            "detail": "pick advice is not set up on this server",
        }
    with live_api() as api, api.websocket_connect(CHANNEL) as socket:
        socket.send_json({"advice": True})  # advice for which team?
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert (closed.value.code, closed.value.reason) == (
            4400,
            "advice is for a team: send its slot",
        )
    assert asked == []


AUCTION_ID = "1180000000000000303"


def auction_projection_rows() -> list[dict[str, Any]]:
    """The auction fixture's sold players and a made-up board ``a000..`` that the room
    drafts in order, on Sleeper's half-PPR list (the fixture league's scoring)."""
    rows = [
        {
            "player_id": pick["player_id"],
            "player": {"position": pick["metadata"]["position"], "last_name": "Sold"},
            "stats": {"pts_std": 200.0, "rec": 40.0, "adp_half_ppr": 5.0},
            "season": "2027",
            "company": "madeup",
        }
        for pick in load_sleeper("league_auction", "picks")
    ]
    cycle = ["RB", "WR", "QB", "TE", "K", "DEF"]
    for n in range(150):
        rows.append(
            {
                "player_id": f"a{n:03d}",
                "player": {"position": cycle[n % 6], "first_name": "Player", "last_name": str(n)},
                "stats": {"pts_std": 240.0 - n, "rec": 30.0, "adp_half_ppr": 13.0 + n},
                "season": "2027",
                "company": "madeup",
            }
        )
    return rows


def test_auction_advice_for_a_team_names_worth_price_and_the_most_to_bid(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_auction")
    serve_projections(fake_sleeper, auction_projection_rows())
    with live_api(advice_projections="sleeper") as api:
        live = api.get(f"/api/v1/sleeper/drafts/{AUCTION_ID}/live")
        assert live.status_code == 200, live.text
        context = live.json()["snapshot"]["context"]
        # The auction's columns name its teams, with no pick order.
        assert context["slotToManagerId"]["1"] == "1"
        response = api.get(f"/api/v1/sleeper/drafts/{AUCTION_ID}/advice", params={"slot": 1})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["noOddsBecause"] == "an auction has no pick order to predict"
        advice = body["advice"]
        assert (advice["onTheClock"], advice["pickNo"], advice["advice"]["options"]) == (
            False,
            None,
            [],
        )
        sheet = advice["auction"]
        # Team 1 won 5002 for $55 and 5011 for $33: $112 left for 13 spots.
        assert (sheet["budgetLeft"], sheet["spotsLeft"], sheet["maxBid"]) == (112, 13, 100)
        assert sheet["pricesMissing"] == 0
        options = sheet["options"]
        assert len(options) == 30  # the default `top`
        assert all(option["playerId"].startswith("sleeper:a") for option in options)
        assert all(option["bidUpTo"] == min(option["worth"], 100) for option in options)
        price = {option["playerId"]: option["price"] for option in options}
        assert price["sleeper:a000"] == max(price.values())
        few = api.get(
            f"/api/v1/sleeper/drafts/{AUCTION_ID}/advice", params={"slot": 1, "top": 3}
        ).json()
        assert len(few["advice"]["auction"]["options"]) == 3


def test_an_auction_player_past_the_list_is_found_by_name(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_auction")
    serve_projections(fake_sleeper, auction_projection_rows())
    base = f"/api/v1/sleeper/drafts/{AUCTION_ID}"
    with live_api(advice_projections="sleeper") as api:
        listed = api.get(f"{base}/advice", params={"slot": 1}).json()["advice"]["auction"]
        assert "sleeper:a100" not in {option["playerId"] for option in listed["options"]}

        def found(name: str, slot: int = 1) -> Any:
            return api.get(f"{base}/find", params={"slot": slot, "name": name})

        deep = found("player 100")
        assert deep.status_code == 200, deep.text
        assert [row["playerId"] for row in deep.json()["rows"]] == ["sleeper:a100"]
        assert deep.json()["engineVersion"] >= 0
        assert found("sold").json()["rows"] == []  # everyone called that is sold
        assert found("player 100", slot=60).status_code == 404
        assert found("ab").status_code == 422


def test_a_draft_that_is_not_an_auction_has_nobody_to_find(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper, auction_projection_rows())
    with live_api(advice_projections="sleeper") as api:
        response = api.get(
            "/api/v1/sleeper/drafts/1180000000000000101/find",
            params={"slot": 1, "name": "player"},
        )
        assert response.status_code == 409, response.text


# ------------------------------------------------------------- per-account drafts


def test_an_account_may_follow_only_so_many_drafts(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path) as store:
        keys = [store.create(name)[1] for name in ("a", "b")]
    first, second = ({"Authorization": f"Bearer {key}"} for key in keys)
    other = "/api/v1/sleeper/drafts/1180000000000000999/live"
    with live_api(accounts_db=path, live_drafts_per_account=1) as api:
        # A draft that doesn't exist takes no place.
        assert api.get(other, headers=first).status_code == 404
        assert api.get(LIVE, headers=first).status_code == 200
        assert api.get(LIVE, headers=first).status_code == 200  # the same one again
        refused = api.get(other, headers=first)
        assert refused.status_code == 429
        assert "limit" in refused.json()["detail"]
        assert refused.headers["Retry-After"] == "60"
        # Another account has its own allowance, even for the same draft.
        assert api.get(LIVE, headers=second).status_code == 200


def test_disabling_an_account_ends_its_open_channel(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    """A key checked at the hello is checked again every tick (5 s here), so taking an
    account away ends what it already has open, not only what it opens next."""
    fake_sleeper.load_scenario("league_snake_3rr")
    path = tmp_path / "accounts.sqlite3"
    admin = "admin-token-for-tests-0123456789-abcdefghij"
    with AccountStore(path) as store:
        _, key = store.create("jake")
    with (
        live_api(accounts_db=path, admin_token=admin) as api,
        api.websocket_connect(CHANNEL) as socket,
    ):
        socket.send_json({"token": key})
        assert socket.receive_json()["type"] == "live"
        disabled = api.post(
            "/api/v1/admin/accounts/jake/disable",
            headers={"Authorization": f"Bearer {admin}"},
        )
        assert disabled.status_code == 200
        started = time.monotonic()
        with pytest.raises(WebSocketDisconnect) as ended:
            receive_until_closed(socket)
        assert (ended.value.code, ended.value.reason) == (4401, "this key no longer works")
        assert time.monotonic() - started < 12


def receive_until_closed(socket: WebSocketTestSession) -> None:
    """Read until the server closes (which raises). Bounded: a board without changes
    sends little."""
    for _ in range(100):
        socket.receive_json()


# ------------------------------------------------------------------------ report

FINISHED_ID = "1180000000000000202"
REPORT = f"/api/v1/sleeper/drafts/{FINISHED_ID}/report"


def finished_projection_rows() -> list[dict[str, Any]]:
    """The finished fixture draft's players, the earlier picked the better, and a few
    undrafted players for the waiver wire."""
    rows = []
    for n, pick in enumerate(load_sleeper("mock_linear", "picks")):
        rows.append(
            {
                "player_id": pick["player_id"],
                "player": {"position": pick["metadata"]["position"], "last_name": f"P{n}"},
                "stats": {"pts_std": 300.0 - 5 * n}
                | {field: float(n + 1) for field in ("adp_std", "adp_half_ppr", "adp_ppr")},
                "season": "2027",
                "company": "madeup",
            }
        )
    for n, position in enumerate(["QB", "RB", "WR", "TE", "K", "DEF"] * 3):
        rows.append(
            {
                "player_id": f"w{n:03d}",
                "player": {"position": position, "last_name": f"W{n}"},
                "stats": {"pts_std": 90.0 - n},
                "season": "2027",
                "company": "madeup",
            }
        )
    return rows


def test_a_finished_draft_gets_its_report(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("mock_linear")
    serve_projections(fake_sleeper, finished_projection_rows())
    with live_api(advice_projections="sleeper") as api:
        response = api.get(REPORT)
        assert response.status_code == 200, response.text
        body = response.json()
        report = body["report"]
        assert report["draftId"] == FINISHED_ID
        assert report["draftType"] == "linear"
        assert len(report["teams"]) == 8
        assert [team["powerRank"] for team in report["teams"]] == list(range(1, 9))
        first = report["teams"][0]
        assert {"grade", "winRate", "playoffs", "title", "lineup", "market"} <= set(first)
        assert first["market"]["unit"] == "picks"
        assert body["projections"]["season"] == "2027"


def test_a_draft_still_going_has_no_report_yet(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper)
    with live_api(advice_projections="sleeper") as api:
        answer = api.get(f"/api/v1/sleeper/drafts/{LIVE_ID}/report")
        assert answer.status_code == 409
        assert answer.json()["detail"] == "the draft is not over yet"


def test_a_server_without_advice_has_no_reports(fake_sleeper: FakeSleeperAPI) -> None:
    fake_sleeper.load_scenario("mock_linear")
    with live_api() as api:
        answer = api.get(REPORT)
        assert answer.status_code == 503
        assert answer.json()["detail"] == "pick advice is not set up on this server"


def test_healthz_says_the_weekly_files_are_off_without_a_stand_in() -> None:
    with TestClient(create_app(Settings())) as client:
        assert client.get("/healthz").json()["weeklyFiles"] == "off"


def test_healthz_shows_a_late_stand_in_and_survives_a_damaged_status_file(
    tmp_path: Path,
) -> None:
    from ontheclock.waivers import stand_in as stand_in_module

    class Late:
        def health(self) -> str:
            return "late"

    with TestClient(create_app(Settings())) as client:
        client.app.state.stand_in = Late()  # type: ignore[attr-defined]
        assert client.get("/healthz").json()["weeklyFiles"] == "late"
        real = stand_in_module.StandIn(
            tmp_path,
            None,  # type: ignore[arg-type]
            today=lambda: date(2026, 10, 14),
        )
        (tmp_path / stand_in_module.STATUS_FILE).write_text("{not json")
        client.app.state.stand_in = real  # type: ignore[attr-defined]
        answer = client.get("/healthz")
        assert answer.status_code == 200
        assert answer.json()["weeklyFiles"] in ("ok", "late")


PLANNER_FIELDS = {
    "planner",
    "plannerStarted",
    "plannerFinished",
    "plannerLate",
    "plannerFailed",
    "plannerDropped",
    "plannerSkippedBusy",
    "plannerSkippedMemory",
    "plannerLastSeconds",
    "plannerSlowestSeconds",
}


def test_healthz_says_whether_the_planner_finishes_its_plans() -> None:
    with TestClient(create_app(Settings())) as client:
        body = client.get("/healthz").json()
        assert body.keys() >= PLANNER_FIELDS
        assert body["plannerStarted"] == 0
        planning = client.app.state.advice.planning  # type: ignore[attr-defined]
        planning.plans, planning.finished = 2, 1
        planning.late = 1
        body = client.get("/healthz").json()
        assert (body["plannerStarted"], body["plannerFinished"], body["plannerLate"]) == (2, 1, 1)


def test_healthz_shows_the_planner_only_to_a_reader_with_the_status_token() -> None:
    settings = Settings(environment="test", status_token=STATUS)  # type: ignore[arg-type]
    with TestClient(create_app(settings)) as api:
        assert api.get("/healthz").json() == {"status": "ok"}
        with_token = api.get("/healthz", headers={"Authorization": "Bearer " + STATUS}).json()
    assert with_token.keys() >= PLANNER_FIELDS


def test_healthz_shows_the_memory_numbers_1020(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "ontheclock.main.memory_mb", lambda: {"memoryLimitMb": 512, "memoryPeakMb": 433}
    )
    health = api.get("/healthz").json()
    assert health["memoryLimitMb"] == 512
    assert health["memoryPeakMb"] == 433
    monkeypatch.setattr("ontheclock.main.memory_mb", dict)
    assert "memoryLimitMb" not in api.get("/healthz").json()


def test_a_paused_draft_is_served_with_its_picks_and_offers_nobody_taken(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper)
    path = f"/draft/{LIVE_ID}"
    fake_sleeper.responses[path] = fake_sleeper.responses[path] | {"status": "paused"}
    made = fake_sleeper.responses[PICKS_PATH]
    with live_api(advice_projections="sleeper") as api:
        board = api.get(LIVE).json()["snapshot"]
        assert board["picksMade"] == len(made)
        answer = api.get(ADVICE, params={"slot": 3})
        assert answer.status_code == 200, answer.text
        offered = {o["playerId"] for o in answer.json()["advice"]["advice"]["options"]}
        assert offered.isdisjoint({f"sleeper:{p['player_id']}" for p in made})
