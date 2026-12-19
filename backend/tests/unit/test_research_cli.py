from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import signal
import threading
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest

from ontheclock import cli
from ontheclock.adapters.sleeper.projections import STAT_ROWS
from ontheclock.domain.enums import Position
from ontheclock.research import cli as research_cli
from ontheclock.research.anthropic_client import AnthropicResearchClient
from ontheclock.research.costs import LIST_PRICES, dollars
from ontheclock.research.plan import DEFAULT_CRITERIA, ResearchSettings, build_plan, estimate
from ontheclock.research.players import players_from_rows
from ontheclock.research.store import ResearchStore
from tests.anthropic_fake import KEY, FakeApi, answer_like_a_model, failure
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
    assert out[6].split()[:2] == ["escalate", "5"]
    assert out[6].endswith("(a guess; at most 20)")
    # Every one of the 60 findings about a player is read by a checker, and some
    # are expected to be given again.
    assert out[7].split()[:2] == ["review", "60"]
    assert out[8].split()[:2] == ["revise", "30"]
    assert out[8].endswith("(a guess; at most 60)")
    assert out[9] == "  web searches: about 60, at most 160"
    # The printed price is the estimate's own number, not a second sum.
    settings = ResearchSettings(season=SEASON)
    players = [player(n, TEAMS[n % 3], Position(POSITIONS[n % 4])) for n in range(1, 11)]
    cost = estimate(
        build_plan(players, ResearchStore(cache), settings, TODAY), LIST_PRICES, settings
    )
    assert (
        out[10]
        == f"expected cost: about {dollars(cost.expected)} at list prices read on 2026-12-11"
    )
    assert "measured on ten players" in out[11]
    # Gathering is counted at the dearest rate it could be billed; what the provider
    # is likely to charge is said beside it.
    assert cost.likely < cost.expected
    assert out[12].startswith(f"  the provider's bill is likely nearer {dollars(cost.likely)}:")
    assert out[13].endswith(f"was retried: {dollars(cost.ceiling)}")
    room = (cost.expected + cost.largest_call).quantize(Decimal("0.01"), rounding="ROUND_CEILING")
    assert room >= cost.expected + cost.largest_call
    assert out[14].startswith(f"a cap of ${room} or more")
    assert out[-1] == "nothing was called and nothing was spent"
    assert len(out) == 16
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


# ------------------------------------------------------------------- research run
#
# Nothing below reaches a real model or spends anything: the SDK client the command
# would build is swapped for one wired to a scripted fake API.


def run_command(projections: Path, cache: Path, *more: str) -> list[str]:
    return [
        "research",
        "run",
        "--projections",
        str(projections),
        "--season",
        SEASON,
        "--dir",
        str(cache),
        *more,
    ]


class NoSdk:
    """Stands where the SDK client is built, for commands that must never build one."""

    def __call__(self) -> anthropic.AsyncAnthropic:
        raise AssertionError("no client may be built here: nothing is to be called")


