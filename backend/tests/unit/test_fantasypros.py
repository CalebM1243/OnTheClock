"""FantasyPros dated copies (``ontheclock/fantasypros``), with a made-up API: no network, no key."""

from __future__ import annotations

import gzip
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from ontheclock import cli
from ontheclock.fantasypros import capture as capture_module
from ontheclock.fantasypros import cli as fp_cli
from ontheclock.fantasypros.capture import Call, check_shape, run_capture
from ontheclock.fantasypros.client import (
    KEY_VARIABLE,
    AuthError,
    FantasyProsClient,
    FantasyProsError,
    QuotaError,
    read_key,
)
from ontheclock.fantasypros.store import Entry, FantasyProsStore, StoreError

KEY = "madeupkey_1234567890"
T0 = datetime(2027, 8, 1, 12, 0, tzinfo=UTC)


def calls_for(selection: str, season: str, scoring: str = "PPR", *, year: int = 2027) -> list[Call]:
    """The real function with the year pinned, so these tests do not age."""
    return capture_module.calls_for(selection, season, scoring, year=year)


@pytest.fixture(autouse=True)
def _clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fp_cli, "_now", lambda: T0)


def players(n: int = 3, bump: float = 0.0) -> dict[str, Any]:
    return {
        "players": [{"fpid": i, "name": f"Made Up{i}", "points": 100 - i + bump} for i in range(n)]
    }


def news(n: int = 2) -> dict[str, Any]:
    return {
        "items": [{"id": i, "created": "2027-08-01 10:00:00", "title": f"t{i}"} for i in range(n)]
    }


class FakeReader:
    """Answers by path; records calls; may raise instead."""

    def __init__(self, answers: dict[str, Any] | None = None, error: Exception | None = None):
        self.answers = answers or {}
        self.error = error
        self.calls: list[tuple[str, dict[str, str]]] = []

    async def get(self, path: str, params: dict[str, str]) -> Any:
        self.calls.append((path, params))
        if self.error is not None:
            raise self.error
        return self.answers.get(path, players() if "news" not in path else news())


async def no_sleep(_: float) -> None:
    return None


# ------------------------------------------------------------------ the call lists


def test_call_sets_and_guards() -> None:
    assert [c.name for c in calls_for("draft", "2027")] == ["projections", "ecr", "adp"]
    assert [c.name for c in calls_for("news", "2027")] == ["news", "news-injury"]
    assert len(calls_for("all", "2027")) == 5
    assert calls_for("draft", "2027", "HALF")[0].params["scoring"] == "HALF"
    for bad in (("weird", "2027", "PPR"), ("all", "27", "PPR"), ("all", "2027", "XX")):
        with pytest.raises(ValueError, match=r"unknown set|not a season|not a scoring"):
            calls_for(*bad)


def test_old_and_far_seasons_are_refused() -> None:
    """Past-season rankings are the archive the terms call historical."""
    for season in ("1999", "2024", "2025", "2029"):
        with pytest.raises(ValueError, match="more than a year"):
            calls_for("draft", season)
    for season in ("2026", "2027", "2028"):
        assert calls_for("draft", season)
    with pytest.raises(ValueError, match="more than a year"):
        capture_module.calls_for("draft", "1999")  # the real clock, no pinned year


def test_no_historical_statistics_endpoint_is_ever_planned() -> None:
    for call in calls_for("all", "2027"):
        assert "player-points" not in call.path
        assert "targets" not in call.path


def test_shape_check() -> None:
    call = calls_for("draft", "2027")[0]
    check_shape(call, players())
    bad_bodies: list[Any] = [
        [],
        {"players": []},
        {"players": "x"},
        {"players": [1]},
        {"items": [{}]},
    ]
    for bad in bad_bodies:
        with pytest.raises(FantasyProsError):
            check_shape(call, bad)


# ------------------------------------------------------------------------ the key


def test_key_is_read_only_from_the_environment_and_checked() -> None:
    assert read_key({KEY_VARIABLE: f" {KEY} "}) == KEY
    with pytest.raises(FantasyProsError, match="not set"):
        read_key({})
    with pytest.raises(FantasyProsError) as bad:
        read_key({KEY_VARIABLE: "has space and secret"})
    assert "secret" not in str(bad.value)  # the value is never echoed
    with pytest.raises(FantasyProsError):
        FantasyProsClient("short")


