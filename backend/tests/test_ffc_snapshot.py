"""Fantasy Football Calculator ADP copies: made-up answers, no network."""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.adapters.sleeper.snapshots import SnapshotError
from ontheclock.cli import main
from ontheclock.ffc import cli as ffc_cli
from ontheclock.ffc import snapshot as ffc

NOW = datetime(2027, 7, 10, 22, 41, tzinfo=UTC)


def answer(n: int = 150, *, end: str = "2027-07-09", adp0: float = 1.0) -> bytes:
    players = [
        {"name": f"P{i}", "position": "RB", "team": "AAA", "adp": adp0 + i} for i in range(n)
    ]
    meta = {"start_date": "2027-07-05", "end_date": end, "total_drafts": 321}
    return json.dumps({"status": "Success", "meta": meta, "players": players}).encode()


class Fake:
    def __init__(self, bodies: dict[str, bytes | Exception] | None = None) -> None:
        self.bodies = bodies or {}
        self.urls: list[str] = []

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.urls.append(url)
        fmt = url.split("/adp/")[1].split("?")[0]
        body = self.bodies.get(fmt, answer())
        if isinstance(body, Exception):
            raise body
        return 200, body


def run(
    store: ffc.Store, fake: ffc.Fetch, now: datetime = NOW, **kw: Any
) -> tuple[list[ffc.Result], list[float]]:
    pauses: list[float] = []
    out = ffc.take_snapshots(store, "2027", now, fetch=fake, pause=pauses.append, **kw)
    return out, pauses


def test_saved_then_too_soon_then_unchanged(tmp_path: Path) -> None:
    store = ffc.Store(tmp_path)
    fake = Fake()
    results, pauses = run(store, fake)
    assert [r.status for r in results] == ["saved"] * 4
    assert pauses == [2.0, 2.0, 2.0]
    assert all("teams=12&year=2027&position=all" in u for u in fake.urls)
    entries = store.entries()
    assert {e.format for e in entries} == set(ffc.FORMATS)
    first = entries[0]
    with gzip.open(tmp_path / first.file) as handle:
        assert json.load(handle)["status"] == "Success"
    assert first.end_date == "2027-07-09"
    assert first.total_drafts == 321

    again, _ = run(store, fake, NOW + timedelta(hours=5))
    assert [r.status for r in again] == ["too soon"] * 4
    assert len(fake.urls) == 4

    later, _ = run(store, fake, NOW + timedelta(hours=21))
    assert [r.status for r in later] == ["unchanged"] * 4
    files = list((tmp_path / "adp").rglob("*.json.gz"))
    assert len(files) == 4
    assert len(store.entries()) == 8

    changed = Fake({f: answer(adp0=2.0) for f in ffc.FORMATS})
    third, _ = run(store, changed, NOW + timedelta(hours=45))
    assert [r.status for r in third] == ["saved"] * 4
    assert len(list((tmp_path / "adp").rglob("*.json.gz"))) == 8


def test_outside_window_fetches_nothing(tmp_path: Path) -> None:
    fake = Fake()
    results, _ = run(ffc.Store(tmp_path), fake, datetime(2027, 3, 1, tzinfo=UTC))
    assert [r.status for r in results] == ["outside window"] * 4
    assert fake.urls == []
    assert not (tmp_path / "manifest.jsonl").exists()
    forced, _ = run(ffc.Store(tmp_path), fake, datetime(2027, 3, 1, tzinfo=UTC), window=None)
    assert [r.status for r in forced] == ["saved"] * 4


INVALID = json.dumps({"status": "Error", "errors": ["Invalid year"]}).encode()


def test_invalid_year_july_is_fine_august_is_failure(tmp_path: Path) -> None:
    fake = Fake({f: INVALID for f in ffc.FORMATS})
    july = datetime(2027, 7, 31, 22, 0, tzinfo=UTC)
    results, _ = run(ffc.Store(tmp_path), fake, july)
    assert [r.status for r in results] == ["not open yet"] * 4
    assert ffc.exit_code(results, "2027", july) == 0
    assert not list(tmp_path.rglob("*.gz"))
    assert not (tmp_path / "manifest.jsonl").exists()
    august = datetime(2027, 8, 1, 22, 0, tzinfo=UTC)
    results, _ = run(ffc.Store(tmp_path), fake, august)
    assert ffc.exit_code(results, "2027", august) == 1