@pytest.fixture
def no_sdk(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(research_cli, "_sdk", NoSdk())


@pytest.fixture
def current(monkeypatch: pytest.MonkeyPatch) -> None:
    """A paid run works with the real date (its packs are stamped by the real clock),
    and with prices read today."""
    monkeypatch.setattr(research_cli, "_today", REAL_TODAY)
    fresh = dataclasses.replace(LIST_PRICES, as_of=REAL_TODAY())
    monkeypatch.setattr(research_cli, "LIST_PRICES", fresh)


def wire(monkeypatch: pytest.MonkeyPatch, api: FakeApi, api_key: str | None = KEY) -> None:
    monkeypatch.setattr(research_cli, "_sdk", lambda: api.sdk(api_key))


def waits(monkeypatch: pytest.MonkeyPatch, sleep: Callable[[float], Awaitable[None]]) -> None:
    """Give the run's model client this wait in place of a real sleep (it waits when
    the API turns a request away for rate)."""

    def build(sdk: anthropic.AsyncAnthropic) -> AnthropicResearchClient:
        return AnthropicResearchClient(sdk, sleep=sleep)

    monkeypatch.setattr(research_cli, "AnthropicResearchClient", build)


def model_that_answers(**kwargs: Any) -> FakeApi:
    return FakeApi(*[answer_like_a_model] * 400, counted=2000, **kwargs)


@pytest.mark.parametrize(
    ("today", "under_way"),
    [
        (date(2027, 8, 31), False),
        (date(2027, 9, 1), True),
        (date(2027, 12, 11), True),
        (date(2028, 1, 15), True),
        (date(2028, 1, 16), False),
        (date(2027, 3, 1), False),
    ],
)
def test_a_run_during_the_season_says_what_research_is_for(
    projections: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    no_sdk: None,
    today: date,
    under_way: bool,
) -> None:
    # The pilot was run in December: its judges weighed that week's injury report
    # against a projection of the whole season.
    monkeypatch.setattr(research_cli, "_today", lambda: today)
    assert research_cli.season_under_way(SEASON, today) is under_way
    assert cli.main(run_command(projections, tmp_path / "c", "--top", "3", "--cap", "5")) == 0
    out = capsys.readouterr().out
    assert (f"note: the {SEASON} season is under way." in out) is under_way
    assert not research_cli.season_under_way("next year", today)
    assert not research_cli.season_under_way("99999", today)


def test_without_spend_the_run_command_only_prints_the_plan(
    projections: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], no_sdk: None
) -> None:
    cache = tmp_path / "cache"
    assert cli.main(run_command(projections, cache, "--top", "3", "--cap", "5")) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"research plan for {SEASON}: 3 players"
    assert "a cap of $5.00 covers the expected cost" in out
    assert out[-2] == "nothing was called and nothing was spent"
    assert out[-1] == "this was a dry run: add --spend to make these calls and pay for them"
    assert not cache.exists()


def test_with_spend_the_run_is_made_and_reported(
    projections: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    current: None,
) -> None:
    cache = tmp_path / "cache"
    api = model_that_answers()
    wire(monkeypatch, api)
    command = run_command(projections, cache, "--top", "3", "--cap", "5", "--spend")
    assert cli.main(command) == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert "nothing was called and nothing was spent" not in out
    assert "dry run" not in out
    start = lines.index("the account reaches every model in the plan; starting paid calls")
    assert lines[start + 1].endswith(f"season {SEASON}: completed")
    assert lines[start + 2].startswith("spent $")
    assert " of a $5.00 cap " in lines[start + 2]
    # 3 players on 3 teams: 3 source packs, 3 team calls, 18 judges, and a checker
    # for each of the 18 findings about a player.
    assert "steps: 42 done, 0 already cached, 0 failed, 0 not started" in lines[start + 3]
    assert lines[start + 4] == (
        "checked against their notes: 18 findings, 0 objected to, 0 given again"
    )
    assert len(api.sent) == 42
    # The free check came first: one count per model, before any paid request.
    models = ["claude-haiku-5-5", "claude-sonnet-5-5"]
    assert [body["model"] for body in api.counts[:2]] == models
    assert all(
        body["messages"] == [{"role": "user", "content": "ready?"}] for body in api.counts[:2]
    )
    # The report is where the last line says, and agrees with what was printed.
    path = Path(lines[-1].removeprefix("the report is in "))
    assert path.parent == cache / "runs"
    report = json.loads(path.read_text())
    assert report["stop_reason"] == "completed"
    assert Decimal(report["cap"]) == 5
    assert 0 < Decimal(report["spent"]) <= 5
    assert len(ResearchStore(cache).findings(SEASON)) == 21
    # The key went to the API and nowhere else.
    assert api.keys == {KEY}
    assert KEY not in out
    assert KEY not in path.read_text()

    # Asked again, everything is cached: nothing to do, and no client is even built.
    monkeypatch.setattr(research_cli, "_sdk", NoSdk())
    assert cli.main(command) == 0
    again = capsys.readouterr().out
    assert "nothing to do: everything is cached" in again
    assert len(api.sent) == 42


