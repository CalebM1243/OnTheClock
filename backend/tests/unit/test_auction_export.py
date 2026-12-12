"""``predict auctions``: the auction drafts of a corpus, with their prices."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ontheclock import cli
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.prediction.auction_export import export_auctions, summary
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick, write_drafts


def draft(draft_hash: str, *, auction: bool = True, league: str | None = "l1") -> CorpusDraft:
    return CorpusDraft(
        platform="sleeper",
        draft_hash=draft_hash,
        league_hash=league,
        season="2026",
        start_week="2026-W34",
        draft_type=DraftType.AUCTION if auction else DraftType.SNAKE,
        league_kind=LeagueKind.REDRAFT if league else LeagueKind.MOCK,
        teams=2,
        rounds=1,
        ppr=1.0,
        roster_slots={RosterSlot.QB: 1},
        auction_budget=200 if auction else None,
        team_managers={1: "a", 2: "b"},
        picks=(
            CorpusPick(
                pick_no=1, round=1, team=1, player_id="p1", position=Position.QB,
                amount=150 if auction else None,
            ),
            CorpusPick(
                pick_no=2, round=1, team=2, player_id="p2", amount=50 if auction else None,
                is_keeper=True,
            ),
        ),
    )  # fmt: skip


def test_only_auctions_once_each() -> None:
    kept, total = export_auctions([draft("a"), draft("s", auction=False), draft("a")])
    assert total == 3
    assert [d["draft_hash"] for d in kept] == ["a"]
    (one,) = kept
    assert one["picks"] == [[1, 1, "p1", "QB", 150, False], [2, 2, "p2", None, 50, True]]
    assert one["roster_slots"] == {"QB": 1}
    assert (one["mock"], one["budget"], one["league_kind"]) == (False, 200, "redraft")


def test_summary_counts_money_spent_without_keepers() -> None:
    kept, total = export_auctions([draft("a"), draft("m", league=None)])
    lines = summary(kept, total)
    assert lines[0] == "2 drafts, 2 auctions"
    assert "  2026 league: 1" in lines
    assert "  2026 mock: 1" in lines
    assert lines[-1] == "money spent / all budgets: median 38%, range 38% to 38%"
    assert summary([], 5) == ["5 drafts, 0 auctions"]


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    corpus = tmp_path / "corpus"
    write_drafts(corpus, [draft("a"), draft("s", auction=False)])
    out = tmp_path / "out" / "auctions.json"
    assert cli.main(["predict", "auctions", "--corpus", str(corpus), "--out", str(out)]) == 0
    assert "2 drafts, 1 auctions" in capsys.readouterr().out
    written = json.loads(out.read_text())
    assert written["corpus"] == "corpus"
    assert [d["draft_hash"] for d in written["drafts"]] == ["a"]
    with pytest.raises(SystemExit, match="already exists"):
        cli.main(["predict", "auctions", "--corpus", str(corpus), "--out", str(out)])
