"""``news arms`` (#637) rehearsed on made-up values through the command line: collect,
events, captures, arms, seal, verify; then the known answers and the refusals."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from ontheclock.adapters.sleeper.snapshots import SnapshotStore
from ontheclock.cli import main
from ontheclock.inseason.store import CaptureStore
from ontheclock.news import arms
from ontheclock.news import cli as news_cli
from ontheclock.news.events import parse_event
from ontheclock.news.evidence import EvidenceStore
from ontheclock.news.fetch import Fetcher
from ontheclock.news.ranks import RanksError, parse_ranks
from ontheclock.news.reference import snapshot_history
from ontheclock.nflverse.tables import BASE_URL
from tests.unit.news.test_ranks import ids_csv, parquet
from tests.unit.news.test_ranks import rows as ranking
from tests.unit.news.test_seal import (  # noqa: F401 (pytest fixtures)
    Clock,
    Stamps,
    authority,
    clock,
    stamps,
    tsa,
)

URL = f"{BASE_URL}/trades/trades.csv"
NEWS_AT = datetime(2027, 8, 20, 9, 0, tzinfo=UTC)
BEFORE = datetime(2027, 8, 10, 12, 0, tzinfo=UTC)
CUTOFF = datetime(2027, 8, 27, 23, 0, tzinfo=UTC)
NEWEST = datetime(2027, 8, 27, 12, 0, tzinfo=UTC)
AFTER = CUTOFF + timedelta(hours=10)
DEADLINE = datetime(2027, 9, 9, 0, 0, tzinfo=UTC)
JORDAN, SAM, PAT, LOU = "4881", "4882", "4883", "4884"
NAMES = {JORDAN: "Jordan Example", SAM: "Sam Second", PAT: "Pat Third", LOU: "Lou Fourth"}
QUOTES = {player: f"news about {name} today" for player, name in NAMES.items()}
BODY = "trade_id,season,trade_date,gave,received\n" + "".join(
    f"1,2027,2027-08-20,KC,{quote}\n" for quote in QUOTES.values()
)


def payload(points: dict[str, float] | None = None, season: str = "2027") -> list[dict[str, Any]]:
    wanted = {JORDAN: 170.0, SAM: 200.0, PAT: 90.0, LOU: 80.0} | (points or {})
    wanted |= {str(i): float(i) for i in range(100, 220)}
    rows: list[dict[str, Any]] = [
        {
            "player_id": player,
            "player": {"position": "RB"},
            "season": season,
            "stats": {"pts_ppr": value, "rec": value / 10, "gp": 18.0, "adp_ppr": 12.0},
        }
        for player, value in wanted.items()
    ]
    rows.append({"player_id": "9999", "season": season, "stats": {"adp_ppr": 300.0}})
    return rows


def capture(folder: Path, when: datetime, rows: list[dict[str, Any]]) -> None:
    """What the server keeps: the rows that have points."""
    kept = [r for r in rows if "pts_ppr" in r["stats"]]
    CaptureStore(folder, min_free_bytes=0).record(
        "season-projections", "2027", kept, when, rows=len(kept)
    )


def snapshot(folder: Path, when: datetime, rows: list[dict[str, Any]]) -> None:
    SnapshotStore(folder).record("2027", rows, when)


def event(player: str, kind: str, seq: int = 1, **more: Any) -> dict[str, Any]:
    return {
        "class": kind,
        "player_id": player,
        "player_name": NAMES[player],
        "confidence": "high",
        "evidence": [{"seq": seq, "url": URL, "quote": QUOTES[player]}],
    } | more


SUSPENDED = event(JORDAN, "suspension", games=6)


class Setup:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.evidence = root / "news"
        self.captures = root / "captures"
        self.snapshots = root / "snapshots"
        self.out = root / "arms"

    def log(self, *more: datetime) -> None:
        store = EvidenceStore(self.evidence)
        store.append("nflverse.trades", URL, BODY.encode(), NEWS_AT)
        for number, when in enumerate(more):
            store.append("nflverse.trades", URL, (BODY + "x" * (number + 1)).encode(), when)

    def events(self, *events: dict[str, Any], name: str = "events.json") -> Path:
        path = self.root / name
        path.write_text(json.dumps(list(events)), encoding="utf-8")
        return path

    def run(self, *events: Path, out: Path | None = None, more: tuple[str, ...] = ()) -> int:
        args = ["news", "arms", "--season", "2027", "--cutoff", CUTOFF.isoformat()]
        args += ["--events", *map(str, events), "--evidence", str(self.evidence)]
        args += ["--out", str(out or self.out), *more]
        if "--snapshots" not in more and self.snapshots.exists():
            args += ["--snapshots", str(self.snapshots)]
        if "--captures" not in more and self.captures.exists():
            args += ["--captures", str(self.captures)]
        return main(args)

    def ranks(self, ecr: dict[str, float], scraped: str = "2027-08-27") -> Path:
        players = [{"playerId": p, "position": "RB", "ecr": v} for p, v in ecr.items()]
        body = {"scrapeDate": scraped, "source": "made up", "sha256": "0" * 64}
        path = self.root / "ranks.json"
        path.write_text(json.dumps(body | {"players": players}), encoding="utf-8")
        return path

    def points(self, arm: str, player: str) -> float:
        rows = json.loads((self.out / f"{arm}.json").read_bytes())
        return float(next(r for r in rows if r["player_id"] == player)["stats"]["pts_ppr"])

    def status(self, player: str) -> list[str]:
        report = json.loads((self.out / "report.json").read_bytes())
        return [e["status"] for e in report["events"] if e["playerId"] == player]


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fixed = Clock()
    fixed.now = CUTOFF + timedelta(hours=10)
    monkeypatch.setattr(news_cli, "_now", fixed)
    return fixed


@pytest.fixture
def setup(tmp_path: Path, now: Clock) -> Setup:
    return Setup(tmp_path)


def usual(setup: Setup) -> None:
    setup.log()
    capture(setup.captures, BEFORE, payload())
    capture(setup.captures, NEWEST, payload())


def test_rehearsal_from_collect_to_a_verified_seal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    stamps: Stamps,  # noqa: F811
    clock: Clock,  # noqa: F811
) -> None:
    setup = Setup(tmp_path)
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=BODY)))
    monkeypatch.setattr(
        news_cli, "Fetcher", lambda: Fetcher(client=client, sleep=lambda s: None, min_interval=0)
    )
    clock.now = NEWS_AT
    collect = ["news", "collect", "--out", str(setup.evidence), "--seasons", "2027"]
    assert main([*collect, "--sources", "nflverse.trades"]) == 0
    capture(setup.captures, BEFORE, payload())
    capture(setup.captures, NEWEST, payload())
    events = setup.events(SUSPENDED)
    scrape = setup.root / "r.parquet"
    ids = setup.root / "ids.csv"
    parquet(scrape, ranking("2027-08-27"))
    ids_csv(ids)

    clock.now = CUTOFF + timedelta(hours=1)
    ranked = setup.root / "ranks.json"
    args = ["news", "ranks", "--cutoff", CUTOFF.isoformat(), "--out", str(ranked)]
    assert main([*args, "--source", str(scrape), "--ids", str(ids)]) == 0
    capsys.readouterr()
    more = ("--deadline", DEADLINE.isoformat(), "--ranks", str(ranked))
    assert setup.run(events, more=more) == 0
    printed = capsys.readouterr().out.strip().splitlines()[-1]
    assert printed.startswith("ontheclock news seal ")
    # run exactly the command that was printed
    assert main(printed.split()[1:]) == 0
    record = EvidenceStore(setup.evidence).records()[-1]
    verify = ["news", "seal", "--verify", "--out", str(setup.evidence)]
    verify += ["--protocol", f"{CUTOFF.isoformat()}={DEADLINE.isoformat()}"]
    verify += ["--require", "sleeper", "sleeper-news", "sleeper-ranks", "sleeper-news-ranks"]
    assert main([*verify, "--expect", f"{record.seq}:{record.hash}"]) == 0


def test_a_suspension_on_an_unmoved_line(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    usual(setup)
    assert setup.run(setup.events(SUSPENDED)) == 0
    assert setup.points("sleeper", JORDAN) == 170.0
    assert setup.points("sleeper-news", JORDAN) == pytest.approx(110.0)
    assert setup.status(JORDAN) == ["applied"]
    rows = json.loads((setup.out / "sleeper-news.json").read_bytes())
    jordan = next(r for r in rows if r["player_id"] == JORDAN)
    assert jordan["stats"]["rec"] == pytest.approx(11.0)
    assert (jordan["stats"]["gp"], jordan["stats"]["adp_ppr"]) == (18.0, 12.0)
    assert "9999" not in {r["player_id"] for r in rows}  # no points, not forecast
    text = capsys.readouterr().out
    assert f"captures {BEFORE.isoformat()}: 170 points" in text
    assert "suspension: 1 applied" in text
    assert "DEADLINE-FROM-THE-PLAN" in text


def test_nothing_changes_when_sleeper_already_cut(setup: Setup) -> None:
    setup.log()
    capture(setup.captures, BEFORE, payload())
    capture(setup.captures, NEWEST, payload({JORDAN: 110.0}))
    assert setup.run(setup.events(SUSPENDED)) == 0
    assert setup.status(JORDAN) == ["already in the projection"]
    assert (setup.out / "sleeper.json").read_bytes() == (
        setup.out / "sleeper-news.json"
    ).read_bytes()


@pytest.mark.parametrize("cut_at", [NEWS_AT - timedelta(days=15), datetime(2027, 4, 5, tzinfo=UTC)])
def test_news_sleeper_cut_long_before_it_was_collected_is_not_priced_again(
    setup: Setup, cut_at: datetime
) -> None:
    setup.log()
    capture(setup.captures, cut_at - timedelta(days=3), payload())
    capture(setup.captures, cut_at, payload({JORDAN: 110.0}))
    capture(setup.captures, BEFORE, payload({JORDAN: 110.0}))  # inside the window
    capture(setup.captures, NEWEST, payload({JORDAN: 110.0}))
    assert setup.run(setup.events(SUSPENDED)) == 0
    assert setup.points("sleeper-news", JORDAN) == 110.0
    assert setup.status(JORDAN) == ["already in the projection"]


def test_a_copy_at_the_cutoff_itself_is_used(setup: Setup) -> None:
    usual(setup)
    capture(setup.captures, CUTOFF, payload({JORDAN: 171.0}))
    assert setup.run(setup.events()) == 0
    assert setup.points("sleeper", JORDAN) == 171.0


def test_two_folders_with_the_same_file_names_are_both_read(tmp_path: Path) -> None:
    snapshot(tmp_path / "one", BEFORE, payload())
    snapshot(tmp_path / "two", BEFORE, payload({JORDAN: 150.0}))
    stores = [SnapshotStore(tmp_path / "one"), SnapshotStore(tmp_path / "two")]
    found = snapshot_history(stores, "2027", [JORDAN])
    assert sorted(s.points for s in found[JORDAN]) == [150.0, 170.0]


@pytest.mark.parametrize(
    ("minimum", "confidence", "status"),
    [("high", "medium", "below the minimum confidence"), ("low", "low", "applied")],
)
def test_the_minimum_confidence_asked_for_is_used(
    setup: Setup, minimum: str, confidence: str, status: str
) -> None:
    usual(setup)
    path = setup.events(event(JORDAN, "suspension", games=6, confidence=confidence))
    assert setup.run(path, more=("--minimum", minimum)) == 0
    assert setup.status(JORDAN) == [status]


def test_of_two_equal_reports_the_first_known_sets_the_window(setup: Setup) -> None:
    later_at = NEWS_AT + timedelta(days=3)
    setup.log(later_at)
    capture(setup.captures, NEWS_AT - timedelta(days=13), payload())  # only in the first's window
    capture(setup.captures, NEWEST, payload())
    early = event(JORDAN, "suspension", games=6)
    # a later report whose id sorts first, so that only the time it was known puts it second
    full = QUOTES[JORDAN]
    quotes = [full[i:] for i in range(12)] + [full[:i] for i in range(26, len(full))]
    late = next(
        candidate
        for quote in quotes
        for candidate in [early | {"evidence": [{"seq": 2, "url": URL, "quote": quote}]}]
        if parse_event(candidate).id < parse_event(early).id
    )
    assert setup.run(setup.events(late, early)) == 0
    report = json.loads((setup.out / "report.json").read_bytes())
    statuses = {e["id"]: e["status"] for e in report["events"]}
    assert statuses == {
        parse_event(early).id: "applied",
        parse_event(late).id: "repeat of another report",
    }


def test_events_are_counted_once_and_written_in_id_order(setup: Setup) -> None:
    setup.log(NEWS_AT + timedelta(days=1), AFTER)
    capture(setup.captures, BEFORE, payload())
    capture(setup.captures, NEWEST, payload())
    events = [
        event(player, "camp_report", seq=seq, detail=detail)
        for player in (JORDAN, SAM, PAT, LOU)
        for seq, detail in ((1, "positive"), (2, "negative"), (3, "positive"))
    ]
    one = setup.events(*events, name="one.json")
    two = setup.events(*reversed(events), name="two.json")
    assert setup.run(one, two) == 0
    for name, key in (("events.json", None), ("report.json", "events")):
        written = json.loads((setup.out / name).read_bytes())
        ids = (
            [parse_event(e).id for e in written] if key is None else [e["id"] for e in written[key]]
        )
        assert ids == sorted(set(ids))
        assert len(ids) == (8 if key is None else 12)  # four were known after the cutoff


@pytest.mark.parametrize(
    ("age", "warned"), [(timedelta(days=8), False), (timedelta(8, 3600), True)]
)
def test_the_warning_starts_after_eight_days(
    setup: Setup, capsys: pytest.CaptureFixture[str], age: timedelta, warned: bool
) -> None:
    setup.log()
    capture(setup.captures, CUTOFF - age, payload())
    assert setup.run(setup.events()) == 0
    assert ("WARNING" in capsys.readouterr().out) is warned


def test_a_copy_after_the_cutoff_is_never_read(setup: Setup) -> None:
    usual(setup)
    capture(setup.captures, CUTOFF + timedelta(minutes=1), payload({JORDAN: 1.0}))
    later = CaptureStore(setup.captures)
    later.path_of(later.entries()[-1].file).write_bytes(b"not even gzip: reading it fails")
    assert setup.run(setup.events(SUSPENDED)) == 0
    assert setup.points("sleeper", JORDAN) == 170.0
    assert setup.points("sleeper-news", JORDAN) == pytest.approx(110.0)


def test_both_stores_are_merged_by_time(setup: Setup) -> None:
    setup.log()
    snapshot(setup.snapshots, BEFORE, payload({JORDAN: 170.0}))
    capture(setup.captures, BEFORE + timedelta(days=1), payload({JORDAN: 160.0}))
    snapshot(setup.snapshots, NEWEST - timedelta(hours=2), payload({JORDAN: 150.0}))
    capture(setup.captures, NEWEST, payload({JORDAN: 140.0}))
    found = snapshot_history(
        [SnapshotStore(setup.snapshots), CaptureStore(setup.captures)], "2027", [JORDAN], CUTOFF
    )
    assert [s.points for s in found[JORDAN]] == [170.0, 160.0, 150.0, 140.0]
    assert setup.run(setup.events(SUSPENDED)) == 0
    assert setup.points("sleeper", JORDAN) == 140.0  # the newest of either
    assert setup.points("sleeper-news", JORDAN) == pytest.approx(110.0)  # 170 before the news


@pytest.mark.parametrize("keep", ["snapshots", "captures"])
def test_one_store_alone_is_enough_and_gives_the_same_bytes(setup: Setup, keep: str) -> None:
    setup.log()
    add = snapshot if keep == "snapshots" else capture
    add(getattr(setup, keep), BEFORE, payload())
    add(getattr(setup, keep), NEWEST, payload())
    assert setup.run(setup.events(SUSPENDED)) == 0
    assert setup.points("sleeper-news", JORDAN) == pytest.approx(110.0)
    rows = json.loads((setup.out / "sleeper.json").read_bytes())
    assert [r["player_id"] for r in rows] == sorted(
        r["player_id"] for r in payload() if "pts_ppr" in r["stats"]
    )


def test_every_other_status_is_reported(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    setup.log(AFTER)
    capture(setup.captures, BEFORE, payload())
    capture(setup.captures, NEWEST, payload())
    first = setup.events(
        event(SAM, "injury", detail="out_for_season"),
        event(SAM, "suspension", games=2),
        event(PAT, "role_change", detail="up"),
        event(LOU, "suspension", games=4, confidence="low"),
        event(JORDAN, "suspension", seq=2, games=6),
        {
            "class": "coaching_change",
            "team": "KC",
            "detail": "head_coach",
            "confidence": "high",
            "evidence": [{"seq": 1, "url": URL, "quote": "a quote that is not there"}],
        },
    )
    assert setup.run(first) == 0
    assert setup.points("sleeper-news", SAM) == 0.0
    assert setup.points("sleeper-news", JORDAN) == 170.0
    assert sorted(setup.status(SAM)) == ["applied", "no games left after another event"]
    assert setup.status(PAT) == ["unpriced"]
    assert setup.status(LOU) == ["below the minimum confidence"]
    assert setup.status(JORDAN) == ["evidence fetched after the cutoff"]
    assert setup.status(None) == ["evidence does not check out"]  # type: ignore[arg-type]
    report = json.loads((setup.out / "report.json").read_bytes())
    assert report["counts"]["suspension"] == {
        "below the minimum confidence": 1,
        "evidence fetched after the cutoff": 1,
        "no games left after another event": 1,
    }
    usable = json.loads((setup.out / "events.json").read_bytes())
    assert len(usable) == 4


def test_conflicts_repeats_and_missing_players(setup: Setup) -> None:
    setup.log()
    capture(setup.captures, BEFORE, payload())
    newest = [r for r in payload() if r["player_id"] != PAT]
    capture(setup.captures, NEWEST, newest)
    path = setup.events(
        event(SAM, "injury", detail="out_long"),
        event(SAM, "injury", detail="back_by_week_1"),
        event(JORDAN, "suspension", games=6),
        event(JORDAN, "suspension", games=6, confidence="medium")
        | {"evidence": [{"seq": 1, "url": URL, "quote": "about Jordan Example"}]},
        event(PAT, "injury", detail="out_for_season"),
        event(PAT, "retirement"),
    )
    assert setup.run(path) == 0
    assert setup.status(SAM) == ["conflicting reports"] * 2
    assert sorted(setup.status(JORDAN)) == ["applied", "repeat of another report"]
    assert sorted(setup.status(PAT)) == ["player not in the newest copy", "unpriced"]


def test_a_gap_before_the_event_is_reported_not_guessed(setup: Setup) -> None:
    setup.log()
    capture(setup.captures, NEWS_AT - timedelta(days=15), payload({JORDAN: 300.0}))
    capture(setup.captures, NEWEST, payload())
    assert setup.run(setup.events(SUSPENDED)) == 0
    assert setup.points("sleeper-news", JORDAN) == 170.0
    assert setup.status(JORDAN) == ["no earlier copy"]
    detail = json.loads((setup.out / "report.json").read_bytes())["events"][0]["detail"]
    assert detail == (
        "no copy with his points from 2027-08-06 to 2027-08-19 (last one before that: 2027-08-05)"
    )


def test_the_same_inputs_give_the_same_bytes(tmp_path: Path, setup: Setup) -> None:
    usual(setup)
    one = setup.events(SUSPENDED, name="one.json")
    two = setup.events(event(PAT, "camp_report", detail="positive"), name="two.json")
    assert setup.run(one, two) == 0
    again = tmp_path / "again"
    assert setup.run(two, one, out=again) == 0
    names = sorted(p.name for p in setup.out.iterdir())
    assert names == ["effects.json", "events.json", "report.json", "sleeper-news.json",
                     "sleeper.json"]  # fmt: skip
    for name in names:
        assert (setup.out / name).read_bytes() == (again / name).read_bytes()


def test_an_effect_map_given_is_the_one_used_and_sealed(setup: Setup) -> None:
    usual(setup)
    effects = setup.root / "map.json"
    text = json.dumps(
        {"version": 1, "fitted_on": "made up", "effects": {"injury:out_long": {"games_share": 0.5}}}
    )
    effects.write_text(text, encoding="utf-8")
    path = setup.events(event(SAM, "injury", detail="out_long"))
    assert setup.run(path, more=("--effects", str(effects))) == 0
    assert setup.points("sleeper-news", SAM) == pytest.approx(100.0)
    assert (setup.out / "effects.json").read_text(encoding="utf-8") == text


def test_another_arm_is_one_more_entry(setup: Setup) -> None:
    usual(setup)
    # it builds on the news arm's finished line
    copy = arms.Arm("copy", lambda inputs, earlier: arms.Built(earlier["sleeper-news"].rows))
    request = arms.Request(
        "2027",
        CUTOFF,
        (setup.events(SUSPENDED),),
        setup.evidence,
        setup.out,
        captures=setup.captures,
    )
    done = arms.build(request, (*arms.ARMS, copy))
    assert (setup.out / "copy.json").read_bytes() == (setup.out / "sleeper-news.json").read_bytes()
    assert "--require sleeper sleeper-news copy " in done.lines[-1]


def test_paths_with_spaces_are_quoted_for_the_shell(monkeypatch: pytest.MonkeyPatch) -> None:
    assert arms._quoted("data/arms/a.json") == "data/arms/a.json"
    monkeypatch.setattr(os, "name", "posix")
    assert arms._quoted("a b") == "'a b'"
    monkeypatch.setattr(os, "name", "nt")
    assert arms._quoted("C:\\it's here") == "'C:\\it''s here'"


@pytest.mark.parametrize(
    ("break_it", "message"),
    [
        ("no store", "give --snapshots, --captures or both"),
        ("empty folder", "has no manifest.jsonl"),
        ("only later copies", "no copy of season 2027 at or before the cutoff"),
        ("bad event", "event 0 rejected"),
        ("no log", "has no evidence log"),
        ("broken chain", "the chain is broken"),
        ("wrong season", "holds season 2026, not 2027"),
    ],
)
def test_bad_inputs_write_nothing(
    setup: Setup, capsys: pytest.CaptureFixture[str], break_it: str, message: str
) -> None:
    events = setup.events({"class": "nonsense"} if break_it == "bad event" else SUSPENDED)
    more: tuple[str, ...] = ()
    if break_it != "no log":
        setup.log()
    if break_it == "empty folder":
        more = ("--captures", str(setup.root))
    elif break_it == "only later copies":
        capture(setup.captures, AFTER, payload())
    elif break_it == "wrong season":
        capture(setup.captures, NEWEST, payload(season="2026"))
    elif break_it != "no store":
        capture(setup.captures, BEFORE, payload())
        capture(setup.captures, NEWEST, payload({JORDAN: 1.0}))
    if break_it == "broken chain":
        manifest = setup.captures / "manifest.jsonl"
        manifest.write_text("".join(manifest.read_text().splitlines(True)[1:]))
    assert setup.run(events, more=more) == 1
    assert message in capsys.readouterr().err
    assert not setup.out.exists()


def test_the_cutoff_must_have_passed(
    setup: Setup, now: Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    usual(setup)
    now.now = CUTOFF - timedelta(minutes=1)
    assert setup.run(setup.events(SUSPENDED)) == 1
    assert "the cutoff has not passed" in capsys.readouterr().err
    assert not setup.out.exists()


def line(player: str, position: str, points: float) -> dict[str, Any]:
    stats = {"pts_ppr": points, "rec": points / 10, "gp": 18.0, "adp_ppr": 12.0}
    who = {"position": position}
    return {"player_id": player, "season": "2027", "player": who, "stats": stats}


def five_backs() -> list[dict[str, Any]]:
    backs = {"1": 200.0, "2": 180.0, JORDAN: 160.0, "4": 120.0, SAM: 100.0}
    rows = [line(player, "RB", points) for player, points in backs.items()]
    rows += [line("50", "WR", 90.0), line("60", "K", 130.0)]
    return rows + [line(str(i), "DEF", float(i)) for i in range(100, 220)]


def test_the_ranks_arms_on_a_hand_worked_position(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.log()
    capture(setup.captures, BEFORE, five_backs())
    capture(setup.captures, NEWEST, five_backs())
    # "2" has no rank; "4" and SAM tie, so the higher projection goes first
    ranked = setup.ranks({JORDAN: 1, "4": 2, SAM: 2, "1": 3, "50": 9, "60": 1})
    events = setup.events(SUSPENDED, event(SAM, "injury", detail="out_for_season"))
    assert setup.run(events, more=("--ranks", str(ranked))) == 0
    players = ["1", "2", JORDAN, "4", SAM, "50", "60"]
    expected = {
        "sleeper": [200, 180, 160, 120, 100, 90, 130],
        "sleeper-news": [200, 180, 160 * 11 / 17, 120, 0, 90, 130],
        "sleeper-ranks": [175, 180, 170, 130, 105, 90, 130],
        "sleeper-news-ranks": [175, 180, 127.6471, 130, 0, 90, 130],
    }
    for arm, points in expected.items():
        found = [setup.points(arm, player) for player in players]
        assert found == pytest.approx(points, abs=1e-4), arm
    ranked_backs = ["1", JORDAN, "4", SAM]
    assert sum(setup.points("sleeper-ranks", p) for p in ranked_backs) == pytest.approx(580.0)
    rows = json.loads((setup.out / "sleeper-ranks.json").read_bytes())
    one = next(r for r in rows if r["player_id"] == "1")["stats"]
    assert one["rec"] == pytest.approx(17.5)  # the whole line, by one factor
    assert (one["gp"], one["adp_ppr"]) == (18.0, 12.0)
    assert (setup.out / "ranks.json").read_bytes() == ranked.read_bytes()
    printed = capsys.readouterr().out.strip().splitlines()[-1]
    assert "--support ranks=" in printed
    assert str(setup.out / "ranks.json") in printed
    report = json.loads((setup.out / "report.json").read_bytes())
    assert (report["ranks"]["playersMixed"], report["skippedArms"]) == (5, [])


def test_without_ranks_their_arms_are_skipped_and_said_so(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    usual(setup)
    assert setup.run(setup.events(SUSPENDED)) == 0
    text = capsys.readouterr().out
    assert "skipped sleeper-ranks, sleeper-news-ranks: no --ranks file" in text
    assert not (setup.out / "sleeper-ranks.json").exists()
    assert "--support ranks=" not in text.splitlines()[-1]
    assert "--arm sleeper-ranks=" not in text.splitlines()[-1]


def test_equal_ranks_go_to_the_higher_projection_then_the_lower_id() -> None:
    rows = {
        player: {"player_id": player, "player": {"position": "RB"}, "stats": {"pts_ppr": points}}
        for player, points in {"10": 140.0, "9": 100.0, "8": 100.0, "7": 60.0}.items()
    }
    # "7" is ranked first. Then "10" by projection, though its id is the highest, and "8"
    # before "9" by id: each gets the next number down
    numbers = arms.rank_numbers(rows, {"10": 1.0, "9": 1.0, "8": 1.0, "7": 0.5})
    assert numbers == {"7": 140.0, "10": 100.0, "8": 100.0, "9": 60.0}


def test_the_cutoffs_day_is_its_utc_day() -> None:
    # 20:00 five hours behind UTC on 27 August is 28 August
    late = datetime.fromisoformat("2027-08-27T20:00:00-05:00")
    body = {
        "scrapeDate": "2027-08-28",
        "source": "x",
        "sha256": "y",
        "players": [{"playerId": "1", "position": "RB", "ecr": 1}],
    }
    assert parse_ranks(json.dumps(body), late).scraped.day == 28
    with pytest.raises(RanksError, match="more than 14 days old"):
        parse_ranks(json.dumps(body | {"scrapeDate": "2027-08-13"}), late)


@pytest.mark.parametrize(
    ("scraped", "message"),
    [
        ("2027-08-28", "dated after the cutoff"),
        ("2027-08-12", "more than 14 days old"),
    ],
)
def test_ranks_from_the_wrong_time_write_nothing(
    setup: Setup, capsys: pytest.CaptureFixture[str], scraped: str, message: str
) -> None:
    usual(setup)
    ranked = setup.ranks({JORDAN: 1}, scraped)
    assert setup.run(setup.events(SUSPENDED), more=("--ranks", str(ranked))) == 1
    assert message in capsys.readouterr().err
    assert not setup.out.exists()


@pytest.mark.parametrize("scraped", ["2027-08-27", "2027-08-13"])
def test_ranks_at_either_end_of_the_window_are_used(setup: Setup, scraped: str) -> None:
    usual(setup)
    ranked = setup.ranks({JORDAN: 1}, scraped)
    assert setup.run(setup.events(), more=("--ranks", str(ranked))) == 0


@pytest.mark.parametrize(
    "players",
    [
        [],
        [{"playerId": "1", "position": "K", "ecr": 1}],
        [{"playerId": "1", "position": "RB", "ecr": 0}],
        [{"playerId": "1", "position": "RB", "ecr": "1"}],
        [{"playerId": "1", "position": "RB", "ecr": 1}] * 2,
    ],
)
def test_a_bad_ranks_file_is_refused(players: list[dict[str, Any]]) -> None:
    body = {"scrapeDate": "2027-08-27", "source": "x", "sha256": "y", "players": players}
    with pytest.raises(RanksError):
        parse_ranks(json.dumps(body), CUTOFF)


# ------------------------------------------------------------ --check, before the reading


def check(setup: Setup, *folders: str) -> int:
    args = ["news", "arms", "--check", "--season", "2027", "--cutoff", CUTOFF.isoformat()]
    for folder in folders or ("captures",):
        args += [f"--{folder}", str(setup.root / folder)]
    return main(args)


def files_in(root: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_check_names_the_copy_it_would_use_and_writes_nothing(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    capture(setup.captures, BEFORE, payload())
    capture(setup.captures, NEWEST, payload())
    capture(setup.captures, CUTOFF + timedelta(minutes=1), payload({JORDAN: 1.0}))
    before = files_in(setup.root)
    assert check(setup) == 0
    out = capsys.readouterr().out
    assert f"would use: captures {NEWEST.isoformat()} (0.5 days before the cutoff)" in out
    assert "WARNING" not in out
    assert files_in(setup.root) == before
    assert not setup.out.exists()
    assert not setup.evidence.exists()


def test_check_warns_of_an_old_copy(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    capture(setup.captures, CUTOFF - timedelta(days=9), payload())
    assert check(setup) == 0
    assert "WARNING: the newest copy is more than 8 days old" in capsys.readouterr().out


def test_check_with_only_later_copies_names_the_oldest_and_keeps_the_cutoff(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    capture(setup.captures, AFTER, payload())
    capture(setup.captures, AFTER + timedelta(days=1), payload({JORDAN: 1.0}))
    assert check(setup) == 1
    err = capsys.readouterr().err
    assert "no copy of season 2027 at or before the cutoff" in err
    assert f"the oldest copy found is captures {AFTER.isoformat()}" in err
    assert "never move the cutoff of a real seal" in err
    assert "look for an earlier copy in the other folder (--captures, --snapshots)" in err


def test_check_with_no_copy_at_all(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    CaptureStore(setup.captures, min_free_bytes=0).manifest.parent.mkdir(parents=True)
    CaptureStore(setup.captures, min_free_bytes=0).manifest.touch()
    assert check(setup) == 1
    err = capsys.readouterr().err
    assert "no copy was found at all" in err
    assert "never move the cutoff" in err


def test_check_of_two_folders_of_which_one_is_empty(
    setup: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    setup.snapshots.mkdir()
    SnapshotStore(setup.snapshots).manifest.touch()
    capture(setup.captures, NEWEST, payload())
    assert check(setup, "snapshots", "captures") == 0
    assert f"would use: captures {NEWEST.isoformat()}" in capsys.readouterr().out
    # a folder that was never filled is said, as ``arms`` itself would refuse it
    SnapshotStore(setup.snapshots).manifest.unlink()
    assert check(setup, "snapshots", "captures") == 1
    assert "has no manifest.jsonl" in capsys.readouterr().err


def test_arms_still_needs_events_and_out(setup: Setup, capsys: pytest.CaptureFixture[str]) -> None:
    usual(setup)
    args = ["news", "arms", "--season", "2027", "--cutoff", CUTOFF.isoformat()]
    assert main([*args, "--captures", str(setup.captures)]) == 1
    assert "--events and --out are needed" in capsys.readouterr().err