@pytest.mark.parametrize(
    "body",
    [
        b"<html>nope</html>",
        b"[1, 2]",
        json.dumps({"status": "Error", "errors": ["Boom"]}).encode(),
        answer(99),
        json.dumps(
            {
                "status": "Success",
                "players": [{"name": "A", "position": "QB", "adp": 1}] * 150
                + [{"position": "QB", "adp": 3}],
            }
        ).encode(),
        json.dumps(
            {"status": "Success", "players": [{"name": "A", "position": "QB", "adp": "1"}] * 150}
        ).encode(),
        json.dumps(
            {"status": "Success", "players": [{"name": "A", "position": "", "adp": 1}] * 150}
        ).encode(),
        json.dumps(
            {"status": "Success", "players": [{"name": "A", "position": "QB", "adp": True}] * 150}
        ).encode(),
        b" " * (ffc.MAX_BYTES + 1),
    ],
)
def test_refusals_write_nothing(tmp_path: Path, body: bytes) -> None:
    results, _ = run(ffc.Store(tmp_path), Fake({f: body for f in ffc.FORMATS}))
    assert [r.status for r in results] == ["failed"] * 4
    assert not list(tmp_path.rglob("*.gz"))
    assert not (tmp_path / "manifest.jsonl").exists()
    assert ffc.exit_code(results, "2027", NOW) == 1


def test_one_format_failing_keeps_the_others(tmp_path: Path) -> None:
    fake = Fake({"standard": b"junk", "ppr": RuntimeError("boom")})
    results, _ = run(ffc.Store(tmp_path), fake)
    status = {r.format: r.status for r in results}
    assert status == {"ppr": "failed", "half-ppr": "saved", "standard": "failed", "2qb": "saved"}
    assert ffc.exit_code(results, "2027", NOW) == 1
    assert len(list(tmp_path.rglob("*.gz"))) == 2


def test_http_error_without_body_fails(tmp_path: Path) -> None:
    results, _ = run(ffc.Store(tmp_path), lambda url: (503, b""), formats=["ppr"])
    assert results[0].status == "failed"
    assert "503" in results[0].detail


def test_a_stop_halfway_leaves_no_half_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(target: Path, raw: Any) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.with_name(target.name + ".part").write_bytes(b"half")
        raise OSError("disk full")

    monkeypatch.setattr(ffc, "write_gzip_atomic", broken)
    results, _ = run(ffc.Store(tmp_path), Fake(), formats=["ppr"])
    assert results[0].status == "failed"
    assert not (tmp_path / "manifest.jsonl").exists()
    assert not list(tmp_path.rglob("*.json.gz"))


def test_real_atomic_write_leaves_only_final_file(tmp_path: Path) -> None:
    run(ffc.Store(tmp_path), Fake(), formats=["ppr"])
    names = [p.name for p in (tmp_path / "adp").rglob("*") if p.is_file()]
    assert len(names) == 1
    assert names[0].endswith(".json.gz")


def test_lock_stops_a_second_run(tmp_path: Path) -> None:
    (tmp_path / ffc.LOCK).write_text("held")
    with pytest.raises(SnapshotError, match="in progress"):
        run(ffc.Store(tmp_path), Fake())


def test_cut_off_manifest_line_is_cut_before_next(tmp_path: Path) -> None:
    store = ffc.Store(tmp_path)
    run(store, Fake(), formats=["ppr"])
    with store.manifest.open("ab") as handle:
        handle.write(b'{"takenAt": "2027-')
    fresh = ffc.Store(tmp_path)
    assert len(fresh.entries()) == 1
    assert fresh.cut_off_line
    run(fresh, Fake(), NOW + timedelta(days=1), formats=["ppr"])
    assert len(ffc.Store(tmp_path).entries()) == 2


