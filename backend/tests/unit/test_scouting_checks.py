"""The two measurements behind the scouting report, end to end on tiny corpora."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick, write_drafts
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.models import AdpNoiseModel, save_model
from ontheclock.scouting import early_check, repeatability
from tests.prediction_helpers import write_sleeper_models

TEAMS, ROUNDS = 8, 6
CYCLE = [Position.RB, Position.WR, Position.QB, Position.TE, Position.K, Position.DEF]


def league_draft(season: str, managers: list[str], *, ids: int = 5000) -> CorpusDraft:
    """A finished 8-team snake draft: the best ADP left at every pick (ids 5000, ...),
    each team rotating its positions from its own start."""
    picks: list[CorpusPick] = []
    for round_no in range(1, ROUNDS + 1):
        order = range(1, TEAMS + 1) if round_no % 2 else range(TEAMS, 0, -1)
        for team in order:
            number = len(picks) + 1
            picks.append(
                CorpusPick(
                    pick_no=number,
                    round=round_no,
                    team=team,
                    player_id=str(ids + number - 1),
                    position=CYCLE[(team + round_no) % len(CYCLE)],
                    nfl_team="KC",
                )
            )
    return CorpusDraft(
        platform="sleeper",
        draft_hash=f"{managers[0]}-{season}",
        league_hash=f"{managers[0]}-{season}",
        season=season,
        draft_type=DraftType.SNAKE,
        league_kind=LeagueKind.REDRAFT,
        teams=TEAMS,
        rounds=ROUNDS,
        ppr=1.0,
        roster_slots={
            RosterSlot.QB: 1,
            RosterSlot.RB: 1,
            RosterSlot.WR: 1,
            RosterSlot.TE: 1,
            RosterSlot.K: 1,
            RosterSlot.DEF: 1,
        },
        team_managers={slot: managers[slot - 1] for slot in range(1, TEAMS + 1)},
        picks=tuple(picks),
    )


def leagues(seasons: list[str], count: int) -> list[CorpusDraft]:
    return [
        league_draft(season, [f"L{n}m{i}" for i in range(TEAMS)])
        for n in range(count)
        for season in seasons
    ]


def test_the_repeatability_table_is_printed_and_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    corpus = tmp_path / "corpus"
    write_drafts(corpus, leagues(["2024", "2025", "2026"], 6))
    out = tmp_path / "table.json"
    assert repeatability.main(["--corpus", str(corpus), "--json", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Drafts read 18, usable 18" in printed
    assert "History: 1 season. League pairs 12" in printed
    assert "History: 2 seasons (averaged). League pairs 6" in printed
    table = json.loads(out.read_text())
    assert table["min_r"] == repeatability.MIN_R
    keys = {row["key"] for row in table["tables"]["1"]}
    assert {"first_k", "first_def", "adp_gap", repeatability.TEAMS_KEY} <= keys


def test_the_early_pick_check_scores_three_versions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    models = write_sleeper_models(tmp_path / "models")
    book = AdpBook.from_dict(json.loads((models / "adp.json").read_text()))
    (table,) = book.tables.values()
    book.tables = {key: table.model_copy(update={"key": key}) for key in ("2026/ppr", "2027/ppr")}
    (models / "adp.json").write_text(json.dumps(book.to_dict()))
    save_model(AdpNoiseModel(), models / "baseline.json")
    info = {"test_season": "2027", "max_rounds": 22, "min_teams": 8, "max_teams": 16}
    (models / "report.json").write_text(json.dumps({"info": info}))
    corpus = tmp_path / "corpus"
    write_drafts(corpus, leagues(["2026", "2027"], 12))
    args = ["--corpus", str(corpus), "--models", str(models), "--runs", "50"]
    assert early_check.main([*args, "--max-drafts", "3"]) == 0
    printed = capsys.readouterr().out
    assert "Test season 2027: 3 drafts with last season's league draft" in printed
    for version in ("model + history", "model, no history", "ADP only"):
        assert f"| {version} |" in printed
    assert "Brier model + history - ADP only:" in printed
    assert "Shown shares, said -> real, ADP only:" in printed
