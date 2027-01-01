"""Average-pick tables too short for a draft: named by a training run, and not put on the
server unless the request says so. In December 2026 such tables went live unnoticed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from ontheclock import models_cli
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.pipeline import PipelineResult
from ontheclock.prediction.tablecheck import MIN_DRAFTS, MIN_PLAYERS, short_tables
from tests.prediction_helpers import make_table
from tests.unit.test_model_upload import (
    NOW,
    FakeServer,
    done,
    lose_disk,
    no_replayed_drafts,  # noqa: F401  (a fixture)
    request,
    write_models,
)


def book(**sizes: int) -> AdpBook:
    keys = {name.replace("_", "/").removeprefix("s"): size for name, size in sizes.items()}
    return AdpBook(
        {
            key: make_table(size, key=key).model_copy(update={"drafts": 1000})
            for key, size in keys.items()
        }
    )


def test_a_table_a_draft_would_empty_is_named() -> None:
    said = short_tables(book(s2026=266, s2026_ppr=MIN_PLAYERS, s2026_half=MIN_PLAYERS - 1))
    assert len(said) == 1
    assert said[0].startswith("2026/half has 223 players")


def test_only_the_newest_season_counts_and_a_rare_format_may_be_thin() -> None:
    tables = book(s2025=100, s2026=266, s2026_std=150)
    rare = tables.tables["2026/std"].model_copy(update={"drafts": MIN_DRAFTS - 1})
    assert short_tables(AdpBook({**tables.tables, "2026/std": rare})) == []
    assert short_tables(AdpBook({})) == []


def test_a_table_that_lost_a_quarter_of_its_players_is_named() -> None:
    before = book(s2026=400)
    assert short_tables(book(s2026=300), before) == []
    assert short_tables(book(s2026=299), before) == ["2026 has 299 players, it had 400"]


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("FAKE_SERVER_DIR", str(tmp_path / "server"))
    folder = tmp_path / "data"
    write_models(folder / "models-good")
    write_models(folder / "models-short", size=180)
    for name in ("models-good", "models-short"):
        path = folder / name / "adp.json"
        tables: dict[str, Any] = json.loads(path.read_text())
        tables["2027"]["drafts"] = 1000
        path.write_text(json.dumps(tables))
    (folder / "promote").mkdir()
    return folder


def test_promote_refuses_short_tables_unless_the_request_says_so(data: Path) -> None:
    server = FakeServer()
    request(data, "p1", models="models-short")
    assert models_cli.promote(server, data) == 1  # type: ignore[arg-type]
    assert server.uploads == 0
    record = done(data, "p1")
    assert record["status"] == "refused"
    assert "2027 has 180 players" in record["message"]
    request(data, "p2", models="models-short", short_tables=True)
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    assert server.uploads == 1


def test_the_request_field_must_be_true_or_false(data: Path) -> None:
    request(data, "p1", models="models-short", short_tables="yes")
    assert models_cli.promote(FakeServer(), data) == 1  # type: ignore[arg-type]
    assert "true or false" in done(data, "p1")["message"]


def test_a_push_compares_with_the_folder_sent_before(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    server = FakeServer()
    write_models(data / "models-long", size=400)
    assert models_cli.push(server, data / "models-long") == 0  # type: ignore[arg-type]
    assert models_cli.push(server, data / "models-good") == 1  # type: ignore[arg-type]
    assert "2027 has 260 players, it had 400" in capsys.readouterr().err
    good = data / "models-good"
    # Only its tables differ from the live folder, which would ask for a large run.
    assert models_cli.push(server, good, allow_short=True, skip_replay=True) == 0  # type: ignore[arg-type]


def test_a_lost_server_gets_its_folder_back_whatever_its_tables(data: Path) -> None:
    server = FakeServer()
    request(data, "p1", models="models-short", short_tables=True)
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    lose_disk(server)
    assert models_cli.resend(server, data, NOW) == 0  # type: ignore[arg-type]
    assert server.uploads == 2


def test_the_training_report_warns() -> None:
    line = "2026/half has 210 players, a draft can take 224"
    result = PipelineResult.__new__(PipelineResult)
    object.__setattr__(result, "scores", {})
    object.__setattr__(result, "comparisons", [])
    object.__setattr__(result, "corrections", [])
    object.__setattr__(result, "info", {"short_adp_tables": [line]})
    assert f"WARNING, average-pick table too short: {line}" in result.report()