def test_a_cap_under_the_expected_cost_calls_nothing(
    projections: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    no_sdk: None,
    current: None,
) -> None:
    command = run_command(projections, tmp_path / "c", "--top", "3", "--cap", "0.25", "--spend")
    with pytest.raises(SystemExit, match=r"nothing was called\. Raise --cap"):
        cli.main(command)
    assert "is under the expected cost" in capsys.readouterr().out
    assert not (tmp_path / "c").exists()


def test_allow_partial_starts_under_the_expected_cost_and_stops_at_the_cap(
    projections: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    current: None,
) -> None:
    cache = tmp_path / "cache"

    def heavy_reader(body: dict[str, Any]) -> dict[str, Any]:
        """Gathering that uses nearly all it may: about 31 cents a call."""
        answer = answer_like_a_model(body)
        answer["usage"] = {
            "input_tokens": 390_000,
            "output_tokens": 15_000,
            "server_tool_use": {"web_search_requests": 8},
        }
        return answer

    api = FakeApi(*[heavy_reader] * 10, counted=2000)
    wire(monkeypatch, api)
    command = run_command(
        projections, cache, "--top", "3", "--cap", "0.70", "--spend", "--allow-partial"
    )
    assert cli.main(command) == research_cli.EXIT_STOPPED_EARLY
    out = capsys.readouterr().out
    assert "a cap of $0.70 is under the expected cost" in out
    assert f"season {SEASON}: budget" in out
    (path,) = (cache / "runs").iterdir()
    report = json.loads(path.read_text())
    assert Decimal("0.60") < Decimal(report["spent"]) <= Decimal("0.70")
    assert len(api.sent) == 2  # a third pack could have passed the cap, so it was not asked for


@pytest.mark.parametrize("cap", ["0", "$0.00"])
def test_a_cap_of_nothing_spends_nothing(
    projections: Path, tmp_path: Path, no_sdk: None, current: None, cap: str
) -> None:
    command = run_command(
        projections, tmp_path / "c", "--top", "3", "--cap", cap, "--spend", "--allow-partial"
    )
    with pytest.raises(SystemExit, match="--cap must be more than 0"):
        cli.main(command)


@pytest.mark.parametrize(("age", "refused"), [(45, False), (46, True), (400, True)])
def test_a_paid_run_is_refused_on_an_old_price_list(
    projections: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    current: None,
    age: int,
    refused: bool,
) -> None:
    read_on = REAL_TODAY() - timedelta(days=age)
    monkeypatch.setattr(
        research_cli, "LIST_PRICES", dataclasses.replace(LIST_PRICES, as_of=read_on)
    )
    api = model_that_answers()
    wire(monkeypatch, api)
    command = run_command(projections, tmp_path / "c", "--top", "1", "--cap", "5", "--spend")
    if refused:
        with pytest.raises(SystemExit, match=f"{age} days ago: nothing was called"):
            cli.main(command)
        assert not api.counts
        assert not api.sent
    else:
        assert cli.main(command) == 0
        assert api.sent


