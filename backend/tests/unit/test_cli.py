from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from ontheclock import cli, privacy, sleeper_cli
from ontheclock.privacy import ExclusionList
from tests.conftest import FakeSleeperAPI, load_sleeper
from tests.prediction_helpers import add_adp_season, write_sleeper_models

REAL_PROFILE_LIMITER = sleeper_cli._profile_limiter


@pytest.fixture(autouse=True)
def unpaced_profile_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """`sleeper predict` paces the calls that read managers' other drafts (real waits).
    The fake Sleeper needs no pacing; one test below checks the real setting."""
    monkeypatch.setattr(sleeper_cli, "_profile_limiter", lambda: None)


def test_watch_prints_picks(
    fake_sleeper: FakeSleeperAPI, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("mock_linear")  # complete draft: replays then exits
    assert cli.main(["sleeper", "watch", "1180000000000000202"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("[context] Mock Draft: linear draft, 8 teams x 3 rounds")
    assert out[1] == "1.01 (#1) Team 1: Ja'Marr Chase WR CIN"
    assert "3.06 (#22) Team 6: Philadelphia Eagles DEF PHI" in out
    assert len(out) == 25


def test_watch_shows_auction_prices(
    fake_sleeper: FakeSleeperAPI, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_auction")
    draft_path = "/draft/1180000000000000303"
    fake_sleeper.responses[draft_path] = fake_sleeper.responses[draft_path] | {"status": "complete"}
    assert cli.main(["sleeper", "watch", "1180000000000000303"]) == 0
    assert "Auction Team 3: Ja'Marr Chase WR CIN $62" in capsys.readouterr().out


def test_context_prints_json(
    fake_sleeper: FakeSleeperAPI, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    assert cli.main(["sleeper", "context", "1180000000000000101"]) == 0
    assert json.loads(capsys.readouterr().out)["leagueName"] == "Synthetic Keeper League"


def test_record_writes_raw_responses(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    assert cli.main(["sleeper", "record", "1180000000000000101", str(tmp_path)]) == 0
    written = sorted(p.name for p in tmp_path.iterdir())
    assert written == sorted(
        [
            "draft.json",
            "league.json",
            "picks.json",
            "rosters.json",
            "traded_picks.json",
            "users.json",
        ]
    )
    picks = json.loads((tmp_path / "picks.json").read_text())
    assert len(picks) == 30


def test_crawl_writes_a_corpus_and_resumes(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ontheclock.prediction.corpus import read_drafts
    from tests.sleeper_graph import add_draft, list_drafts, user_id

    monkeypatch.delenv("ONTHECLOCK_CORPUS_SALT", raising=False)
    users = [user_id(n) for n in range(1, 9)]
    d1 = add_draft(fake_sleeper, "D1", users)
    list_drafts(fake_sleeper, users[0], "2026", [d1])
    fake_sleeper.responses["/user/seeduser"] = {"user_id": users[0], "username": "seeduser"}
    out = tmp_path / "corpus"
    args = [
        "sleeper", "crawl", "--seed", "seeduser", "--season", "2026", "--out", str(out),
        "--salt-file", str(tmp_path / "salt"), "--per-minute", "900", "--max-hours", "0.01",
    ]  # fmt: skip
    assert cli.main(args) == 0
    assert "1 drafts written" in capsys.readouterr().out
    assert len(list(read_drafts(out))) == 1
    assert cli.main(args) == 0
    captured = capsys.readouterr()
    assert "resuming: 1 drafts" in captured.err
    assert "0 drafts written" in captured.out
    assert len(list(read_drafts(out))) == 1
    assert len(list(out.iterdir())) == 2  # one shard per run


def test_crawl_round_limit(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Boards deeper than training uses are skipped by default; 0 keeps every depth."""
    from tests.sleeper_graph import add_draft, list_drafts, user_id

    monkeypatch.delenv("ONTHECLOCK_CORPUS_SALT", raising=False)
    users = [user_id(n) for n in range(1, 9)]
    deep = add_draft(fake_sleeper, "deep", users, rounds=23)
    list_drafts(fake_sleeper, users[0], "2026", [deep])
    fake_sleeper.responses["/user/seeduser"] = {"user_id": users[0], "username": "seeduser"}
    base = ["sleeper", "crawl", "--seed", "seeduser", "--season", "2026",
            "--salt-file", str(tmp_path / "salt"), "--per-minute", "900",
            "--max-hours", "0.01"]  # fmt: skip
    assert cli.main([*base, "--out", str(tmp_path / "a")]) == 0
    assert "0 drafts written" in capsys.readouterr().out
    assert cli.main([*base, "--out", str(tmp_path / "b"), "--max-rounds", "0"]) == 0
    assert "1 drafts written" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="--max-rounds"):
        cli.main([*base, "--out", str(tmp_path / "c"), "--max-rounds", "-1"])


def test_a_dynasty_crawl_keeps_deep_startups_by_default(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Startups run 25 rounds and more: --only-dynasty drops the redraft round limit,
    and keeps the dynasty draft but not the redraft one."""
    from tests.sleeper_graph import add_draft, list_drafts, user_id

    monkeypatch.delenv("ONTHECLOCK_CORPUS_SALT", raising=False)
    users = [user_id(n) for n in range(1, 9)]
    startup = add_draft(fake_sleeper, "startup", users, rounds=25, league_id="L-d", league_kind=2)
    redraft = add_draft(fake_sleeper, "redraft", users, league_id="L-r")
    list_drafts(fake_sleeper, users[0], "2026", [startup, redraft])
    fake_sleeper.responses["/user/seeduser"] = {"user_id": users[0], "username": "seeduser"}
    args = ["sleeper", "crawl", "--seed", "seeduser", "--season", "2026", "--only-dynasty",
            "--salt-file", str(tmp_path / "salt"), "--per-minute", "900",
            "--max-hours", "0.01", "--out", str(tmp_path / "dyn")]  # fmt: skip
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "1 drafts written" in out
    assert "not dynasty 1" in out
    assert "Dynasty drafts kept: full dynasty unlabelled pool ? 1" in out


def test_crawl_unknown_seed(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    args = ["sleeper", "crawl", "--seed", "nobody", "--season", "2026",
            "--out", str(tmp_path / "c"), "--salt-file", str(tmp_path / "salt")]  # fmt: skip
    with pytest.raises(SystemExit, match="no user 'nobody'"):
        cli.main(args)


def test_crawl_refuses_a_file_as_output(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    fake_sleeper.responses["/user/seeduser"] = {"user_id": "1", "username": "seeduser"}
    old_file = tmp_path / "corpus.jsonl.gz"
    old_file.write_bytes(b"")
    args = ["sleeper", "crawl", "--seed", "seeduser", "--season", "2026",
            "--out", str(old_file), "--salt-file", str(tmp_path / "salt")]  # fmt: skip
    with pytest.raises(SystemExit, match="--out must be a directory"):
        cli.main(args)


# ------------------------------------------------------------------ sleeper predict

SNAKE_DRAFT = "1180000000000000101"  # 12 teams, superflex PPR, 30 picks made, one keeper


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    return write_sleeper_models(tmp_path / "models")


LEAGUE = "1180000000000000001"
LAST_YEAR = "1050000000000000001"  # the fixture league's previous_league_id


_add_adp = add_adp_season


def _predict_args(models_dir: Path, *extra: str) -> list[str]:
    return ["sleeper", "predict", SNAKE_DRAFT, "--models", str(models_dir), "--runs", "200",
            "--seed", "1", *extra]  # fmt: skip


def test_predict_says_which_position_limits_it_held_teams_to(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    assert cli.main(_predict_args(models_dir, "--slot", "1")) == 0
    assert "position limits" not in capsys.readouterr().out  # the league sets none
    draft = fake_sleeper.responses[f"/draft/{SNAKE_DRAFT}"]
    draft["settings"] = draft["settings"] | {"position_limit_qb": 4, "position_limit_k": 1}
    assert cli.main(_predict_args(models_dir, "--slot", "1")) == 0
    out = capsys.readouterr().out.splitlines()
    assert "position limits: QB 4, K 1 (a team that has that many takes no more)" in out
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--json")) == 0
    assert json.loads(capsys.readouterr().out)["positionLimits"] == {"QB": 4, "K": 1}


def test_predict_prints_availability_for_a_team(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--top", "12")) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("Synthetic Keeper League: availability for ")
    assert out[1].startswith("next pick #")
    assert ", then #" in out[1]
    assert " by other teams before it)" in out[1]
    assert "1 picks" not in out[1]
    assert out[2] == "model archetypes, ADP 2027/ppr-sf, 200 simulated drafts"
    header = next(i for i, line in enumerate(out) if line.lstrip().startswith("ADP"))
    rows = out[header + 1 : header + 13]
    assert len(rows) == 12
    assert all("Player 50" in row and row.rstrip().endswith("%") for row in rows)
    # The 30 drafted players (29 picks and the keeper) are not offered.
    assert "Player 4984" not in "\n".join(out)
    assert "Player 5028" not in "\n".join(out)
    assert "Player 5029" in rows[0]
    assert any(line.startswith("likeliest pick right now: Player 5029") for line in out) or (
        "on the clock now" in out[1]
    )


def test_predict_json_and_team_by_name(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    assert cli.main(_predict_args(models_dir, "--manager", "gridiron", "--json")) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["modelName"] == "archetypes"
    assert report["runs"] == 200
    assert report["nextPickNo"] > 30 or report["onTheClock"]
    assert len(report["opponents"]) == 11
    assert report["players"][0]["playerId"] == "5029"
    assert 0.0 <= report["players"][0]["pNext"] <= 1.0
    # Same seed, same numbers.
    assert cli.main(_predict_args(models_dir, "--manager", "Gridirongus", "--json")) == 0
    assert json.loads(capsys.readouterr().out) == report


def test_predict_explains_what_it_cannot_do(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    with pytest.raises(SystemExit, match="no team in slot 99; the teams are:\n  slot 1: "):
        cli.main(_predict_args(models_dir, "--slot", "99"))
    with pytest.raises(SystemExit, match="no team matches 'nobody-by-this-name'"):
        cli.main(_predict_args(models_dir, "--manager", "nobody-by-this-name"))
    with pytest.raises(SystemExit, match="more than one team matches 'a'"):
        cli.main(_predict_args(models_dir, "--manager", "a"))
    with pytest.raises(SystemExit, match="--runs must be between 1 and 100000"):
        cli.main([*_predict_args(models_dir, "--slot", "1"), "--runs", "0"])
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(SystemExit, match="cannot predict this draft: missing "):
        cli.main(_predict_args(empty, "--slot", "1"))
    (models_dir / "adp.json").write_text("{}")
    with pytest.raises(SystemExit, match="no ADP for the 2027 season, scoring ppr-sf"):
        cli.main(_predict_args(models_dir, "--slot", "1"))
    with pytest.raises(SystemExit, match="cannot load draft 123: "):
        cli.main(["sleeper", "predict", "123", "--models", str(models_dir), "--slot", "1"])


def test_predict_reports_draft_data_that_does_not_fit(
    fake_sleeper: FakeSleeperAPI, models_dir: Path
) -> None:
    """A pick past the board is a clear message, not a traceback."""
    fake_sleeper.load_scenario("league_snake_3rr")
    picks = copy.deepcopy(fake_sleeper.responses[f"/draft/{SNAKE_DRAFT}/picks"])
    picks[4]["pick_no"] = 5000
    fake_sleeper.responses[f"/draft/{SNAKE_DRAFT}/picks"] = picks
    with pytest.raises(SystemExit, match=f"cannot load draft {SNAKE_DRAFT}: pick 5000 does not"):
        cli.main(_predict_args(models_dir, "--slot", "1"))


# ----------------------------------------------------------------- league history


def test_predict_starts_managers_from_last_seasons_draft(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    _add_adp(models_dir, "2026/ppr-sf")
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--top", "5")) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[2] == "model archetypes, ADP 2027/ppr-sf, 200 simulated drafts"
    # 12 teams, one of them without an account in either season.
    assert out[3] == "league history: 11 of 12 managers matched in 1 past draft (2026)"
    assert out[4] == ""
    assert any(line.startswith("starting style drawn from past drafts by: ") for line in out)

    assert cli.main(_predict_args(models_dir, "--slot", "1", "--json")) == 0
    report = json.loads(capsys.readouterr().out)
    history = report["history"]
    assert (history["managersMatched"], history["managersTotal"]) == (11, 12)
    assert (history["draftsUsed"], history["seasons"]) == (1, ["2026"])
    matched = [m for m in history["managers"] if m["matched"]]
    assert len(matched) == 11
    # 6 picks each last year: 0.3 x 6/10.
    assert {m["weight"] for m in matched} == {0.18}
    assert all(m["picksUsed"] == 6 and m["draftsUsed"] == 1 for m in matched)
    # No account id appears anywhere in what is printed.
    assert "8000000000000000" not in json.dumps(report["history"])
    unmatched = [m for m in history["managers"] if not m["matched"]]
    assert [m["weight"] for m in unmatched] == [0]


def test_predict_without_history_is_the_population_start(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    _add_adp(models_dir, "2026/ppr-sf")
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--json", "--no-history")) == 0
    plain = json.loads(capsys.readouterr().out)
    assert plain["history"] is None
    assert not any(LAST_YEAR in call for call in fake_sleeper.calls)  # nothing was read
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--json")) == 0
    nudged = json.loads(capsys.readouterr().out)
    assert nudged["history"]["draftsUsed"] == 1
    assert [o["styleProbabilities"] for o in nudged["opponents"]] != [
        o["styleProbabilities"] for o in plain["opponents"]
    ]


def test_predict_says_why_history_was_not_used(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    # The league's earlier season can't be found on Sleeper.
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--top", "3")) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[3] == (
        "past drafts: none used (an earlier season of this league could not be found)"
    )
    assert out[4] == ""  # the one reason is not repeated underneath
    # It exists, but training saw no 2026 drafts, so there is no ADP to replay it with.
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--top", "3")) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[3] == (
        "past drafts: none used (2026 draft left out: no ADP for that season (scoring ppr-sf))"
    )


def test_predict_lists_the_seasons_it_left_out(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Last year is used; the year before has no ADP in the trained tables."""
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season(
        "league_snake_3rr",
        league_id=LAST_YEAR,
        season="2026",
        previous_league_id="920000000000000001",
    )
    fake_sleeper.add_past_season("league_snake_3rr", league_id="920000000000000001", season="2025")
    _add_adp(models_dir, "2026/ppr-sf")
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--top", "3")) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[3] == "league history: 11 of 12 managers matched in 1 past draft (2026)"
    assert out[4] == "  2025 draft left out: no ADP for that season (scoring ppr-sf)"


def test_predict_carries_on_when_history_cannot_be_read(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Sleeper answers for the live draft and then fails for last year's league."""
    fake_sleeper.load_scenario("league_snake_3rr")
    broken = {"league_id": LAST_YEAR}  # not a league: the season is missing
    fake_sleeper.responses[f"/league/{LAST_YEAR}"] = broken
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--top", "3")) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[3] == (
        "past drafts: none used (league history could not be read (UnexpectedPayloadError))"
    )
    assert any("Player 5029" in line for line in out)  # the prediction is still there


def test_predict_carries_on_when_history_cannot_be_used(
    fake_sleeper: FakeSleeperAPI,
    models_dir: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """History is read but turning it into starting points fails. The command still
    predicts, from the population, and says so."""
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")

    def broken(*args: object, **kwargs: object) -> object:
        raise ValueError("draft 8000000000000001 can't be replayed")

    monkeypatch.setattr(sleeper_cli, "starting_points", broken)
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--top", "3")) == 0
    captured = capsys.readouterr()
    out = captured.out.splitlines()
    assert out[3] == ("past drafts: none used (they could not be used (ValueError))")
    assert any("Player 5029" in line for line in out)
    assert "8000000000000001" not in captured.out + captured.err


def test_predict_checks_the_history_flags(fake_sleeper: FakeSleeperAPI, models_dir: Path) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    for seasons in ("0", "6"):
        with pytest.raises(SystemExit, match="--history-seasons must be between 1 and 5"):
            cli.main([*_predict_args(models_dir, "--slot", "1"), "--history-seasons", seasons])


def test_mock_drafts_have_no_league_history(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("mock_linear")
    _add_adp(models_dir, "2027/half")
    args = ["sleeper", "predict", "1180000000000000202", "--models", str(models_dir),
            "--runs", "50", "--slot", "1", "--json"]  # fmt: skip
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out)["history"] is None
    assert not any(call.startswith("/league/") for call in fake_sleeper.calls)


def test_predict_refuses_auctions(fake_sleeper: FakeSleeperAPI, models_dir: Path) -> None:
    fake_sleeper.load_scenario("league_auction")
    args = ["sleeper", "predict", "1180000000000000303", "--models", str(models_dir)]
    with pytest.raises(SystemExit, match="cannot predict this draft: auction drafts"):
        cli.main([*args, "--slot", "1"])


def test_predict_for_the_team_on_the_clock_and_one_pick_away(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    firsts = []
    for slot in range(1, 13):
        assert cli.main(_predict_args(models_dir, "--slot", str(slot), "--top", "3")) == 0
        out = capsys.readouterr().out
        firsts.append(out.splitlines()[1])
        if "on the clock now" in out:
            assert "likeliest pick right now" not in out  # it is their own pick
            assert out.count("100%") >= 3  # everyone on the board is available now
        else:
            assert "likeliest pick right now: Player 5029" in out
    assert sum("on the clock now" in line for line in firsts) == 1
    assert sum("(1 pick away)" in line for line in firsts) == 1
    next_picks = [int(line.split("#")[1].split()[0]) for line in firsts]
    assert len(set(next_picks)) == 12  # every team has its own next pick
    assert min(next_picks) == 31  # 30 picks are on the board


# ------------------------------------------------------------ cross-league profiles

ME = "800000000000000009"  # slot 1, the team the tests predict for
ANNA, BEN = "800000000000000001", "800000000000000002"  # slots 8 and 12
OTHER_DRAFT = "740000000000000001"


def _user_calls(fake_sleeper: FakeSleeperAPI) -> list[str]:
    return [call for call in fake_sleeper.calls if call.startswith("/user/")]


def _manager(report: dict[str, Any], slot: int) -> dict[str, Any]:
    """The history entry of the team in a draft slot (the fixture's roster id per slot)."""
    roster_id = load_sleeper("league_snake_3rr", "draft")["slot_to_roster_id"][str(slot)]
    managers: list[dict[str, Any]] = report["history"]["managers"]
    (entry,) = [m for m in managers if m["managerId"] == str(roster_id)]
    return entry


def test_predict_also_reads_the_managers_other_leagues(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    # Anna and Ben were also in another keeper league with the same scoring last year.
    fake_sleeper.add_other_draft({ANNA: 3, BEN: 7}, draft_id=OTHER_DRAFT, league_type=1)
    _add_adp(models_dir, "2026/ppr-sf")
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--top", "5")) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[3] == (
        "past drafts: 11 of 12 managers matched in 1 league draft and "
        "1 draft from their other leagues (2026)"
    )
    assert out[4] == ""
    # Ten opponents with an account, two seasons each; the user's own drafts are not read.
    assert len(_user_calls(fake_sleeper)) == 20
    assert not any(ME in call for call in _user_calls(fake_sleeper))

    assert cli.main(_predict_args(models_dir, "--slot", "1", "--json")) == 0
    printed = capsys.readouterr().out
    report = json.loads(printed)
    history = report["history"]
    assert (history["draftsUsed"], history["otherLeagueDrafts"]) == (2, 1)
    # League history pulls 0.3 x 6/10 and the other league 0.15 x 6/10.
    anna, ben, someone_else = _manager(report, 8), _manager(report, 12), _manager(report, 4)
    assert (anna["weight"], anna["draftsUsed"], anna["picksUsed"]) == (0.27, 2, 12)
    assert ben["weight"] == 0.27
    assert (someone_else["weight"], someone_else["draftsUsed"]) == (0.18, 1)
    # Nothing that identifies a person or the other league is printed.
    for secret in ("8000000000000000", OTHER_DRAFT, "730000000000000001", "Some Other League"):
        assert secret not in printed


def test_predict_reads_past_drafts_by_the_limit_the_models_were_trained_with(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026", rounds=23)
    fake_sleeper.add_other_draft({ANNA: 3}, draft_id=OTHER_DRAFT, league_type=1, rounds=23)
    _add_adp(models_dir, "2026/ppr-sf")
    # No limit recorded in the folder: the limit every folder had before one was.
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--json")) == 0
    history = json.loads(capsys.readouterr().out)["history"]
    assert history["draftsUsed"] == 0
    notes = " | ".join(history["notes"])
    assert "it had 23 rounds (the model was trained on boards of up to 22)" in notes
    assert "with a deeper board than the model was trained on" in notes
    # The deep draft in the other league is dropped before its picks are fetched.
    assert f"/draft/{OTHER_DRAFT}/picks" not in fake_sleeper.calls

    # Models trained with no limit use both.
    (models_dir / "report.json").write_text(json.dumps({"info": {"max_rounds": None}}))
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--json")) == 0
    history = json.loads(capsys.readouterr().out)["history"]
    assert (history["draftsUsed"], history["otherLeagueDrafts"]) == (2, 1)


def test_predict_can_leave_other_leagues_alone(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    fake_sleeper.add_other_draft({ANNA: 3}, draft_id=OTHER_DRAFT, league_type=1)
    _add_adp(models_dir, "2026/ppr-sf")
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--json", "--no-profiles")) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["history"]["draftsUsed"], report["history"]["otherLeagueDrafts"]) == (1, 0)
    assert _user_calls(fake_sleeper) == []
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--json", "--no-history")) == 0
    assert json.loads(capsys.readouterr().out)["history"] is None
    assert _user_calls(fake_sleeper) == []


def test_other_leagues_alone_can_give_a_starting_style(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A brand-new league has no history of its own."""
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_other_draft({ANNA: 3}, draft_id=OTHER_DRAFT, league_type=1)
    _add_adp(models_dir, "2026/ppr-sf")
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--top", "3")) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[3] == (
        "past drafts: 1 of 12 managers matched in 1 draft from their other leagues (2026)"
    )
    assert out[4] == "  an earlier season of this league could not be found"


def test_profiles_wait_until_the_draft_is_near(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_other_draft({ANNA: 3}, draft_id=OTHER_DRAFT, league_type=1)
    path = f"/draft/{SNAKE_DRAFT}"
    far_future = 4_070_908_800_000  # the year 2099
    fake_sleeper.responses[path] = fake_sleeper.responses[path] | {
        "status": "pre_draft",
        "start_time": far_future,
    }
    fake_sleeper.responses[f"{path}/picks"] = []
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--top", "3")) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[3] == (
        "past drafts: none used (an earlier season of this league could not be found)"
    )
    assert out[4] == "  other leagues not read: the draft is more than 7 days away"
    assert _user_calls(fake_sleeper) == []


def test_someone_who_asked_to_be_left_out_is_never_profiled(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    fake_sleeper.add_other_draft({ANNA: 3, BEN: 7}, draft_id=OTHER_DRAFT, league_type=1)
    _add_adp(models_dir, "2026/ppr-sf")
    fake_sleeper.responses["/user/anna_drafts"] = {"user_id": ANNA, "username": "anna_drafts"}

    assert cli.main(["sleeper", "exclude", "anna_drafts"]) == 0
    assert capsys.readouterr().out == "added to the exclusion list (1 account)\n"
    assert cli.main(["sleeper", "exclude", "anna_drafts"]) == 0
    assert capsys.readouterr().out == "already on the exclusion list (1 account)\n"
    fake_sleeper.calls.clear()

    assert cli.main(_predict_args(models_dir, "--slot", "1", "--json")) == 0
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    # Anna's other drafts are not looked up, and last year's league draft, which is read
    # for everyone else, is not used for her. She starts like a manager nobody has seen.
    assert not any(ANNA in call for call in _user_calls(fake_sleeper))
    anna = _manager(report, 8)
    assert (anna["matched"], anna["weight"], anna["draftsUsed"]) == (False, 0, 0)
    assert _manager(report, 12)["weight"] == 0.27  # Ben is unaffected
    assert report["history"]["managersMatched"] == 10
    # The report does not point her out.
    assert "exclu" not in captured.out + captured.err
    assert ANNA not in privacy.DEFAULT_EXCLUSIONS_FILE.read_text()


def test_exclude_by_account_id_needs_no_lookup(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    files = ["--exclusions", str(tmp_path / "list"), "--profile-salt-file", str(tmp_path / "salt")]
    assert cli.main(["sleeper", "exclude", BEN, "--is-id", *files]) == 0
    captured = capsys.readouterr()
    assert captured.out == "added to the exclusion list (1 account)\n"
    assert fake_sleeper.calls == []
    assert BEN not in captured.out + captured.err + (tmp_path / "list").read_text()
    assert ExclusionList.load(tmp_path / "list", salt_file=tmp_path / "salt").excludes(BEN)
    assert not privacy.DEFAULT_EXCLUSIONS_FILE.exists()
    # And off again, for an entry made by mistake.
    assert cli.main(["sleeper", "exclude", BEN, "--is-id", "--remove", *files]) == 0
    assert capsys.readouterr().out == "taken off the exclusion list (0 accounts)\n"
    assert cli.main(["sleeper", "exclude", BEN, "--is-id", "--remove", *files]) == 0
    assert capsys.readouterr().out == "was not on the exclusion list (0 accounts)\n"
    assert not ExclusionList.load(tmp_path / "list", salt_file=tmp_path / "salt").excludes(BEN)


def test_exclude_says_when_it_did_nothing(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="Sleeper has no such user"):
        cli.main(["sleeper", "exclude", "nobody_by_this_name"])
    fake_sleeper.failures.extend([500] * 10)
    with pytest.raises(SystemExit, match=r"could not look the user up .* nothing was changed"):
        cli.main(["sleeper", "exclude", "anna_drafts"])
    assert not privacy.DEFAULT_EXCLUSIONS_FILE.exists()
    damaged = tmp_path / "list"
    damaged.write_text("this is not a list\n")
    with pytest.raises(SystemExit, match=r"cannot update the exclusion list: .*line 1"):
        cli.main(["sleeper", "exclude", BEN, "--is-id", "--exclusions", str(damaged)])
    assert damaged.read_text() == "this is not a list\n"


def test_no_one_is_profiled_when_the_exclusion_list_cannot_be_read(
    fake_sleeper: FakeSleeperAPI,
    models_dir: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """If we can't tell who asked to be left out, we leave everyone out."""
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    fake_sleeper.add_other_draft({ANNA: 3}, draft_id=OTHER_DRAFT, league_type=1)
    _add_adp(models_dir, "2026/ppr-sf")
    damaged = tmp_path / "list"
    damaged.write_text("this is not a list\n")
    args = _predict_args(models_dir, "--slot", "1", "--top", "3", "--exclusions", str(damaged))
    assert cli.main(args) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[3] == (
        "past drafts: none used (the exclusion list could not be read, so no past drafts are used)"
    )
    assert any("Player 5029" in line for line in out)  # the prediction is still there
    assert _user_calls(fake_sleeper) == []
    assert not any(LAST_YEAR in call for call in fake_sleeper.calls)


def test_profile_calls_are_paced_below_sleepers_limit() -> None:
    limiter = REAL_PROFILE_LIMITER()
    assert limiter is not None
    assert limiter.per_minute == sleeper_cli.PROFILE_CALLS_PER_MINUTE == 600
    assert limiter.max_wait_seconds is None  # it waits its turn; it never gives up


# ------------------------------------------------------------------ season stats


def _serve_stats(fake: FakeSleeperAPI, by_season: dict[str, Any]) -> list[str]:
    import httpx

    from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL

    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        season = request.url.path.rsplit("/", 1)[-1]
        asked.append(season)
        assert request.url.params.get_list("position[]") == ["QB", "RB", "WR", "TE", "K", "DEF"]
        assert request.url.params["season_type"] == "regular"
        if season not in by_season:
            return httpx.Response(200, content=b"null")  # Sleeper's "not found"
        return httpx.Response(200, json=by_season[season])

    fake.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/stats/nfl/").mock(
        side_effect=answer
    )
    return asked


def test_stats_saves_one_file_per_season(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    rows = {
        "2015": [{"player_id": "1", "stats": {"pts_ppr": 10.0, "gp": 16}}],
        "2016": [{"player_id": "1", "stats": {"pts_ppr": 12.0, "gp": 15}}],
    }
    asked = _serve_stats(fake_sleeper, rows)
    out = tmp_path / "stats"
    args = ["sleeper", "stats", "--season", "2016", "--season", "2015", "--season", "2015"]
    assert cli.main([*args, "--out", str(out)]) == 0
    assert asked == ["2015", "2016"]  # each season once, in order
    for season, payload in rows.items():
        assert json.loads((out / f"stats-{season}.json").read_text()) == payload
    assert sorted(p.name for p in out.iterdir()) == ["stats-2015.json", "stats-2016.json"]
    assert fake_sleeper.calls == []  # nothing went to the published API


def test_stats_never_replaces_a_saved_season(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    asked = _serve_stats(fake_sleeper, {"2015": []})
    (tmp_path / "stats-2015.json").write_text("kept\n")
    with pytest.raises(SystemExit, match="already exists"):
        cli.main(["sleeper", "stats", "--season", "2015", "--out", str(tmp_path)])
    assert asked == []
    assert (tmp_path / "stats-2015.json").read_text() == "kept\n"


def test_stats_refuses_an_answer_that_is_no_list(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    _serve_stats(fake_sleeper, {"2016": {"not": "a list"}})
    with pytest.raises(SystemExit, match="no list"):
        cli.main(["sleeper", "stats", "--season", "2016", "--out", str(tmp_path)])
    with pytest.raises(SystemExit, match="could not read 2015"):  # Sleeper's "null"
        cli.main(["sleeper", "stats", "--season", "2015", "--out", str(tmp_path)])
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("season", ["2008", "3000", "15", "2015x"])
def test_stats_refuses_odd_seasons(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, season: str
) -> None:
    asked = _serve_stats(fake_sleeper, {})
    with pytest.raises(SystemExit, match="--season"):
        cli.main(["sleeper", "stats", "--season", season, "--out", str(tmp_path)])
    assert asked == []


def test_stats_caps_the_seasons_per_run(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    many = [arg for year in range(2005, 2027) for arg in ("--season", str(year))]
    with pytest.raises(SystemExit, match="1 to 20 seasons"):
        cli.main(["sleeper", "stats", *many, "--out", str(tmp_path)])
