from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest

from ontheclock import cli
from ontheclock.prediction.adp import AdpEntry, AdpTable
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.features import N_FEATURES, Weights
from ontheclock.prediction.models import LogitMixture, save_model
from tests.conftest import FakeSleeperAPI
from tests.prediction_helpers import POSITION_CYCLE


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
    """What `predict train --out` writes, small: a model with an autopick style and a
    2027 ADP table that knows the fixture's players (ids 4984, 5000, 5001, ...)."""
    ids = ["4984", *[str(5000 + i) for i in range(300)]]
    table = AdpTable(
        key="2027/ppr-sf",
        drafts=40,
        entries=tuple(
            AdpEntry(
                player_id=pid,
                name=f"Player {pid}",
                position=POSITION_CYCLE[i % len(POSITION_CYCLE)],
                adp=float(i + 1),
                sd=4.0,
                drafted_share=1.0,
            )
            for i, pid in enumerate(ids)
        ),
    )
    out = tmp_path / "models"
    out.mkdir()
    (out / "adp.json").write_text(json.dumps(AdpBook({table.key: table}).to_dict()))
    theta = np.zeros(N_FEATURES)
    theta[-5] = -2.0  # prefers the best player left
    style = Weights.from_vector(theta)
    sharp = Weights.from_vector(theta * 4)
    model = LogitMixture(
        components=[style], log_prior=np.log([0.6, 0.4]), autopick=sharp, name="archetypes"
    )
    save_model(model, out / "archetypes.json")
    return out


LEAGUE = "1180000000000000001"
LAST_YEAR = "1050000000000000001"  # the fixture league's previous_league_id


def _add_adp(models_dir: Path, key: str) -> None:
    """Give the saved ADP book a table for another season (same players)."""
    book = AdpBook.from_dict(json.loads((models_dir / "adp.json").read_text()))
    (table,) = [t for k, t in book.tables.items() if k == "2027/ppr-sf"]
    book.tables[key] = table.model_copy(update={"key": key})
    (models_dir / "adp.json").write_text(json.dumps(book.to_dict()))


def _predict_args(models_dir: Path, *extra: str) -> list[str]:
    return ["sleeper", "predict", SNAKE_DRAFT, "--models", str(models_dir), "--runs", "200",
            "--seed", "1", *extra]  # fmt: skip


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
        "league history: none used (an earlier season of this league could not be found)"
    )
    assert out[4] == ""  # the one reason is not repeated underneath
    # It exists, but training saw no 2026 drafts, so there is no ADP to replay it with.
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--top", "3")) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[3] == (
        "league history: none used (2026 draft left out: no ADP for that season (scoring ppr-sf))"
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
        "league history: none used "
        "(could not be read (UnexpectedPayloadError); predicting without it)"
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

    monkeypatch.setattr(cli, "starting_points", broken)
    assert cli.main(_predict_args(models_dir, "--slot", "1", "--top", "3")) == 0
    captured = capsys.readouterr()
    out = captured.out.splitlines()
    assert out[3] == (
        "league history: none used (could not be used (ValueError); predicting without it)"
    )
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