# ---------------------------------------------------------------------- the client


def client_for(handler: Any) -> FantasyProsClient:
    return FantasyProsClient(KEY, transport=httpx.MockTransport(handler))


async def test_client_sends_key_header_and_params_and_parses() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=players())

    async with client_for(handler) as client:
        body = await client.get("json/nfl/2027/projections", {"week": "0"})
    assert body["players"][0]["fpid"] == 0
    assert seen[0].headers["x-api-key"] == KEY
    assert str(seen[0].url) == "https://api.fantasypros.com/v2/json/nfl/2027/projections?week=0"


@pytest.mark.parametrize(
    "path",
    [
        "json/nfl/2027/player-points",  # historical statistics: licence forbids
        "json/nfl/2027/targets",
        "json/nfl/players",
        "../admin",
        "json/nfl/2027/projections/extra",
        "json/nfl/20x7/projections",
    ],
)
async def test_client_refuses_paths_outside_the_allow_list(path: str) -> None:
    async with client_for(lambda r: httpx.Response(200, json={})) as client:
        with pytest.raises(FantasyProsError, match="path not allowed"):
            await client.get(path, {})


@pytest.mark.parametrize(
    ("status", "error"),
    [(401, AuthError), (403, AuthError), (429, QuotaError), (500, FantasyProsError)],
)
async def test_client_error_statuses(status: int, error: type[Exception]) -> None:
    async with client_for(lambda r: httpx.Response(status, text=KEY)) as client:
        with pytest.raises(error) as caught:
            await client.get("json/nfl/news", {})
    assert KEY not in str(caught.value)  # a body that echoes the key stays out of the message


async def test_client_refuses_redirects_and_bad_bodies_and_never_leaks_the_key() -> None:
    def redirect(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://evil.example/x"})

    async with client_for(redirect) as client:
        with pytest.raises(FantasyProsError, match="HTTP 302"):
            await client.get("json/nfl/news", {})
    async with client_for(lambda r: httpx.Response(200, text="<html>")) as client:
        with pytest.raises(FantasyProsError, match="not JSON"):
            await client.get("json/nfl/news", {})

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url} with {KEY}")

    async with client_for(boom) as client:
        with pytest.raises(FantasyProsError) as caught:
            await client.get("json/nfl/news", {})
    assert str(caught.value) == "request failed (ConnectError)"


async def test_client_stops_an_oversized_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ontheclock.fantasypros.client.MAX_BYTES", 100)
    async with client_for(lambda r: httpx.Response(200, content=b"[" + b"1," * 500 + b"1]")) as c:
        with pytest.raises(FantasyProsError, match="larger"):
            await c.get("json/nfl/news", {})


# ------------------------------------------------------------------------- the store


def test_store_saves_dedups_and_reads_back_as_of(tmp_path: Path) -> None:
    store = FantasyProsStore(tmp_path)
    a = store.record_answer("projections", "2027", {"week": "0"}, players(), T0)
    b = store.record_answer(
        "projections", "2027", {"week": "0"}, players(), T0 + timedelta(hours=7)
    )
    c = store.record_answer(
        "projections", "2027", {"week": "0"}, players(bump=5), T0 + timedelta(hours=14)
    )
    assert (a.status, b.status, c.status) == ("saved", "unchanged", "saved")
    assert b.file == a.file
    assert c.file != a.file
    record = store.load(a)
    assert record["fetchedAt"] == T0.isoformat()
    assert record["params"] == {"week": "0"}
    assert store.as_of("projections", "2027", T0 + timedelta(hours=8)) == b
    assert store.as_of("projections", "2027", T0 - timedelta(seconds=1)) is None
    assert store.as_of("projections", "2027", T0 + timedelta(days=1)) == c


