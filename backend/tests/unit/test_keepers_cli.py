"""``ontheclock keepers fit``: its arguments and which drafts it fits and checks on
(made-up drafts and projections, no real league)."""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import pytest

from ontheclock.domain.enums import DraftType, LeagueKind
from ontheclock.prediction.corpus import CorpusDraft, write_drafts
from ontheclock.recommend import keepers_cli
from tests.prediction_helpers import make_draft
from tests.unit.test_keeper_odds import _rows


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    keepers_cli.add_parser(parser.add_subparsers(dest="group"))
    return parser


def test_fit_needs_a_corpus_projections_and_a_test_season() -> None:
    parser = _parser()
    full = ["keepers", "fit", "--corpus", "c", "--projections", "2026=p.json", "--test", "2026"]
    args = parser.parse_args(full)
    assert (args.corpus, args.projections, args.stats, args.test, args.seed) == (
        Path("c"),
        ["2026=p.json"],
        [],
        "2026",
        0,
    )
    for flag in ("--corpus", "--projections", "--test"):
        at = full.index(flag)
        with pytest.raises(SystemExit):
            parser.parse_args(full[:at] + full[at + 2 :])
    with pytest.raises(SystemExit):
        parser.parse_args(["keepers"])


def test_fit_refuses_a_missing_corpus(tmp_path: Path) -> None:
    projections = tmp_path / "p.json"
    projections.write_text("[]")
    args = argparse.Namespace(
        corpus=tmp_path / "nowhere",
        projections=[f"2026={projections}"],
        stats=[],
        test="2026",
        seed=0,
    )
    with pytest.raises(SystemExit, match="does not exist"):
        keepers_cli.run(args)


def _drafts(season: str, count: int, rng: random.Random, **kwargs: object) -> list[CorpusDraft]:
    out = []
    for d in range(count):
        order = [f"{7000 + n}" for n in range(40)]
        for _ in range(10):
            i = rng.randrange(39)
            order[i], order[i + 1] = order[i + 1], order[i]
        out.append(
            make_draft(
                [(pid, None) for pid in order],
                teams=4,
                rounds=10,
                draft_hash=f"{season}-{kwargs.get('draft_type', 'snake')}-{d}",
                season=season,
                league_kind=LeagueKind.KEEPER,
                keepers=frozenset({9, 14}),
                **kwargs,  # type: ignore[arg-type]
            )
        )
    return out


def test_fit_splits_the_seasons_with_projections_into_fit_and_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rng = random.Random(4)  # noqa: S311 - made-up drafts, not secrets
    drafts = (
        _drafts("2025", 6, rng)
        + _drafts("2026", 3, rng)
        + _drafts("2024", 2, rng)  # no projections for 2024: not used
        + _drafts("2025", 1, rng, draft_type=DraftType.LINEAR)  # not a snake: not used
    )
    write_drafts(tmp_path / "corpus", drafts)
    files = []
    for season in ("2025", "2026"):
        path = tmp_path / f"projections-{season}.json"
        path.write_text(json.dumps(_rows(season, 0.0)))
        files.append(f"{season}={path}")
    args = argparse.Namespace(
        corpus=tmp_path / "corpus", projections=files, stats=[], test="2026", seed=0
    )
    assert keepers_cli.run(args) == 0
    out = capsys.readouterr().out
    assert out.startswith("Fitted on 6 drafts, checked on 3 (2026).")
    assert "2. The best player left in keeper leagues:" in out
    assert "3. Kept players" not in out
