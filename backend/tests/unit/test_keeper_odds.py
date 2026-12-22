"""Fitting and checking the keeper calculator's numbers (``recommend/keeper_odds.py``)
and the ``keepers fit`` command, on made-up drafts and projections (no real league)."""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import numpy as np
import pytest

from ontheclock.domain.enums import LeagueKind, Position
from ontheclock.prediction.corpus import write_drafts
from ontheclock.recommend import keeper_odds as ko
from ontheclock.recommend import keepers_cli
from ontheclock.recommend.keepers import KeeperSettings, Odds, expected_best
from tests.prediction_helpers import make_draft

TRUE = Odds(sd_base=6.0, sd_rate=0.15, shift_base=1.5, shift_rate=0.03)


def test_chances_match_the_one_player_formula() -> None:
    place = np.array([1.0, 10.0, 30.0, 80.0])
    pick = np.array([3.0, 8.0, 40.0, 60.0])
    got = ko.chances(TRUE, place, pick)
    want = [TRUE.chance(float(p), int(n)) for p, n in zip(place, pick, strict=True)]
    assert got == pytest.approx(want)


def test_expected_best_sorted_matches_expected_best() -> None:
    rng = np.random.default_rng(1)
    values = np.sort(rng.uniform(-20, 200, 40))[::-1]
    chance = rng.uniform(0, 1, 40)
    want = expected_best(list(zip(values.tolist(), chance.tolist(), strict=True)))
    assert ko.expected_best_sorted(values, chance) == pytest.approx(want)


def test_fit_odds_recovers_known_odds() -> None:
    rng = np.random.default_rng(7)
    place = rng.uniform(1, 150, 60_000)
    pick = np.clip(place + rng.uniform(-40, 40, place.size), 1, None).round()
    there = (rng.uniform(size=place.size) < ko.chances(TRUE, place, pick)).astype(float)
    data = ko.Examples(place, pick, there, drafts=1)
    fitted = ko.fit_odds(data)
    assert ko.log_loss(fitted, data) <= ko.log_loss(TRUE, data) + 1e-4
    assert ko.log_loss(fitted, data) < ko.log_loss(ko.START, data)
    for at in (10.0, 60.0, 120.0):
        assert fitted.sd(at) == pytest.approx(TRUE.sd(at), rel=0.15)
    with pytest.raises(ValueError, match="no examples"):
        ko.fit_odds(ko.Examples(np.array([]), np.array([]), np.array([]), drafts=0))


def test_fit_worth_recovers_a_line() -> None:
    samples = [ko.WorthSample(1, raw, 0.8 * raw + 20) for raw in (10.0, 50.0, 90.0, 140.0)]
    assert ko.fit_worth(samples) == pytest.approx((0.8, 20.0))
    with pytest.raises(ValueError, match="too few picks"):
        ko.fit_worth(samples[:1])


def _places(n: int) -> dict[str, float]:
    return {f"p{k}": float(k) for k in range(1, n + 1)}


def test_examples_label_who_was_still_there_and_leave_keepers_out() -> None:
    # Two teams, two rounds: p1..p4 go in order; p5 is listed but never drafted.
    draft = make_draft(
        [(f"p{k}", Position.RB) for k in range(1, 5)], teams=2, keepers=frozenset({1})
    )
    data = ko.examples([draft], lambda _: _places(5))
    # Every pick 1-4 is sampled; the kept p1 is no example: 4 picks x 4 players.
    assert len(data) == 16
    assert data.drafts == 1
    assert 1.0 not in data.place
    # Still there at pick n: drafted at n or later, or never (p5).
    assert data.there.sum() == 4 + 4 + 3 + 2


def test_a_kept_player_is_never_the_best_left() -> None:
    draft = make_draft(
        [(f"p{k}", Position.RB) for k in range(1, 5)], teams=2, keepers=frozenset({1})
    )
    values = {"sleeper:p1": 100.0, "sleeper:p2": 50.0, "sleeper:p3": 40.0, "sleeper:p4": 30.0}
    samples = ko.worth_samples([draft], lambda _: _places(4), lambda _: values, TRUE)
    assert len(samples) == 4
    by_pick = sorted(samples, key=lambda s: -s.actual)
    assert by_pick[0].actual == 50.0  # not the kept p1's 100
    assert all(s.raw > 0 for s in samples)