def test_store_detects_tampering_and_path_escape(tmp_path: Path) -> None:
    store = FantasyProsStore(tmp_path)
    entry = store.record_answer("news", "2027", {}, news(), T0)
    path = tmp_path / entry.file
    with gzip.open(path, "wb") as handle:
        handle.write(json.dumps({"body": {"items": [{"id": 99}]}}).encode())
    with pytest.raises(StoreError, match="hash"):
        store.load(entry)
    outside = Entry(T0, "news", "2027", "saved", "ok", "x", "../../etc/passwd", 0)
    with pytest.raises(StoreError, match="outside"):
        store.load(outside)
    failed = store.record_failure("news", "2027", "HTTP 500", T0)
    with pytest.raises(StoreError, match="only a saved copy"):
        store.load(failed)


def test_manifest_cut_off_last_line_is_ignored_then_cut(tmp_path: Path) -> None:
    store = FantasyProsStore(tmp_path)
    store.record_answer("news", "2027", {}, news(), T0)
    with store.manifest.open("ab") as handle:
        handle.write(b'{"takenAt": "2027-08')
    fresh = FantasyProsStore(tmp_path)
    assert len(fresh.entries()) == 1
    assert fresh.cut_off_line is not None
    fresh.record_answer("news", "2027", {}, news(3), T0 + timedelta(hours=1))
    assert len(FantasyProsStore(tmp_path).entries()) == 2
    # a bad line in the middle is damage
    lines = store.manifest.read_text().splitlines()
    store.manifest.write_text("\n".join([lines[0], "garbage", lines[1]]) + "\n")
    with pytest.raises(StoreError, match="bad manifest"):
        FantasyProsStore(tmp_path).entries()


def test_quota_count_is_started_calls_in_a_rolling_24_hours(tmp_path: Path) -> None:
    store = FantasyProsStore(tmp_path)
    store.record_started("news", "2027", T0)
    store.record_failure("news", "2027", "HTTP 500", T0)  # a result line is not a call
    store.record_started("adp", "2027", T0 + timedelta(hours=1))
    store.record_started("adp", "2027", T0 + timedelta(hours=23, minutes=30))
    assert store.calls_in_last_day(T0 + timedelta(hours=23, minutes=59)) == 3
    # 24 h after the first call it has left the window; the others have not
    assert store.calls_in_last_day(T0 + timedelta(hours=24, minutes=1)) == 2
    assert store.calls_in_last_day(T0 + timedelta(hours=26)) == 1
    # across UTC midnight nothing resets: all three are within 24 hours
    late = FantasyProsStore(tmp_path / "late")
    for minutes in (0, 10, 20):
        late.record_started(
            "news", "2027", datetime(2027, 8, 1, 23, 50, tzinfo=UTC) + timedelta(minutes=minutes)
        )
    assert late.calls_in_last_day(datetime(2027, 8, 2, 0, 30, tzinfo=UTC)) == 3


def test_a_started_line_is_never_a_copy(tmp_path: Path) -> None:
    store = FantasyProsStore(tmp_path)
    started = store.record_started("news", "2027", T0)
    assert store.as_of("news", "2027", T0 + timedelta(hours=1)) is None
    with pytest.raises(StoreError, match="only a saved copy"):
        store.load(started)
    assert store.last_call_at() == T0
    assert store.last_sent("news", "2027") == started  # but it holds the call's gap


# ---------------------------------------------------------------------- the run


async def test_run_saves_every_call_then_is_too_soon(tmp_path: Path) -> None:
    store = FantasyProsStore(tmp_path)
    calls = calls_for("all", "2027")
    reader = FakeReader()
    out = await run_capture(reader, store, calls, T0, pause=0, sleep=no_sleep, clock=lambda: T0)
    assert [o.status for o in out] == ["saved"] * 5
    assert len(reader.calls) == 5
    again = await run_capture(
        reader, store, calls, T0 + timedelta(minutes=5), pause=0, sleep=no_sleep, clock=lambda: T0
    )
    assert [o.status for o in again] == ["too soon"] * 5
    assert len(reader.calls) == 5  # nothing was sent the second time
    # after 20 minutes only the news calls are due again
    later = await run_capture(
        reader,
        store,
        calls,
        T0 + timedelta(minutes=20),
        pause=0,
        sleep=no_sleep,
        clock=lambda: T0 + timedelta(minutes=20),
    )
    assert [o.status for o in later] == ["too soon"] * 3 + ["unchanged"] * 2