def test_an_old_price_list_does_not_stop_a_dry_run(
    projections: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], no_sdk: None
) -> None:
    """The fixed test date is months after the prices were read."""
    assert (TODAY - LIST_PRICES.as_of).days > research_cli.MAX_PRICE_AGE_DAYS
    assert cli.main(run_command(projections, tmp_path / "c", "--top", "3", "--cap", "5")) == 0
    assert "dry run" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("counted", "says"),
    [
        (failure(401, "authentication_error"), "AuthenticationError 401: the key was not accepted"),
        (failure(403, "permission_error"), "403: the account may not use this model"),
        (failure(404, "not_found_error"), "404: the provider does not know this model"),
        (
            failure(400, "invalid_request_error"),
            "BadRequestError 400: the provider refused the check; if its words below do not "
            "say why, look at the account's credit balance and spend limits): nothing was "
            "spent\n  the API said: invalid_request_error: made up",
        ),
        (failure(500), "500: the provider refused the check): nothing was spent"),
        (httpx2.Response(400, text="<html>not an error</html>"), "limits): nothing was spent"),
        (httpx2.ConnectError("no route"), "cannot reach the provider to check claude-haiku-5-5"),
    ],
)
def test_the_free_check_stops_a_run_the_account_cannot_make(
    projections: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    current: None,
    counted: httpx2.Response | Exception,
    says: str,
) -> None:
    api = model_that_answers()
    api.counted = counted
    wire(monkeypatch, api)
    command = run_command(projections, tmp_path / "c", "--top", "3", "--cap", "5", "--spend")
    with pytest.raises(SystemExit) as stopped:
        cli.main(command)
    message = str(stopped.value)
    assert says in message
    assert "nothing was spent" in message
    if isinstance(counted, httpx2.Response) and "made up" in counted.text:
        # What the API said was wrong is printed: a 400 for a bad request and a 400
        # for an account with no credit read the same without it.
        assert message.endswith(
            "\n  the API said: " + counted.json()["error"]["type"] + ": made up"
        )
    else:
        assert message.endswith("nothing was spent")
    assert KEY not in message
    assert not api.sent
    assert not (tmp_path / "c" / "runs").exists()


def test_the_free_check_names_the_request_the_provider_refused(
    projections: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, current: None
) -> None:
    api = model_that_answers()
    api.counted = failure(400, "invalid_request_error", **{"request-id": "req_made_up"})
    wire(monkeypatch, api)
    command = run_command(projections, tmp_path / "c", "--top", "3", "--cap", "5", "--spend")
    with pytest.raises(SystemExit) as stopped:
        cli.main(command)
    assert str(stopped.value).endswith(
        "\n  the API said: invalid_request_error: made up (request req_made_up)"
    )


def test_a_refusal_with_no_words_still_names_the_request(
    projections: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, current: None
) -> None:
    # A refusal that gives no reason is when the provider's support needs the id most.
    api = model_that_answers()
    api.counted = httpx2.Response(400, json={}, headers={"request-id": "req_made_up"})
    wire(monkeypatch, api)
    command = run_command(projections, tmp_path / "c", "--top", "3", "--cap", "5", "--spend")
    with pytest.raises(SystemExit) as stopped:
        cli.main(command)
    assert str(stopped.value).endswith(
        "nothing was spent\n  the API said: nothing about why (request req_made_up)"
    )


def test_no_credentials_stops_before_anything_is_sent(
    projections: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, current: None
) -> None:
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    for name in ("HOME", "USERPROFILE", "XDG_CONFIG_HOME", "APPDATA"):
        monkeypatch.setenv(name, str(tmp_path / "nobody"))  # no saved sign-in either
    api = model_that_answers()
    wire(monkeypatch, api, api_key=None)
    command = run_command(projections, tmp_path / "c", "--top", "3", "--cap", "5", "--spend")
    with pytest.raises(SystemExit, match="no Anthropic credentials were found: nothing was spent"):
        cli.main(command)
    assert not api.counts
    assert not api.sent


def test_a_bug_in_the_free_check_is_not_passed_off_as_a_missing_key(
    projections: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, current: None
) -> None:
    api = model_that_answers()
    sdk = api.sdk(KEY)

    async def broken(**_kwargs: object) -> None:
        raise TypeError("count_tokens() got an unexpected keyword argument")

    checker = sdk.with_options()
    monkeypatch.setattr(checker.messages, "count_tokens", broken)
    monkeypatch.setattr(sdk, "with_options", lambda **_options: checker)
    monkeypatch.setattr(research_cli, "_sdk", lambda: sdk)
    command = run_command(projections, tmp_path / "c", "--top", "3", "--cap", "5", "--spend")
    with pytest.raises(TypeError, match="unexpected keyword"):
        cli.main(command)
    assert not api.sent