def test_damage_in_the_middle_stops(tmp_path: Path) -> None:
    store = ffc.Store(tmp_path)
    run(store, Fake(), formats=["ppr"])
    text = store.manifest.read_text()
    store.manifest.write_text("garbage\n" + text)
    with pytest.raises(SnapshotError):
        ffc.Store(tmp_path).entries()


def test_naive_time_and_bad_season(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="time zone"):
        ffc.take_snapshots(
            ffc.Store(tmp_path),
            "2027",
            datetime(2027, 7, 1),  # noqa: DTZ001
            fetch=Fake(),
        )
    with pytest.raises(ValueError, match="not a season"):
        ffc.take_snapshots(ffc.Store(tmp_path), "27", NOW, fetch=Fake())


def test_list_marks_unclean_windows(tmp_path: Path) -> None:
    store = ffc.Store(tmp_path)
    ffc.take_snapshots(
        store,
        "2027",
        NOW,
        fetch=Fake({"ppr": answer(end="2027-09-15")}),
        formats=["ppr"],
        pause=lambda s: None,
    )
    ffc.take_snapshots(
        store,
        "2027",
        NOW,
        fetch=Fake({"standard": answer(end="2027-09-01")}),
        formats=["standard"],
        pause=lambda s: None,
    )
    # 2026-style: window 8 to 15 September, first game 9 September
    lines = ffc.describe(store.entries(), date(2027, 9, 9))
    ppr = next(x for x in lines if " ppr " in x)
    std = next(x for x in lines if " standard " in x)
    assert ppr.endswith("[NOT CLEAN]")
    assert std.endswith("[clean]")
    assert not ffc.describe(store.entries())[0].endswith("]")


def test_cli_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(ffc_cli, "_now", lambda: NOW)
    monkeypatch.setattr(ffc, "http_fetch", Fake())
    monkeypatch.setattr(ffc, "take_snapshots", _with(ffc.take_snapshots))
    assert main(["ffc", "snapshot", "--out", str(tmp_path), "--season", "2027"]) == 0
    assert capsys.readouterr().out.count("saved") == 4
    assert main(["ffc", "snapshot", "--out", str(tmp_path), "--season", "2027"]) == 0
    assert capsys.readouterr().out.count("too soon") == 4
    assert (
        main(["ffc", "snapshot", "--out", str(tmp_path), "--list", "--first-game", "2027-07-09"])
        == 0
    )
    assert "[NOT CLEAN]" in capsys.readouterr().out


def _with(real: Callable[..., Any]) -> Callable[..., Any]:
    def wrapper(store: ffc.Store, season: str, now: datetime, **kw: Any) -> Any:
        kw.update(fetch=Fake(), pause=lambda s: None)
        return real(store, season, now, **kw)

    return wrapper


def test_cli_not_open_yet_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = Fake({f: INVALID for f in ffc.FORMATS})
    real = ffc.take_snapshots

    def wrapper(store: ffc.Store, season: str, now: datetime, **kw: Any) -> Any:
        return real(store, season, now, fetch=fake, pause=lambda s: None, **kw)

    monkeypatch.setattr(ffc, "take_snapshots", wrapper)
    monkeypatch.setattr(ffc_cli, "_now", lambda: datetime(2027, 7, 20, tzinfo=UTC))
    assert main(["ffc", "snapshot", "--out", str(tmp_path), "--season", "2027"]) == 0
    assert "not open yet" in capsys.readouterr().out
    monkeypatch.setattr(ffc_cli, "_now", lambda: datetime(2027, 8, 2, tzinfo=UTC))
    assert main(["ffc", "snapshot", "--out", str(tmp_path), "--season", "2027"]) == 1


def test_http_fetch_caps_and_names_client(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["ua"] = request.headers["user-agent"]
        return httpx.Response(200, content=b"x" * (ffc.MAX_BYTES * 2))

    real = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    code, body = ffc.http_fetch("https://example.test/x")
    assert code == 200
    assert ffc.MAX_BYTES < len(body) <= ffc.MAX_BYTES * 2
    assert seen["ua"] == ffc.CLIENT_NAME
    assert "python" not in seen["ua"].lower()
