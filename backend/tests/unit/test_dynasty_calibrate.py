"""Matching the dynasty value's weight and horizon to startup ADP (dynasty/calibrate.py)."""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

import pytest

from ontheclock import cli
from ontheclock.domain.enums import Position
from ontheclock.domain.models import ScoringSettings
from ontheclock.dynasty.aging import FLAT, AgeCurves, Curve
from ontheclock.dynasty.calibrate import (
    PROJECTION_ROWS,
    agreement_of,
    calibrate,
    candidates_from,
    market_order,
    starters_for,
)
from ontheclock.dynasty.rank import Candidate, DynastyModel
from ontheclock.prediction.adp import AdpEntry, AdpTable

FALL = Curve(peak=25.0, level=0.0, rise=0.0, fall=math.log(0.8))
CURVES = AgeCurves(curves={"RB": FALL, "WR": FLAT}, until=2024, pairs=0)


def entry(player_id: str, position: Position | None, adp: float) -> AdpEntry:
    return AdpEntry(player_id=player_id, position=position, adp=adp, sd=1.0, drafted_share=1.0)


def test_market_order_keeps_the_positions_and_the_top() -> None:
    table = AdpTable(
        key="startup/2025/ppr",
        drafts=50,
        entries=(
            entry("sleeper:3", Position.WR, 3.0),
            entry("1", Position.RB, 1.0),
            entry("2", Position.K, 2.0),
            entry("4", None, 2.5),
            entry("5", Position.RB, 5.0),
            entry("6", Position.TE, 6.0),
        ),
    )
    assert market_order(table, ("RB", "WR", "TE"), 3) == [("1", "RB"), ("3", "WR"), ("5", "RB")]
    with pytest.raises(ValueError, match="top"):
        market_order(table, ("RB",), 2)


def test_agreement_overall_and_within_each_position() -> None:
    market = [("a", "RB"), ("b", "RB"), ("c", "RB"), ("x", "WR"), ("y", "WR")]
    # Backs in the market's order, receivers swapped; "z" is not in the market.
    overall, by_position, players = agreement_of(["z", "a", "y", "b", "c", "x"], market)
    assert by_position == {"RB": 1.0}  # only 2 receivers: no number for them
    assert players == 5
    # Ours: a y b c x; the market: a b c x y. Rank gaps 0, 3, 1, 1, 1.
    assert overall == pytest.approx(1 - 6 * (0 + 9 + 1 + 1 + 1) / (5 * 24))


def test_calibrate_finds_the_market_that_looks_ahead() -> None:
    # The old back leads this season; a market that looks ahead takes the young first.
    candidates = [
        Candidate("old", "RB", 200.0, age=29.0),
        Candidate("young", "RB", 180.0, age=22.0),
        Candidate("wr", "WR", 150.0, age=25.0),
        Candidate("wr2", "WR", 140.0, age=25.0),
    ]
    market = [("young", "RB"), ("old", "RB"), ("wr", "WR"), ("wr2", "WR")]
    model = DynastyModel(CURVES)
    bars = {"RB": 100.0, "WR": 100.0}
    fits = calibrate(candidates, market, model, bars, season=2025, weights=(0.5, 1.0))
    assert len(fits) == 16
    best = fits[0]
    assert best.horizon > 1
    assert best.agreement == 1.0
    # Ties go to the plainer pair: the shortest horizon, then the lowest weight.
    tied = [f for f in fits if f.agreement == best.agreement]
    assert (best.horizon, best.weight) == min((f.horizon, f.weight) for f in tied)
    now = next(f for f in fits if f.horizon == 1)
    assert now.agreement < 1.0
    with pytest.raises(ValueError, match="at least one"):
        calibrate(candidates, market, model, bars, season=2025, weights=())
    with pytest.raises(ValueError, match="age curves"):
        calibrate(candidates, market, model, bars, season=2024)


def test_starters_for_a_lineup() -> None:
    assert starters_for(12, superflex=False) == {"QB": 12, "RB": 30, "WR": 42, "TE": 12}
    assert starters_for(10, superflex=True)["QB"] == 20