def test_a_run_that_keeps_failing_stops_and_says_so(
    projections: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    current: None,
) -> None:
    api = FakeApi(*[failure(400, "invalid_request_error")] * 50, counted=2000)
    wire(monkeypatch, api)
    command = run_command(projections, tmp_path / "c", "--top", "12", "--cap", "20", "--spend")
    assert cli.main(command) == research_cli.EXIT_STOPPED_EARLY
    out = capsys.readouterr().out
    assert f"season {SEASON}: failures" in out
    assert "spent $0.00 of a $20.00 cap" in out
    assert "failed gather/" in out
    assert "the report is in " in out
    assert 5 <= len(api.sent) <= 8  # five failed steps stop it; a few were already out


def test_the_time_limit_stops_a_run_and_keeps_what_it_finished(
    projections: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    current: None,
) -> None:
    cache = tmp_path / "cache"
    api = model_that_answers()
    wire(monkeypatch, api)
    real_timeout = asyncio.timeout
    limits: list[float] = []

    def short(seconds: float) -> asyncio.Timeout:
        """The run's own limit becomes a moment; every other timeout stays as it is."""
        if seconds == 7 * 60:
            limits.append(seconds)
            return real_timeout(0.05)
        return real_timeout(seconds)

    async def slow(seconds: float) -> None:
        await asyncio.Event().wait()  # a rate-limit wait that never ends by itself

    monkeypatch.setattr(asyncio, "timeout", short)
    api.answers[2:2] = [failure(429, "rate_limit_error")]
    waits(monkeypatch, slow)
    command = run_command(
        projections, cache, "--top", "3", "--cap", "5", "--spend", "--max-minutes", "7"
    )
    assert cli.main(command) == research_cli.EXIT_STOPPED_EARLY
    assert limits == [420]
    out = capsys.readouterr().out
    assert "stopped after 7 minutes: what was finished is saved" in out
    assert "finished work is not paid for twice" in out
    # The run saved its own report on the way out, and the command shows it: what was
    # spent is said even though the run was stopped from outside.
    (path,) = (cache / "runs").iterdir()
    saved = json.loads(path.read_text())
    assert saved["stop_reason"] == "cancelled"
    assert f"run {path.stem}, season {SEASON}: cancelled" in out
    assert f"spent {dollars(Decimal(saved['spent']))} of a $5.00 cap" in out
    assert Decimal(saved["spent"]) > 0  # two calls were paid for before the wait
    assert f"the report is in {path}" in out


def test_stopping_by_hand_says_what_was_spent(
    projections: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    current: None,
) -> None:
    """Ctrl-C, as ``asyncio.run`` handles it: the main task is cancelled, the run winds
    up (and saves its report), and only then does KeyboardInterrupt come out."""
    cache = tmp_path / "cache"
    api = model_that_answers()
    wire(monkeypatch, api)
    real_spend = research_cli._spend
    main: list[asyncio.Task[Any]] = []

    async def pressed(seconds: float) -> None:
        main[0].cancel()  # while a call is waiting out a rate limit
        await asyncio.Event().wait()

    async def spend(*args: Any) -> Any:
        task = asyncio.current_task()
        assert task is not None
        main.append(task)
        try:
            return await real_spend(*args)
        except asyncio.CancelledError:
            raise KeyboardInterrupt from None

    api.answers[2:2] = [failure(429, "rate_limit_error")]  # the third paid call
    waits(monkeypatch, pressed)
    monkeypatch.setattr(research_cli, "_spend", spend)
    command = run_command(projections, cache, "--top", "3", "--cap", "5", "--spend")
    assert cli.main(command) == 130
    out = capsys.readouterr().out
    assert "stopped by hand: what was finished is saved." in out
    assert "finished work is not paid for twice" in out
    (path,) = (cache / "runs").iterdir()
    saved = json.loads(path.read_text())
    assert saved["stop_reason"] == "cancelled"
    assert f"run {path.stem}, season {SEASON}: cancelled" in out
    assert f"spent {dollars(Decimal(saved['spent']))} of a $5.00 cap" in out
    # The call that was out when it was stopped is charged at the most it could have
    # cost, and the summary says so.
    assert saved["calls_of_unknown_cost"] == 1
    assert "gave no usage and were charged the most they could have cost" in out
    assert f"the report is in {path}" in out


