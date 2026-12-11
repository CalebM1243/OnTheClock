from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from ontheclock import cli
from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.domain.enums import Position
from ontheclock.research import cli as research_cli
from ontheclock.research.costs import LIST_PRICES, dollars
from ontheclock.research.plan import DEFAULT_CRITERIA, ResearchSettings, build_plan, estimate
from ontheclock.research.players import players_from_rows
from ontheclock.research.store import ResearchStore
from tests.research_helpers import NOW, SEASON, TODAY, pack_for, player

TEAMS = ("KC", "BUF", "DAL")
POSITIONS = ("RB", "WR", "QB", "TE")
REAL_TODAY = research_cli._today


def payload(players: int) -> list[dict[str, object]]:
    """Made-up rows in the shape of Sleeper's season projections."""
    rows: list[dict[str, object]] = []
    for n in range(1, players + 1):
        rows.append(
            {
                "player_id": str(n),
                "stats": {"adp_ppr": float(n), "adp_std": float(players + 1 - n)},
                "player": {
                    "first_name": "First",
                    "last_name": f"Last{n}",
                    "position": POSITIONS[n % len(POSITIONS)],
                    "team": TEAMS[n % len(TEAMS)],
                },
            }
        )
    rows.append(
        {
            "player_id": "KC",
            "stats": {"adp_ppr": 2.5},
            "player": {"first_name": "Kansas City", "last_name": "Chiefs", "position": "DEF"},
        }
    )
    rows.append({"player_id": "9000", "stats": {"adp_ppr": 999.0}, "player": {"position": "RB"}})
    return rows