def test_kept_checks_and_report() -> None:
    draft = make_draft(
        [(f"p{k}", Position.RB) for k in range(1, 9)],
        teams=2,
        rounds=4,
        keepers=frozenset({6, 7, 8}),
    )
    projected = {f"sleeper:p{k}": 200.0 - 10 * k for k in range(1, 9)}
    real = {f"sleeper:p{k}": 210.0 - 12 * k for k in range(1, 9)}
    checks = ko.kept_checks(
        [draft], lambda _: _places(8), lambda _: projected, lambda _: real, KeeperSettings()
    )
    assert len(checks) == 3
    # p1-p5 went at picks 1-5 and p6-p8 were kept: at p6's pick nobody un-kept is
    # left, so keeping him realized all his points.
    assert checks[0].realized == pytest.approx(real["sleeper:p6"])
    assert checks[0].naive == 0.0
    lines = ko.kept_report(checks)
    assert lines
    assert "kept players" in lines[0]
    assert ko.kept_report(checks[:2]) == ["2 kept players: too few to check"]


# ---------------------------------------------------------------- the command


def _rows(season: str, shift: float) -> list[dict[str, object]]:
    positions = ["QB", "RB", "WR", "TE"]
    return [
        {
            "player_id": f"{7000 + n}",
            "player": {
                "position": positions[n % 4],
                "first_name": "Made",
                "last_name": f"Up{n}",
                "team": "KC",
            },
            "stats": {"pts_std": 300.0 - 4 * n + shift, "rec": 30.0, "adp_ppr": float(n + 1)},
            "season": season,
        }
        for n in range(60)
    ]


def test_the_fit_command_prints_all_three_parts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rng = random.Random(3)  # noqa: S311 - made-up drafts, not secrets
    drafts = []
    for season in ("2025", "2026"):
        for d in range(8):
            order = [f"{7000 + n}" for n in range(40)]
            for _ in range(10):  # nudge the order a little each draft
                i = rng.randrange(39)
                order[i], order[i + 1] = order[i + 1], order[i]
            drafts.append(
                make_draft(
                    [(pid, None) for pid in order],
                    teams=4,
                    rounds=10,
                    draft_hash=f"{season}-{d}",
                    season=season,
                    league_kind=LeagueKind.KEEPER,
                    keepers=frozenset({9, 14}),
                )
            )
    write_drafts(tmp_path / "corpus", drafts)
    files = {}
    for season in ("2025", "2026"):
        for kind, shift in (("projections", 0.0), ("stats", -10.0)):
            path = tmp_path / f"{kind}-{season}.json"
            path.write_text(json.dumps(_rows(season, shift)))
            files[kind, season] = f"{season}={path}"
    args = argparse.Namespace(
        corpus=tmp_path / "corpus",
        projections=[files["projections", s] for s in ("2025", "2026")],
        stats=[files["stats", s] for s in ("2025", "2026")],
        test="2026",
        seed=0,
    )
    assert keepers_cli.run(args) == 0
    out = capsys.readouterr().out
    assert "Fitted on 8 drafts, checked on 8 (2026)." in out
    assert "1. Who lasts:" in out
    assert "2. The best player left in keeper leagues:" in out
    assert "3. Kept players, every season" in out


def test_the_fit_command_refuses_bad_files(tmp_path: Path) -> None:
    args = argparse.Namespace(
        corpus=tmp_path, projections=["2026=missing.json"], stats=[], test="2026", seed=0
    )
    with pytest.raises(SystemExit, match="SEASON=FILE"):
        keepers_cli.run(args)
    real = tmp_path / "p.json"
    real.write_text("[]")
    args.projections = [f"2025={real}"]
    with pytest.raises(SystemExit, match="no --projections"):
        keepers_cli.run(args)
