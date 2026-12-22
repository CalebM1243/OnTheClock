"""``news ranks`` (#652) on made-up rankings, through the command line. No network."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ontheclock.cli import main
from ontheclock.news import cli as news_cli
from ontheclock.news import ranks
from ontheclock.news.fetch import Fetcher

CUTOFF = datetime(2027, 8, 27, 23, 59, tzinfo=UTC)
WHOLE = {"QB": 20, "RB": 50, "WR": 60, "TE": 20}


def rows(scraped: str, counts: dict[str, int] | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for position, count in (counts or WHOLE).items():
        for number in range(count):
            out.append(
                {
                    "ecr_type": "ro",
                    "fp_page": "/nfl/rankings/ppr-cheatsheets.php",
                    "scrape_date": scraped,
                    "id": f"{position}{number}",
                    "pos": position,
                    "ecr": float(len(out) + 1),
                    "player": f"Made Up {position} {number}",
                }
            )
    return out


def ids_csv(path: Path, *, without: str = "") -> Path:
    lines = ["fantasypros_id,sleeper_id"]
    for position, count in WHOLE.items():
        for number in range(count + 1):
            player = f"{position}{number}"
            if player != without:
                lines.append(f"{player},{list(WHOLE).index(position) * 1000 + number + 1}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def parquet(path: Path, *tables: list[dict[str, Any]]) -> Path:
    pq.write_table(pa.Table.from_pylist([row for table in tables for row in table]), path)
    return path


@pytest.fixture(autouse=True)
def now(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(news_cli, "_now", lambda: CUTOFF + timedelta(hours=10))


def run(tmp_path: Path, source: Path | str, ids: Path | str, out: str = "ranks.json") -> int:
    args = ["news", "ranks", "--cutoff", CUTOFF.isoformat(), "--out", str(tmp_path / out)]
    return main([*args, "--source", str(source), "--ids", str(ids)])


def written(tmp_path: Path) -> dict[str, Any]:
    out: dict[str, Any] = json.loads((tmp_path / "ranks.json").read_bytes())
    return out


def test_the_newest_whole_ranking_up_to_the_cutoff_day(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # one spare QB, without a Sleeper id, on the day taken
    spare = rows("2027-08-27", WHOLE | {"QB": 21})
    source = parquet(tmp_path / "r.parquet", rows("2027-08-20"), spare, rows("2027-08-28"))
    assert run(tmp_path, source, ids_csv(tmp_path / "ids.csv", without="QB20")) == 0
    found = written(tmp_path)
    assert found["scrapeDate"] == "2027-08-27"  # never the day after the cutoff
    assert found["source"] == "r.parquet"
    assert found["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert len(found["players"]) == 150
    assert found["players"][0] == {"playerId": "1", "position": "QB", "ecr": 1.0}
    out = capsys.readouterr().out
    assert "ranks of 2027-08-27: 20 QB, 50 RB, 60 WR, 20 TE" in out
    assert "ranked without a Sleeper id: 1 (Made Up QB 20)" in out
    ranks.parse_ranks((tmp_path / "ranks.json").read_text(), CUTOFF)  # what arms reads


@pytest.mark.parametrize("position", list(WHOLE))
def test_an_incomplete_newest_ranking_falls_back(tmp_path: Path, position: str) -> None:
    short = WHOLE | {position: WHOLE[position] - 1}
    source = parquet(tmp_path / "r.parquet", rows("2027-08-13"), rows("2027-08-27", short))
    assert run(tmp_path, source, ids_csv(tmp_path / "ids.csv")) == 0
    assert written(tmp_path)["scrapeDate"] == "2027-08-13"  # 14 days is still in


@pytest.mark.parametrize("dates", [["2027-08-12"], ["2027-08-28"], []])
def test_no_ranking_in_the_window_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], dates: list[str]
) -> None:
    tables = [rows(day) for day in dates] or [rows("2027-08-27", {"QB": 1})]
    source = parquet(tmp_path / "r.parquet", *tables)
    assert run(tmp_path, source, ids_csv(tmp_path / "ids.csv")) == 1
    assert "no whole ranking dated from 2027-08-13 to 2027-08-27" in capsys.readouterr().err
    assert not (tmp_path / "ranks.json").exists()


def test_the_ranking_of_the_cutoffs_utc_day_is_taken(tmp_path: Path) -> None:
    source = parquet(tmp_path / "r.parquet", rows("2027-08-20"), rows("2027-08-28"))
    args = ["news", "ranks", "--cutoff", "2027-08-27T20:00:00-05:00"]
    args += ["--out", str(tmp_path / "ranks.json"), "--source", str(source)]
    assert main([*args, "--ids", str(ids_csv(tmp_path / "ids.csv"))]) == 0
    assert written(tmp_path)["scrapeDate"] == "2027-08-28"


def test_the_same_inputs_give_the_same_bytes(tmp_path: Path) -> None:
    source = parquet(tmp_path / "r.parquet", rows("2027-08-27"))
    ids = ids_csv(tmp_path / "ids.csv")
    assert run(tmp_path, source, ids) == 0
    assert run(tmp_path, source, ids, "again.json") == 0
    assert (tmp_path / "ranks.json").read_bytes() == (tmp_path / "again.json").read_bytes()


def test_the_published_addresses_are_fetched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bodies = {
        "db_fpecr.parquet": parquet(tmp_path / "r.parquet", rows("2027-08-27")).read_bytes(),
        "db_playerids.csv": ids_csv(tmp_path / "ids.csv").read_bytes(),
    }

    def serve(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=bodies[request.url.path.rsplit("/", 1)[-1]])

    client = httpx.Client(transport=httpx.MockTransport(serve))
    monkeypatch.setattr(news_cli, "Fetcher", lambda: Fetcher(client=client, min_interval=0))
    args = ["news", "ranks", "--cutoff", CUTOFF.isoformat(), "--out", str(tmp_path / "ranks.json")]
    assert main(args) == 0
    assert written(tmp_path)["source"] == ranks.SOURCE_URL


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("junk.parquet", "not DynastyProcess' ranks file"),
        ("missing.parquet", "No such file"),
        ("https://example.com/r.parquet", "is not a host this source may use"),
    ],
)
def test_a_bad_source_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], source: str, message: str
) -> None:
    (tmp_path / "junk.parquet").write_bytes(b"not parquet at all")
    where = source if source.startswith("https") else tmp_path / source
    assert run(tmp_path, where, ids_csv(tmp_path / "ids.csv")) == 1
    assert message in capsys.readouterr().err
    assert not (tmp_path / "ranks.json").exists()


def test_the_cutoff_must_have_passed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(news_cli, "_now", lambda: CUTOFF - timedelta(minutes=1))
    assert run(tmp_path, tmp_path / "r.parquet", tmp_path / "ids.csv") == 1
    assert "the cutoff has not passed" in capsys.readouterr().err