@pytest.fixture
def projections(tmp_path: Path) -> Path:
    path = tmp_path / "projections.json"
    path.write_text(json.dumps(payload(12)), encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(research_cli, "_today", lambda: TODAY)


def plan_command(projections: Path, cache: Path, *more: str) -> list[str]:
    return [
        "research",
        "plan",
        "--projections",
        str(projections),
        "--season",
        SEASON,
        "--dir",
        str(cache),
        *more,
    ]


def test_plan_prints_the_calls_and_what_they_would_cost(
    projections: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cache = tmp_path / "cache"
    assert cli.main(plan_command(projections, cache, "--top", "10")) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"research plan for {SEASON}: 10 players"
    assert out[1] == "  already cached: 0 source packs, 0 findings"
    assert out[2] == "calls:"
    # 10 players on 3 teams: a source pack each, one team call per team, six judged
    # criteria each (the seventh, scheme, is the team call).
    assert out[3].split()[:2] == ["gather", "10"]
    assert out[3].endswith("claude-haiku-5-5")
    assert out[4].split()[:2] == ["team", "3"]
    assert out[5].split()[:2] == ["judge", "60"]
    assert out[5].endswith("claude-haiku-5-5, claude-sonnet-5-5")
    assert out[6].split()[:2] == ["escalate", "3"]
    assert out[6].endswith("(a guess; at most 20)")
    assert out[7] == "  web searches: about 80, at most 160"
    # The printed price is the estimate's own number, not a second sum.
    settings = ResearchSettings(season=SEASON)
    players = [player(n, TEAMS[n % 3], Position(POSITIONS[n % 4])) for n in range(1, 11)]
    cost = estimate(
        build_plan(players, ResearchStore(cache), settings, TODAY), LIST_PRICES, settings
    )
    assert (
        out[8] == f"expected cost: about {dollars(cost.expected)} at list prices read on 2026-12-11"
    )
    assert "guesses until a paid pilot" in out[9]
    assert out[10].endswith(f"was retried: {dollars(cost.ceiling)}")
    room = (cost.expected + cost.largest_call).quantize(Decimal("0.01"), rounding="ROUND_CEILING")
    assert room >= cost.expected + cost.largest_call
    assert out[11].startswith(f"a cap of ${room} or more")
    assert out[-1] == "nothing was called and nothing was spent"
    assert len(out) == 13
    # Planning only reads: it does not even make the cache folder.
    assert not cache.exists()


def test_plan_takes_the_top_players_by_the_chosen_draft_position(
    projections: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = STAT_ROWS.validate_python(json.loads(projections.read_text()))
    assert [p.player_id for p in players_from_rows(rows, top=2, adp_key="adp_std")] == [
        "sleeper:12",
        "sleeper:11",
    ]
    assert (
        cli.main(plan_command(projections, tmp_path / "c", "--top", "2", "--adp", "adp_std")) == 0
    )
    out = capsys.readouterr().out
    assert "2 players" in out
    # Players 12 and 11 are on two different teams: two team calls.
    assert [line.split()[:2] for line in out.splitlines() if line.startswith("  team")] == [
        ["team", "2"]
    ]
    # Asking for more players than the payload has takes the ones it has.
    assert cli.main(plan_command(projections, tmp_path / "c", "--top", "500")) == 0
    assert "12 players" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("cap", "verdict"),
    [
        ("0", "a cap of $0.00 is under the expected cost: a run would not start"),
        ("$0.05", "a cap of $0.05 is under the expected cost: a run would not start"),
        ("AT", "a cap of {at} may stop a run a few calls short"),
        ("COMFORTABLE", "a cap of {comfortable} covers the expected cost"),
        ("1000", "a cap of $1000.00 covers the expected cost"),
    ],
)
def test_plan_says_what_a_cap_would_do(
    projections: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    cap: str,
    verdict: str,
) -> None:
    settings = ResearchSettings(season=SEASON)
    players = [player(n, TEAMS[n % 3], Position(POSITIONS[n % 4])) for n in range(1, 3)]
    cost = estimate(
        build_plan(players, ResearchStore(tmp_path / "c"), settings, TODAY), LIST_PRICES, settings
    )
    # Whole cents at or above each edge, so the printed amount is the amount compared.
    at = cost.expected.quantize(Decimal("0.01"), rounding="ROUND_CEILING")
    comfortable = (cost.expected + cost.largest_call).quantize(
        Decimal("0.01"), rounding="ROUND_CEILING"
    )
    assert at < comfortable
    given = {"AT": str(at), "COMFORTABLE": str(comfortable)}.get(cap, cap)
    assert cli.main(plan_command(projections, tmp_path / "c", "--top", "2", "--cap", given)) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[-2] == verdict.format(at=f"${at}", comfortable=f"${comfortable}")
    assert out[-1] == "nothing was called and nothing was spent"


def test_plan_counts_what_is_cached_and_who_is_left_out(
    projections: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cache = tmp_path / "cache"
    store = ResearchStore(cache)
    one = player(1, TEAMS[1], Position(POSITIONS[1]))
    store.save_pack(pack_for(one, gathered_at=NOW))
    before = sorted(str(path) for path in cache.rglob("*"))
    assert cli.main(plan_command(projections, cache, "--top", "3")) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[1] == "  already cached: 1 source packs, 0 findings"
    assert [line.split()[:2] for line in out if line.startswith("  gather")] == [["gather", "2"]]
    assert sorted(str(path) for path in cache.rglob("*")) == before


def test_plan_reads_the_cache_under_data_unless_told_otherwise(
    projections: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # data/ is ignored by git, so a cache in the default place cannot be committed.
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    ResearchStore(Path("data/research")).save_pack(
        pack_for(player(1, TEAMS[1], Position(POSITIONS[1])), gathered_at=NOW)
    )
    command = ["research", "plan", "--projections", str(projections), "--season", SEASON]
    assert cli.main(command) == 0
    assert "already cached: 1 source packs" in capsys.readouterr().out
    assert [path.name for path in work.iterdir()] == ["data"]


def test_plan_with_everything_cached_has_nothing_to_do(
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = ResearchSettings(season=SEASON)
    plan = build_plan([], ResearchStore(Path("unused")), settings, TODAY)
    text = research_cli.describe(plan, estimate(plan, LIST_PRICES, settings), LIST_PRICES, None)
    assert text.splitlines() == [
        f"research plan for {SEASON}: 0 players",
        "  already cached: 0 source packs, 0 findings",
        "nothing to do: everything is cached",
    ]


def test_plan_without_an_escalating_criterion_lists_no_escalations(tmp_path: Path) -> None:
    criteria = tuple(spec for spec in DEFAULT_CRITERIA if not spec.escalates)
    settings = ResearchSettings(season=SEASON, criteria=criteria)
    plan = build_plan([player(1, "KC", Position.RB)], ResearchStore(tmp_path), settings, TODAY)
    text = research_cli.describe(plan, estimate(plan, LIST_PRICES, settings), LIST_PRICES, None)
    assert "escalate" not in text
    assert [line.split()[0] for line in text.splitlines()[3:6]] == ["gather", "team", "judge"]


def test_plan_names_players_it_leaves_out(tmp_path: Path) -> None:
    settings = ResearchSettings(season=SEASON)
    players = [player(1, "KC", Position.RB), player(2, "KC", Position.K)]
    plan = build_plan(players, ResearchStore(tmp_path), settings, TODAY)
    text = research_cli.describe(plan, estimate(plan, LIST_PRICES, settings), LIST_PRICES, None)
    left_out = [line for line in text.splitlines() if line.startswith("  left out")]
    assert len(left_out) == 1
    assert left_out[0].startswith("  left out: 1 (")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        (["--season", "27"], "cannot plan research"),
        (["--top", "0"], "--top must be between 1 and 1000"),
        (["--top", "1001"], "--top must be between 1 and 1000"),
        (["--cap", "lots"], "--cap must be an amount in dollars, not 'lots'"),
        (["--cap", "-1"], "--cap must be an amount of 0 or more"),
        (["--cap", "NaN"], "--cap must be an amount of 0 or more"),
        (["--cap", "Infinity"], "--cap must be an amount of 0 or more"),
    ],
)
def test_plan_refuses_settings_that_make_no_sense(
    projections: Path, tmp_path: Path, changes: list[str], message: str
) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(plan_command(projections, tmp_path / "c", *changes))
    assert message in str(stopped.value)
    assert not (tmp_path / "c").exists()


@pytest.mark.parametrize(
    "content",
    [b"not json", b"\xff\xfe\x00", b'{"a": 1}', b'[{"stats": {}}]', b"[1, 2]"],
)
def test_plan_refuses_a_file_that_is_not_a_projections_payload(
    tmp_path: Path, content: bytes
) -> None:
    path = tmp_path / "bad.json"
    path.write_bytes(content)
    with pytest.raises(SystemExit) as stopped:
        cli.main(plan_command(path, tmp_path / "c"))
    assert str(stopped.value) == f"cannot read {path}: it is not a projections payload"


def test_plan_refuses_a_file_it_cannot_read_or_that_is_too_large(
    projections: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = tmp_path / "missing.json"
    with pytest.raises(SystemExit) as stopped:
        cli.main(plan_command(missing, tmp_path / "c"))
    assert str(stopped.value) == f"cannot read {missing}: No such file or directory"
    monkeypatch.setattr(research_cli, "MAX_PAYLOAD_BYTES", 10)
    with pytest.raises(SystemExit) as stopped:
        cli.main(plan_command(projections, tmp_path / "c"))
    assert str(stopped.value) == f"{projections} is too large to be a projections file"


def test_plan_refuses_a_payload_with_no_drafted_players(tmp_path: Path) -> None:
    path = tmp_path / "undrafted.json"
    path.write_text(json.dumps(payload(0)), encoding="utf-8")
    with pytest.raises(SystemExit) as stopped:
        cli.main(plan_command(path, tmp_path / "c"))
    assert str(stopped.value) == f"{path} lists no drafted players (adp_ppr)"


def test_today_is_the_utc_date() -> None:
    before = datetime.now(UTC).date()
    today = REAL_TODAY()
    assert before <= today <= datetime.now(UTC).date()