async def test_run_pauses_between_calls_at_the_key_rate(tmp_path: Path) -> None:
    waits: list[float] = []

    async def record(seconds: float) -> None:
        waits.append(seconds)

    await run_capture(
        FakeReader(),
        FantasyProsStore(tmp_path),
        calls_for("all", "2027"),
        T0,
        sleep=record,
        clock=lambda: T0,
    )
    assert waits == [1.2] * 4  # between calls, none before the first; at least 1 s each


async def test_run_refuses_before_sending_when_the_day_quota_would_be_passed(
    tmp_path: Path,
) -> None:
    store = FantasyProsStore(tmp_path)
    for _ in range(38):
        store.record_started("adp", "2027", T0 - timedelta(hours=1))
    reader = FakeReader()
    with pytest.raises(StoreError, match="over the 40"):
        await run_capture(reader, store, calls_for("all", "2027"), T0, sleep=no_sleep)
    assert reader.calls == []
    with pytest.raises(ValueError, match="1 to 100"):
        await run_capture(reader, store, [], T0, max_calls_per_day=101)
    naive = datetime(2027, 8, 1)  # noqa: DTZ001
    with pytest.raises(ValueError, match="time zone"):
        await run_capture(reader, store, [], naive, max_calls_per_day=5)


@pytest.mark.parametrize("error", [AuthError("HTTP 401"), QuotaError("HTTP 429")])
async def test_auth_and_quota_errors_stop_the_run(tmp_path: Path, error: Exception) -> None:
    store = FantasyProsStore(tmp_path)
    reader = FakeReader(error=error)
    out = await run_capture(
        reader, store, calls_for("all", "2027"), T0, pause=0, sleep=no_sleep, clock=lambda: T0
    )
    assert [o.status for o in out] == ["failed"] + ["not sent"] * 4
    assert len(reader.calls) == 1
    assert store.calls_in_last_day(T0) == 1  # the one sent call is counted


async def test_other_failures_and_odd_answers_are_logged_not_saved(tmp_path: Path) -> None:
    store = FantasyProsStore(tmp_path)
    answers: dict[str, Any] = {"json/nfl/2027/projections": {"players": []}}
    reader = FakeReader(answers)
    out = await run_capture(
        reader, store, calls_for("draft", "2027"), T0, pause=0, sleep=no_sleep, clock=lambda: T0
    )
    assert [o.status for o in out] == ["failed", "saved", "saved"]
    assert len(reader.calls) == 3
    assert [e.status for e in store.entries()] == [
        "started",
        "failed",
        "started",
        "saved",
        "started",
        "saved",
    ]
    assert not (tmp_path / "projections").exists()


async def test_run_deadline_stops_the_loop(tmp_path: Path) -> None:
    async def slow_sleep(_: float) -> None:
        import asyncio

        await asyncio.sleep(5)

    out = await run_capture(
        FakeReader(),
        FantasyProsStore(tmp_path),
        calls_for("all", "2027"),
        T0,
        pause=1,
        sleep=slow_sleep,
        deadline=0.2,
        clock=lambda: T0,
    )
    assert out[0].status == "saved"
    assert [o.status for o in out[1:]] == ["not sent"] * 4


async def test_lock_stops_a_second_run(tmp_path: Path) -> None:
    store = FantasyProsStore(tmp_path)
    with store.locked(), pytest.raises(Exception, match="in progress"):
        await run_capture(FakeReader(), store, calls_for("news", "2027"), T0, sleep=no_sleep)


# ----------------------------------------------------------------------- the CLI


def test_plan_needs_no_key_and_sends_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["fantasypros", "plan", "--season", "2027"]) == 0
    printed = capsys.readouterr().out
    assert "json/nfl/2027/projections" in printed
    assert "5 calls" in printed


