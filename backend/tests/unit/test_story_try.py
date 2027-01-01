"""``ontheclock story try`` against a fake API: nothing here reaches a model or costs money."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from ontheclock.cli import main
from ontheclock.research.costs import LIST_PRICES
from ontheclock.story.try_out import MODELS, WEEKS, made_up_weeks, try_out
from ontheclock.story.writer import LIMITS
from tests.anthropic_fake import FakeApi
from tests.unit.test_story_writer import good, one_bad_game


def test_the_made_up_weeks_are_ten_full_weeks() -> None:
    weeks = made_up_weeks()
    assert [w.week for w in weeks] == list(range(1, WEEKS + 1))
    assert {len(w.games) for w in weeks} == {5}


async def test_it_keeps_each_text_and_counts_what_failed_and_cost(tmp_path: Path) -> None:
    api = FakeApi(good, one_bad_game, counted=5000)
    [tally] = await try_out(api.sdk(), tmp_path, models=[MODELS[0]], weeks=2, cap=Decimal(1))
    assert (tally.weeks, tally.failed, tally.errors) == (2, 1, 0)
    assert tally.cost > 0
    kept = sorted(p.name for p in tmp_path.joinpath(MODELS[0]).glob("*.md"))
    assert kept == ["week-01-roast.md", "week-02-friendly.md"]
    assert "Monday" in tmp_path.joinpath(MODELS[0], kept[1]).read_text(encoding="utf-8")
    assert "1 of" in tmp_path.joinpath("SUMMARY.txt").read_text(encoding="utf-8")


async def test_a_request_that_could_pass_the_cap_is_not_sent(tmp_path: Path) -> None:
    api = FakeApi(counted=5000)
    cap = LIST_PRICES.ceiling(MODELS[0], LIMITS) / 2
    [tally] = await try_out(api.sdk(), tmp_path, models=[MODELS[0]], weeks=2, cap=cap)
    assert tally.weeks == 0
    assert tally.cost == 0


def test_the_command_sends_nothing_without_yes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["story", "try", "--out", str(tmp_path / "x")]) == 0
    assert "Nothing sent" in capsys.readouterr().out
    assert not (tmp_path / "x").exists()


def test_the_command_needs_a_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="ANTHROPIC_API_KEY"):
        main(["story", "try", "--out", str(tmp_path), "--yes"])