def write_inputs(tmp_path: Path) -> list[str]:
    """A tiny world: 2025 projections, stats 2018-2024, a player list and a startup
    table where the market takes young backs first."""
    births = {}
    projections = []
    for n in range(40):
        pid = str(n)
        position = ("RB", "WR", "QB", "TE")[n % 4]
        births[pid] = date(1993 + n % 10, 1, 1)
        projections.append(
            {
                "player_id": pid,
                "season": "2025",
                "stats": {"pts_std": 200 - 4 * n, "rec": 0},
                "player": {"position": position, "first_name": "P", "last_name": pid},
            }
        )
    # A kicker is projected but never ranked: no lineup bar for him.
    projections.append(
        {
            "player_id": "99",
            "season": "2025",
            "stats": {"pts_std": 500},
            "player": {"position": "K", "first_name": "K", "last_name": "99"},
        }
    )
    proj = tmp_path / "proj.json"
    proj.write_text(json.dumps(projections))
    stats = tmp_path / "stats"
    stats.mkdir()
    for season in range(2018, 2025):
        rows = [
            {
                "player_id": str(n),
                "stats": {"pts_ppr": 200 - 4 * n + (season - 2018) * 2, "gp": 17},
                "player": {"position": ("RB", "WR", "QB", "TE")[n % 4]},
            }
            for n in range(40)
        ]
        (stats / f"stats-{season}.json").write_text(json.dumps(rows))
    players = tmp_path / "players.json"
    players.write_text(
        json.dumps({pid: {"birth_date": b.isoformat()} for pid, b in births.items()})
    )
    adp = tmp_path / "adp"
    order = sorted(range(40), key=lambda n: (-births[str(n)].year, n))
    AdpTable(
        key="startup/2025/ppr",
        drafts=30,
        entries=tuple(
            entry(str(n), Position(("RB", "WR", "QB", "TE")[n % 4]), float(place + 1))
            for place, n in enumerate(order)
        ),
    ).save(adp / "startup-2025-ppr.json")
    return [
        "dynasty",
        "calibrate",
        "--adp",
        str(adp),
        "--season",
        "2025",
        "--projections",
        str(proj),
        "--stats",
        str(stats),
        "--players",
        str(players),
        "--top",
        "30",
        "--show",
        "2",
    ]


def test_the_calibrate_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = write_inputs(tmp_path)
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "no earlier rookie-draft tables" in out
    assert "startup/2025/ppr: 30 drafts; top 30 market players" in out
    assert "curves to 2024; rookie map off" in out
    assert "<- this season only" in out
    assert cli.main([*args, "--no-spread", "--no-rookie-map"]) == 0
    out = capsys.readouterr().out
    assert "spread off" in out
    assert "rookie-draft" not in out
    # Earlier rookie drafts fit a rookie map; this season's rookie draft gives the ADP.
    adp = tmp_path / "adp"
    for season in (2023, 2025):
        AdpTable(
            key=f"rookie/{season}/ppr",
            drafts=30,
            entries=tuple(entry(str(n), Position.RB, float(n + 1)) for n in range(0, 40, 4)),
        ).save(adp / f"rookie-{season}-ppr.json")
    assert cli.main(args) == 0
    assert "rookie map to 2024" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="no startup-veterans table"):
        cli.main([*args, "--veterans"])
    with pytest.raises(SystemExit, match="--top"):
        cli.main([*args, "--top", "2"])


def test_candidates_are_the_lineup_positions_with_their_ages() -> None:
    rows = PROJECTION_ROWS.validate_python(
        [
            {"player_id": "1", "stats": {"pts_std": 100}, "player": {"position": "RB"}},
            {"player_id": "2", "stats": {"pts_std": 300}, "player": {"position": "K"}},
            {"player_id": "3", "stats": {"pts_std": 90}, "player": {"position": "WR"}},
        ]
    )
    out = candidates_from(rows, ScoringSettings(), {"1": date(2000, 9, 1)}, {"3": 4.5}, season=2025)
    assert [(c.player_id, c.position) for c in out] == [("1", "RB"), ("3", "WR")]
    assert out[0].age == pytest.approx(25.0, abs=0.01)
    assert out[1].age is None
    assert out[1].rookie_adp == 4.5