def test_capture_without_a_key_fails_cleanly(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(KEY_VARIABLE, raising=False)
    assert cli.main(["fantasypros", "capture", "--out", str(tmp_path), "--season", "2027"]) == 1
    assert "FANTASYPROS_API_KEY is not set" in capsys.readouterr().err
    assert not (tmp_path / "manifest.jsonl").exists()


def test_capture_end_to_end_with_a_fake_api_and_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(KEY_VARIABLE, KEY)
    monkeypatch.setattr(fp_cli, "_now", lambda: T0)
    original = FantasyProsClient.__init__

    def patched(self: FantasyProsClient, key: str, *, transport: Any = None) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            body = news() if request.url.path.endswith("/news") else players()
            return httpx.Response(200, json=body)

        original(self, key, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(FantasyProsClient, "__init__", patched)
    monkeypatch.setattr("ontheclock.fantasypros.capture.PAUSE_SECONDS", 0.0)
    args = ["fantasypros", "capture", "--out", str(tmp_path), "--season", "2027", "--set", "news"]
    assert cli.main(args) == 0
    printed = capsys.readouterr().out
    assert "news: saved" in printed
    assert "Data obtained from FantasyPros" in printed
    assert KEY not in printed
    assert cli.main(["fantasypros", "list", "--out", str(tmp_path)]) == 0
    assert "news-injury" in capsys.readouterr().out
    assert cli.main(["fantasypros", "list", "--out", str(tmp_path / "none")]) == 0
    assert KEY not in (tmp_path / "manifest.jsonl").read_text()


# ------------------------------------------------- review 6460616155: counted before sent


async def test_a_good_answer_that_cannot_be_saved_still_counts_and_does_not_abort(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = FantasyProsStore(tmp_path)
    original = FantasyProsStore.record_answer

    def refuse_first(self: FantasyProsStore, name: str, *args: Any) -> Entry:
        if name == "projections":
            raise StoreError("projections 2027 already has 3000 saved files")
        return original(self, name, *args)

    monkeypatch.setattr(FantasyProsStore, "record_answer", refuse_first)
    reader = FakeReader()
    out = await run_capture(
        reader, store, calls_for("draft", "2027"), T0, pause=0, sleep=no_sleep, clock=lambda: T0
    )
    assert [o.status for o in out] == ["failed", "saved", "saved"]  # the run went on
    assert len(reader.calls) == 3
    assert store.calls_in_last_day(T0) == 3  # the refused one was sent and is counted


async def test_a_call_cut_off_by_the_deadline_is_counted(tmp_path: Path) -> None:
    class Hangs:
        calls = 0

        async def get(self, path: str, params: dict[str, str]) -> Any:
            import asyncio

            self.calls += 1
            await asyncio.sleep(30)

    store = FantasyProsStore(tmp_path)
    reader = Hangs()
    out = await run_capture(
        reader,
        store,
        calls_for("draft", "2027"),
        T0,
        pause=0,
        sleep=no_sleep,
        deadline=0.2,
        clock=lambda: T0,
    )
    assert reader.calls == 1
    assert store.calls_in_last_day(T0) == 1  # sent, never answered, counted
    assert [o.status for o in out] == ["failed", "not sent", "not sent"]
    assert "may have been sent" in out[0].detail


async def test_one_call_a_second_holds_across_runs(tmp_path: Path) -> None:
    store = FantasyProsStore(tmp_path)
    store.record_started("news", "2027", T0)
    waits: list[float] = []

    async def record(seconds: float) -> None:
        waits.append(seconds)

    # a second run starts 0.3 s after the last call of the first
    start = T0 + timedelta(seconds=0.3)
    await run_capture(
        FakeReader(), store, calls_for("draft", "2027"), start, sleep=record, clock=lambda: start
    )
    assert waits[0] == pytest.approx(0.9)  # until last call + 1.2 s
    assert waits[1:] == [1.2, 1.2]
    # long after the last call there is no extra wait
    waits.clear()
    later = T0 + timedelta(hours=7)
    await run_capture(
        FakeReader(), store, calls_for("draft", "2027"), later, sleep=record, clock=lambda: later
    )
    assert waits == [1.2, 1.2]


async def test_a_refused_key_stops_the_run_with_nothing_more_sent(tmp_path: Path) -> None:
    """A free key that does not cover these endpoints answers 403 to the first call."""
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(403, json={"error": "forbidden"})

    store = FantasyProsStore(tmp_path)
    async with client_for(handler) as client:
        out = await run_capture(
            client,
            store,
            calls_for("all", "2027"),
            T0,
            pause=0,
            sleep=no_sleep,
            clock=lambda: T0,
        )
    assert len(seen) == 1
    assert [o.status for o in out] == ["failed"] + ["not sent"] * 4
    assert store.calls_in_last_day(T0) == 1
