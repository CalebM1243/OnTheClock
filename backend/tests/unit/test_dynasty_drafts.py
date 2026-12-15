import json
from pathlib import Path

import pytest

from ontheclock import cli
from ontheclock.domain.enums import LeagueKind, Position, RosterSlot
from ontheclock.dynasty.drafts import (
    DraftKind,
    classify,
    rookie_seasons,
    rookie_share,
    split_drafts,
)
from ontheclock.prediction.adp import AdpTable
from ontheclock.prediction.corpus import write_drafts
from tests.prediction_helpers import make_draft

TWO = {RosterSlot.RB: 1, RosterSlot.WR: 1, RosterSlot.BENCH: 2}
ROOKIES = {"r1": 2025, "r2": 2025, "r3": 2025, "r4": 2025, "v1": 2018, "v2": 2020, "v3": 2022}


def draft(ids: list[str], **kwargs: object):  # type: ignore[no-untyped-def]
    options: dict[str, object] = {
        "teams": 2,
        "rounds": len(ids) // 2,
        "season": "2025",
        "league_kind": LeagueKind.DYNASTY,
        "roster_slots": TWO,
    }
    options.update(kwargs)
    return make_draft([(i, Position.WR) for i in ids], **options)  # type: ignore[arg-type]


def test_rookie_seasons_from_metadata_then_experience() -> None:
    players: dict[str, dict[str, object]] = {
        "a": {"metadata": {"rookie_year": "2019"}, "years_exp": 3},
        "b": {"years_exp": 2},
        "c": {"metadata": None, "years_exp": None},
        "d": {"metadata": {"rookie_year": ""}, "years_exp": True},
        "e": {"years_exp": -1},
        "f": {"years_exp": 0},
    }
    assert rookie_seasons(players, 2026) == {"a": 2019, "b": 2024, "f": 2026}


def test_share_counts_rookies_of_the_drafts_season_only() -> None:
    assert rookie_share(draft(["r1", "r2", "v1", "x"]), ROOKIES) == 0.5
    assert rookie_share(draft(["r1", "r2"], season="2026"), ROOKIES) == 0.0


def test_kept_players_are_set_aside() -> None:
    # The kept rookie is no pick: 0 of the 3 real picks are rookies, not 1 of 4.
    kept = draft(["r1", "v1", "v2", "v3"], keepers=frozenset({1}))
    assert rookie_share(kept, ROOKIES) == 0.0


def test_exactly_the_rookie_share_is_a_rookie_draft() -> None:
    rookies = {f"r{n}": 2025 for n in range(8)}
    eight_of_ten = draft([*rookies, "v1", "v2"])
    assert rookie_share(eight_of_ten, rookies) == 0.8
    assert classify(eight_of_ten, rookies) is DraftKind.ROOKIE


def test_kinds() -> None:
    assert classify(draft(["r1", "r2", "r3", "r4"]), ROOKIES) is DraftKind.ROOKIE
    assert classify(draft(["v1", "v2", "v3", "r1"]), ROOKIES) is DraftKind.STARTUP
    assert classify(draft(["r1", "r2", "v1", "v2"]), ROOKIES) is DraftKind.MIXED
    # A veterans' board too short to fill a lineup is no startup.
    assert classify(draft(["v1", "v2"]), ROOKIES) is DraftKind.MIXED
    redraft = draft(["v1", "v2", "v3", "r1"], league_kind=LeagueKind.REDRAFT)
    assert classify(redraft, ROOKIES) is DraftKind.NOT_DYNASTY


def test_a_room_on_dynasty_rankings_counts_as_dynasty() -> None:
    room = draft(["v1", "v2", "v3", "r1"], league_kind=LeagueKind.MOCK)
    room = room.model_copy(update={"scoring_type": "dynasty_ppr"})
    assert classify(room, ROOKIES) is DraftKind.STARTUP


def test_split_keeps_startup_and_rookie_adp_apart() -> None:
    drafts = [
        draft(["v1", "v2", "v3", "r1"], draft_hash="s1"),
        draft(["v2", "v1", "v3", "r1"], draft_hash="s2"),
        draft(["r1", "r2", "r3", "r4"], draft_hash="k1"),
        draft(["r1", "r2", "v1", "v2"], draft_hash="m1"),
        draft(["v1", "v2", "v3", "r1"], draft_hash="x1", league_kind=LeagueKind.REDRAFT),
        draft(["v1", "v2", "v3", "x"], draft_hash="kp", keepers=frozenset({1})),
    ]
    split = split_drafts(drafts, ROOKIES)
    assert split.kinds == {
        DraftKind.STARTUP: 3,
        DraftKind.ROOKIE: 1,
        DraftKind.MIXED: 1,
        DraftKind.NOT_DYNASTY: 1,
    }
    assert split.keeper_drafts == 1
    assert split.player_types[(DraftKind.STARTUP, None)] == 3
    tables = {table.key: table for table in split.tables()}
    assert set(tables) == {"startup/2025/ppr", "rookie/2025/ppr"}
    startup = tables["startup/2025/ppr"]
    assert startup.drafts == 2
    # 12-team units: v1 at picks 1 and 2 of a 2-team draft -> 6 and 12.
    assert {e.player_id: e.adp for e in startup.entries}["v1"] == 9.0
    assert split.tables(min_drafts=3) == []


def test_a_veterans_only_startup_gets_its_own_table() -> None:
    vets = draft(["v1", "v2", "v3", "x"]).model_copy(update={"platform_player_type": 2})
    split = split_drafts([vets, draft(["v1", "v2", "v3", "r1"])], ROOKIES)
    keys = [table.key for table in split.tables()]
    assert sorted(keys) == ["startup-veterans/2025/ppr", "startup/2025/ppr"]
    assert split.player_types[(DraftKind.STARTUP, 2)] == 1


def test_the_adp_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    corpus = tmp_path / "corpus"
    write_drafts(
        corpus,
        [
            draft(["v1", "v2", "v3", "r1"], draft_hash="s1"),
            draft(["r1", "r2", "r3", "r4"], draft_hash="k1"),
        ],
    )
    players = tmp_path / "players.json"
    players.write_text(
        json.dumps({k: {"metadata": {"rookie_year": str(v)}} for k, v in ROOKIES.items()})
    )
    out = tmp_path / "adp"
    base = ["dynasty", "adp", "--corpus", str(corpus), "--players", str(players)]
    assert cli.main([*base, "--snapshot", "2026", "--out", str(out), "--min-drafts", "1"]) == 0
    assert sorted(p.name for p in out.iterdir()) == [
        "rookie-2025-ppr.json",
        "startup-2025-ppr.json",
        "summary.json",
    ]
    summary = json.loads((out / "summary.json").read_text())
    assert summary["kinds"] == {"rookie": 1, "startup": 1}
    assert {"kind": "rookie", "player_type": None, "drafts": 1} in summary["player_type"]
    assert "startup: 1, rookie: 1" in capsys.readouterr().out
    rookie = AdpTable.load(out / "rookie-2025-ppr.json")
    assert [e.player_id for e in rookie.entries] == ["r1", "r2", "r3", "r4"]
    with pytest.raises(SystemExit, match="already exists"):
        cli.main([*base, "--snapshot", "2026", "--out", str(out)])
    with pytest.raises(SystemExit, match="at least 1"):
        cli.main([*base, "--snapshot", "2026", "--out", str(tmp_path / "b"), "--min-drafts", "0"])