def test_stopping_by_hand_during_the_free_check_says_nothing_was_spent(
    projections: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    current: None,
) -> None:
    api = model_that_answers()
    wire(monkeypatch, api)

    async def interrupted(*args: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(research_cli, "_preflight", interrupted)
    cache = tmp_path / "c"
    command = run_command(projections, cache, "--top", "3", "--cap", "5", "--spend")
    assert cli.main(command) == research_cli.EXIT_BY_HAND == 130
    out = capsys.readouterr().out
    assert out.rstrip().endswith("stopped by hand during the free check: nothing was spent")
    assert "console" not in out
    assert not api.sent
    assert not (cache / "runs").exists()


def test_a_terminate_signal_stops_a_run_like_ctrl_c_and_says_what_was_spent(
    projections: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    current: None,
) -> None:
    cache = tmp_path / "cache"
    api = model_that_answers()
    wire(monkeypatch, api)
    watched: list[Callable[[], None]] = []
    undone: list[bool] = []

    def watch(stop: Callable[[], None]) -> Callable[[], None]:
        watched.append(stop)
        return lambda: undone.append(True)

    async def signalled(seconds: float) -> None:
        watched[0]()  # the signal arrives while a call is waiting out a rate limit
        await asyncio.Event().wait()

    api.answers[2:2] = [failure(429, "rate_limit_error")]  # the third paid call
    waits(monkeypatch, signalled)
    monkeypatch.setattr(research_cli, "_watch_terminate", watch)
    command = run_command(projections, cache, "--top", "3", "--cap", "5", "--spend")
    assert cli.main(command) == research_cli.EXIT_TERMINATED == 143
    out = capsys.readouterr().out
    assert "stopped by a terminate signal: what was finished is saved." in out
    (path,) = (cache / "runs").iterdir()
    saved = json.loads(path.read_text())
    assert saved["stop_reason"] == "cancelled"
    assert saved["calls_of_unknown_cost"] == 1
    assert f"spent {dollars(Decimal(saved['spent']))} of a $5.00 cap" in out
    assert f"the report is in {path}" in out
    assert undone == [True]  # the signal is no longer watched


async def test_a_real_terminate_signal_reaches_the_run() -> None:
    if threading.current_thread() is not threading.main_thread():
        pytest.skip("signals can only be watched from the main thread")
    arrived = asyncio.Event()
    unwatch = research_cli._watch_terminate(arrived.set)
    try:
        if signal.getsignal(signal.SIGTERM) is signal.SIG_DFL:
            pytest.skip("signals cannot be watched on this platform")
        signal.raise_signal(signal.SIGTERM)
        async with asyncio.timeout(5):
            await arrived.wait()
    finally:
        unwatch()
    assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL


async def test_where_signals_cannot_be_watched_nothing_is(monkeypatch: pytest.MonkeyPatch) -> None:
    def cannot(*args: object) -> None:
        raise NotImplementedError  # what the event loop says on Windows

    monkeypatch.setattr(asyncio.get_running_loop(), "add_signal_handler", cannot)
    unwatch = research_cli._watch_terminate(lambda: None)
    assert unwatch() is None


def test_a_stop_that_left_no_report_says_where_to_look(
    projections: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    current: None,
) -> None:
    wire(monkeypatch, model_that_answers())

    async def interrupted(*args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt  # before the run could save anything

    monkeypatch.setattr(research_cli, "run_research", interrupted)
    command = run_command(projections, tmp_path / "c", "--top", "3", "--cap", "5", "--spend")
    assert cli.main(command) == 130
    out = capsys.readouterr().out
    assert "stopped by hand" in out
    assert "the run's report could not be read back" in out
    assert "check what was spent in the provider's console" in out


@pytest.mark.parametrize(
    ("flags", "message"),
    [
        (["--top", "3", "--cap", "5", "--max-minutes", "0"], "--max-minutes must be between"),
        (["--top", "3", "--cap", "5", "--max-minutes", "1441"], "--max-minutes must be between"),
        (["--top", "0", "--cap", "5"], "--top must be between"),
        (["--top", "3", "--cap", "lots"], "--cap must be an amount in dollars"),
        (["--top", "3", "--cap", "-1"], "--cap must be an amount of 0 or more"),
    ],
)
def test_the_run_command_checks_what_it_is_given(
    projections: Path, tmp_path: Path, no_sdk: None, flags: list[str], message: str
) -> None:
    with pytest.raises(SystemExit, match=message):
        cli.main(run_command(projections, tmp_path / "c", *flags, "--spend"))


@pytest.mark.parametrize("missing", ["--top", "--cap"])
def test_the_run_command_makes_you_say_how_many_players_and_how_much(
    projections: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    no_sdk: None,
    missing: str,
) -> None:
    flags = {"--top": "3", "--cap": "5"}
    del flags[missing]
    given = [part for pair in flags.items() for part in pair]
    with pytest.raises(SystemExit):
        cli.main(run_command(projections, tmp_path / "c", *given))
    assert f"the following arguments are required: {missing}" in capsys.readouterr().err


def test_debug_logging_does_not_reach_the_libraries_that_see_the_key(
    projections: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    current: None,
) -> None:
    names = ("anthropic", "httpx2", "httpcore2")
    before = {name: logging.getLogger(name).level for name in names}
    for name in names:
        logging.getLogger(name).setLevel(logging.DEBUG)
    try:
        wire(monkeypatch, model_that_answers())
        command = run_command(projections, tmp_path / "c", "--top", "1", "--cap", "5", "--spend")
        with caplog.at_level(logging.DEBUG):
            assert cli.main(["-v", *command]) == 0
        assert all(logging.getLogger(name).level == logging.WARNING for name in names)
        assert KEY not in caplog.text
        assert not [r for r in caplog.records if r.name.split(".")[0] in names]
    finally:
        for name, level in before.items():
            logging.getLogger(name).setLevel(level)


def test_the_real_client_is_built_without_reading_a_key_here(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    sdk = research_cli._sdk()
    assert isinstance(sdk, anthropic.AsyncAnthropic)
    assert sdk.api_key == KEY  # the SDK found it; this program never touched it


# ------------------------------------------------------------------ live news checks


def test_live_shows_one_turns_checks_and_their_cost_and_calls_nothing(
    projections: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(anthropic, "AsyncAnthropic", None)  # nothing may make a client
    command = ["research", "live", "--projections", str(projections), "--season", SEASON]
    assert cli.main([*command, "--pick", "4"]) == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    # Picks 1 to 3 are gone (and the team defense is not a player to check).
    assert lines[2:5] == [
        "  First Last4 (RB, BUF)",
        "  First Last5 (WR, DAL)",
        "  First Last6 (QB, KC)",
    ]
    assert "one draft: at most 8 checks" in out
    assert "cap $0.25" in out
    assert f"Today is {TODAY.isoformat()}" in out
    assert lines[-1] == "nothing was called and nothing was spent"


@pytest.mark.parametrize(
    "extra",
    [["--pick", "0"], ["--draft-cap", "5", "--day-cap", "1"], ["--draft-cap", "lots"]],
)
def test_live_refuses_what_makes_no_sense(projections: Path, extra: list[str]) -> None:
    command = ["research", "live", "--projections", str(projections), "--season", SEASON]
    with pytest.raises(SystemExit):
        cli.main([*command, *extra])
