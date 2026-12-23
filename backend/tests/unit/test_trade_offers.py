"""The trade offers a person marked (issue #780): the store, and the finder skipping them."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ontheclock.account_data import caller_key
from ontheclock.accounts import AccountStore
from ontheclock.cli import main as cli_main
from ontheclock.sealing import DataKey
from ontheclock.trades import finder
from ontheclock.trades.offers import (
    MAX_PER_ACCOUNT,
    MAX_PER_LEAGUE,
    OFFERS_FILE,
    RETURN_DAYS,
    OffersOffError,
    OfferStore,
    Status,
    report,
)
from tests.unit.test_trade_finder import _any_model, _trades, season_league

KEY = DataKey("k" * 44)
NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)


def _mark(
    store: OfferStore,
    league: str,
    gives: tuple[str, ...] = ("a1",),
    gets: tuple[str, ...] = ("b1",),
    status: Status = Status.OFFERED,
    *,
    account: str = "account:1",
    at: datetime = NOW,
    label: str = "Team B",
) -> str:
    return store.mark(
        account,
        league,
        team_id="2",
        label=label,
        gives=gives,
        gets=gets,
        week=9,
        yours=1.5,
        theirs=-0.5,
        status=status,
        now=at,
    ).idea


@pytest.fixture
def store() -> Iterator[OfferStore]:
    made = OfferStore(None, KEY)
    yield made
    made.close()


@pytest.fixture
def league(store: OfferStore) -> str:
    return store.league_tag("sleeper", "1180000000000000777")


def test_an_offer_is_kept_and_read_back(store: OfferStore, league: str) -> None:
    _mark(store, league, ("a2", "a1"), ("b1",))
    [offer] = store.offers("account:1", league)
    assert (offer.team_id, offer.label, offer.week) == ("2", "Team B", 9)
    assert (offer.gives, offer.gets) == (("a1", "a2"), ("b1",))
    assert (offer.yours, offer.theirs, offer.status, offer.at) == (
        1.5,
        -0.5,
        Status.OFFERED,
        NOW,
    )


def test_the_same_players_are_the_same_idea_whatever_the_order(
    store: OfferStore, league: str
) -> None:
    first = _mark(store, league, ("a2", "a1"), ("b1",))
    again = _mark(store, league, ("a1", "a2"), ("b1",), Status.REFUSED, at=NOW + timedelta(hours=1))
    assert first == again
    [offer] = store.offers("account:1", league)
    assert offer.status is Status.REFUSED
    assert store.count("account:1") == 1


def test_players_on_the_other_side_are_another_idea(store: OfferStore, league: str) -> None:
    _mark(store, league, ("a1",), ("b1",))
    _mark(store, league, ("a1",), ("b2",))
    _mark(store, league, ("b1",), ("a1",))
    assert store.count("account:1") == 3


def test_the_newest_mark_is_listed_first(store: OfferStore, league: str) -> None:
    _mark(store, league, ("a1",), ("b1",), at=NOW)
    _mark(store, league, ("a2",), ("b1",), at=NOW + timedelta(days=1))
    assert [o.gives for o in store.offers("account:1", league)] == [("a2",), ("a1",)]


def test_a_status_can_change_and_a_mark_can_be_undone(store: OfferStore, league: str) -> None:
    idea = _mark(store, league)
    assert store.set_status("account:1", league, idea, Status.ACCEPTED, NOW)
    assert store.offers("account:1", league)[0].status is Status.ACCEPTED
    assert not store.set_status("account:1", league, "0" * 64, Status.REFUSED)
    assert store.undo("account:1", league, idea)
    assert not store.undo("account:1", league, idea)
    assert store.offers("account:1", league) == []


def test_an_offer_and_an_accepted_idea_stay_blocked_and_a_no_comes_back_after_four_weeks(
    store: OfferStore, league: str
) -> None:
    _mark(store, league, ("a1",), ("b1",), Status.OFFERED, at=NOW - timedelta(days=90))
    _mark(store, league, ("a2",), ("b1",), Status.ACCEPTED, at=NOW - timedelta(days=90))
    _mark(store, league, ("a3",), ("b1",), Status.REFUSED, at=NOW - timedelta(days=RETURN_DAYS - 1))
    _mark(store, league, ("a4",), ("b1",), Status.NOT_INTERESTED, at=NOW - timedelta(days=3))
    _mark(store, league, ("a5",), ("b1",), Status.REFUSED, at=NOW - timedelta(days=RETURN_DAYS + 1))
    _mark(
        store,
        league,
        ("a6",),
        ("b1",),
        Status.NOT_INTERESTED,
        at=NOW - timedelta(days=RETURN_DAYS * 3),
    )
    blocked = store.blocked("account:1", league, NOW)
    assert {next(iter(g)) for g, _ in blocked} == {"a1", "a2", "a3", "a4"}


def test_one_account_cannot_read_or_change_anothers(store: OfferStore, league: str) -> None:
    idea = _mark(store, league, account="account:1")
    assert store.offers("account:2", league) == []
    assert store.blocked("account:2", league, NOW) == frozenset()
    assert not store.set_status("account:2", league, idea, Status.REFUSED)
    assert not store.undo("account:2", league, idea)
    assert store.offers("account:1", league)[0].status is Status.OFFERED
    assert store.delete_account("account:2") == 0
    assert store.count("account:1") == 1


def test_a_league_is_kept_apart_from_another(store: OfferStore, league: str) -> None:
    other = store.league_tag("espn", "1180000000000000777")
    assert other != league
    _mark(store, league)
    assert store.offers("account:1", other) == []
    assert len(store.offers("account:1")) == 1  # every league, when none is named


def test_a_league_keeps_the_newest_two_hundred(store: OfferStore, league: str) -> None:
    for i in range(MAX_PER_LEAGUE + 5):
        _mark(store, league, (f"a{i}",), ("b1",), at=NOW + timedelta(minutes=i))
    kept = store.offers("account:1", league)
    assert len(kept) == MAX_PER_LEAGUE
    assert kept[0].gives == (f"a{MAX_PER_LEAGUE + 4}",)
    assert kept[-1].gives == ("a5",)  # the five oldest went


def test_an_account_keeps_the_newest_two_thousand(store: OfferStore) -> None:
    leagues = [store.league_tag("sleeper", str(n)) for n in range(11)]
    for n, league in enumerate(leagues):
        for i in range(MAX_PER_LEAGUE):
            _mark(store, league, (f"a{i}",), ("b1",), at=NOW + timedelta(minutes=n * 1000 + i))
    assert store.count("account:1") == MAX_PER_ACCOUNT
    assert store.offers("account:1", leagues[0]) == []  # the oldest league's marks went
    assert len(store.offers("account:1", leagues[1])) == MAX_PER_LEAGUE
    assert len(store.offers("account:1", leagues[10])) == MAX_PER_LEAGUE


def test_deleting_the_account_removes_its_rows_only(store: OfferStore, league: str) -> None:
    _mark(store, league, account="account:1")
    _mark(store, league, ("a2",), account="account:1")
    _mark(store, league, account="account:2")
    assert store.delete_account("account:1") == 2
    assert store.count("account:1") == 0
    assert store.count("account:2") == 1


def test_the_file_shows_no_player_team_or_league(tmp_path: Path) -> None:
    path = tmp_path / "offers.sqlite3"
    with_file = OfferStore(path, KEY)
    league = with_file.league_tag("espn", "1180000000000000777")
    _mark(
        with_file,
        league,
        ("secretplayer1", "secretplayer2"),
        ("otherplayer9",),
        label="Secret Team Name",
    )
    _mark(with_file, league, ("deleted1",), ("deleted2",), label="Gone Team")
    with_file.delete_account("account:1")
    _mark(with_file, league, ("secretplayer3",), ("otherplayer9",), label="Secret Team Name")
    with_file.close()
    raw = b"".join(p.read_bytes() for p in tmp_path.iterdir())
    for text in (
        "secretplayer",
        "otherplayer",
        "Secret Team",
        "Gone Team",
        "deleted1",
        "1180000000000000777",
        "espn",
    ):
        assert text.encode() not in raw, text


def test_a_server_without_a_data_key_keeps_nothing() -> None:
    off = OfferStore(None, None)
    assert not off.enabled
    assert off.offers("account:1") == []
    off.close()
    off = OfferStore(None, None)
    with pytest.raises(OffersOffError):
        off.league_tag("sleeper", "1")
    with pytest.raises(OffersOffError):
        off.mark(
            "account:1",
            "x",
            team_id="2",
            label="t",
            gives=["a"],
            gets=["b"],
            week=1,
            yours=0.0,
            theirs=0.0,
            status=Status.OFFERED,
        )
    off.close()


def test_a_row_sealed_with_another_key_is_left_out(tmp_path: Path) -> None:
    path = tmp_path / "offers.sqlite3"
    first = OfferStore(path, KEY)
    league = first.league_tag("sleeper", "1")
    _mark(first, league)
    first.close()
    other = OfferStore(path, DataKey("z" * 44))
    assert other.offers("account:1") == []
    assert other.count("account:1") == 1  # still counted, so deleting it is possible
    other.close()


def test_an_idea_names_one_to_twenty_players(store: OfferStore, league: str) -> None:
    with pytest.raises(ValueError, match="between one and twenty"):
        _mark(store, league, (), ())


# ---------------------------------------------------------------- an offer becomes accepted


def test_an_offered_idea_turns_accepted_once_the_players_have_moved(
    store: OfferStore, league: str
) -> None:
    _mark(store, league, ("a1",), ("b1", "b2"))
    mine = ["x", "a2"]
    theirs = {"2": ["b3", "y"], "3": ["z"]}
    assert store.settle("account:1", league, mine, theirs, NOW) == 0  # nothing moved
    mine = ["x", "b1", "b2"]
    assert store.settle("account:1", league, mine, theirs, NOW) == 0  # a1 not on their team
    theirs = {"2": ["a1", "y"], "3": ["z"]}
    assert store.settle("account:1", league, mine, theirs, NOW) == 1
    assert store.offers("account:1", league)[0].status is Status.ACCEPTED
    assert store.settle("account:1", league, mine, theirs, NOW) == 0  # once


def test_only_an_offered_idea_is_settled(store: OfferStore, league: str) -> None:
    _mark(store, league, ("a1",), ("b1",), Status.REFUSED)
    _mark(store, league, ("a2",), ("b2",), Status.NOT_INTERESTED)
    assert store.settle("account:1", league, ["b1", "b2"], {"2": ["a1", "a2"]}, NOW) == 0


def test_a_team_that_is_gone_settles_nothing(store: OfferStore, league: str) -> None:
    _mark(store, league, ("a1",), ("b1",))
    assert store.settle("account:1", league, ["b1"], {"3": ["a1"]}, NOW) == 0


# ---------------------------------------------------------------- the finder skips marked ideas


def _blocked_of(ideas: list[finder.Idea]) -> list[tuple[frozenset[str], frozenset[str]]]:
    return [(frozenset(i.gives), frozenset(i.gets)) for i in ideas]


def test_a_marked_idea_is_replaced_by_the_next_one_that_passes() -> None:
    league, _ = season_league()
    model = _any_model()
    before = finder.find_trades(league, "1", model=model)
    assert len(before) >= 2
    skipped = _blocked_of(before[:1])
    after = finder.find_trades(league, "1", model=model, exclude=skipped)
    assert _blocked_of(after)[0] != skipped[0]
    assert skipped[0] not in _blocked_of(after)
    # the next idea of the same team stands in, or the other teams' ideas stay
    assert len(after) >= len(before) - 1
    assert _trades(before[1:]) == [t for t in _trades(after) if t in _trades(before[1:])]


def test_nothing_marked_gives_exactly_the_same_ideas() -> None:
    league, _ = season_league()
    model = _any_model()
    plain = finder.find_trades(league, "1", model=model)
    assert _trades(finder.find_trades(league, "1", model=model, exclude=())) == _trades(plain)
    assert _trades(finder.find_trades(league, "1", model=model, exclude=frozenset())) == _trades(
        plain
    )
    unrelated = [(frozenset({"nobody"}), frozenset({"no one"}))]
    assert _trades(finder.find_trades(league, "1", model=model, exclude=unrelated)) == _trades(
        plain
    )


def test_undoing_a_mark_brings_the_idea_back(store: OfferStore, league: str) -> None:
    base, _ = season_league()
    model = _any_model()
    first = finder.find_trades(base, "1", model=model)[0]
    idea = _mark(store, league, first.gives, first.gets)
    shown = finder.find_trades(
        base, "1", model=model, exclude=store.blocked("account:1", league, NOW)
    )
    assert (first.team_id, first.gives, first.gets) not in _trades(shown)
    store.undo("account:1", league, idea)
    back = finder.find_trades(
        base, "1", model=model, exclude=store.blocked("account:1", league, NOW)
    )
    assert (first.team_id, first.gives, first.gets) in _trades(back)


def test_a_no_comes_back_after_four_weeks(store: OfferStore, league: str) -> None:
    base, _ = season_league()
    model = _any_model()
    first = finder.find_trades(base, "1", model=model)[0]
    _mark(store, league, first.gives, first.gets, Status.NOT_INTERESTED, at=NOW)
    key = (first.team_id, first.gives, first.gets)

    def shown_at(now: datetime) -> list[tuple[str, tuple[str, ...], tuple[str, ...]]]:
        ideas = finder.find_trades(
            base, "1", model=model, exclude=store.blocked("account:1", league, now)
        )
        return _trades(ideas)

    assert key not in shown_at(NOW + timedelta(days=RETURN_DAYS - 1))
    assert key in shown_at(NOW + timedelta(days=RETURN_DAYS + 1))


# ---------------------------------------------------------------- the report and the command


def test_the_report_groups_offers_by_what_the_plan_cost_the_other_team(
    store: OfferStore, league: str
) -> None:
    def put(i: int, theirs: float, status: Status) -> None:
        store.mark(
            "account:1",
            league,
            team_id="2",
            label="t",
            gives=[f"a{i}"],
            gets=["b"],
            week=9,
            yours=1.0,
            theirs=theirs,
            status=status,
            now=NOW,
        )

    put(1, 0.3, Status.ACCEPTED)  # the other team gains
    put(2, -0.2, Status.ACCEPTED)
    put(3, -0.2, Status.REFUSED)
    put(4, -0.7, Status.OFFERED)
    put(5, -0.7, Status.NOT_INTERESTED)
    put(6, -1.5, Status.REFUSED)
    put(7, -3.0, Status.OFFERED)
    text = report(store.offers("account:1", league))
    rows = {line[:36].strip(): line[36:].split() for line in text.splitlines()[1:-2]}
    assert rows["other team gains"] == ["1", "1", "0", "0", "0"]
    assert rows["other team loses under 0.5 a week"] == ["2", "1", "1", "0", "0"]
    assert rows["loses 0.5 to 1"] == ["1", "0", "0", "1", "1"]
    assert rows["loses 1 to 2"] == ["1", "0", "1", "0", "0"]
    assert rows["loses over 2"] == ["1", "0", "0", "1", "0"]
    assert text.splitlines()[-2] == "6 offers; 4 answered, 2 accepted."
    assert "counter-offer" in text.splitlines()[-1]


def test_the_command_prints_one_accounts_offers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "accounts.sqlite3"
    with AccountStore(db) as accounts:
        account = accounts.create("jake")[0]
    file = OfferStore(tmp_path / OFFERS_FILE, KEY)
    _mark(file, file.league_tag("sleeper", "1"), account=caller_key(account.id))
    _mark(file, file.league_tag("sleeper", "1"), ("z",), account="account:99")
    file.close()
    monkeypatch.setenv("ONTHECLOCK_DATA_KEY", "k" * 44)
    assert cli_main(["admin", "trade-offers", "jake", "--db", str(db)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[-2] == "1 offers; 0 answered, 0 accepted."
    assert "counter-offer" in out[-1]
    monkeypatch.delenv("ONTHECLOCK_DATA_KEY")
    with pytest.raises(SystemExit, match="data key"):
        cli_main(["admin", "trade-offers", "jake", "--db", str(db)])


# ---------------------------------------------------------------- review of PR 885


def test_an_idea_is_accepted_only_when_both_sides_have_moved(
    store: OfferStore, league: str
) -> None:
    _mark(store, league, ("a1",), ("b1",))
    # what they were to give is on their team, but nothing came to the person
    assert store.settle("account:1", league, ["x"], {"2": ["a1"]}, NOW) == 0
    # what the person was to get came, but their player isn't on the other team
    assert store.settle("account:1", league, ["b1"], {"2": ["y"]}, NOW) == 0
    assert store.offers("account:1", league)[0].status is Status.OFFERED


def test_an_idea_with_nothing_on_one_side_is_never_settled_by_the_rosters(
    store: OfferStore, league: str
) -> None:
    _mark(store, league, (), ("b1",))
    _mark(store, league, ("a1",), ())
    assert store.settle("account:1", league, ["b1"], {"2": ["a1"]}, NOW) == 0


def test_a_mark_and_a_new_status_renew_the_time_the_four_weeks_count_from(
    store: OfferStore, league: str
) -> None:
    long_ago = NOW - timedelta(days=RETURN_DAYS * 2)
    _mark(store, league, ("a1",), ("b1",), Status.REFUSED, at=long_ago)
    assert store.blocked("account:1", league, NOW) == frozenset()
    _mark(store, league, ("a1",), ("b1",), Status.REFUSED, at=NOW)  # marked again
    assert len(store.blocked("account:1", league, NOW + timedelta(days=1))) == 1
    idea = _mark(store, league, ("a2",), ("b1",), Status.OFFERED, at=long_ago)
    store.set_status("account:1", league, idea, Status.REFUSED, NOW)  # answered now
    assert store.offers("account:1", league)[0].at == NOW
    assert len(store.blocked("account:1", league, NOW + timedelta(days=1))) == 2


def test_a_sealed_value_moved_to_another_row_or_account_does_not_open(
    store: OfferStore, league: str
) -> None:
    first = _mark(store, league, ("a1",), ("b1",))
    second = _mark(store, league, ("a2",), ("b2",))
    store._db.execute(
        "UPDATE offers SET data = (SELECT data FROM offers WHERE idea = ?) WHERE idea = ?",
        (first, second),
    )
    assert [o.gives for o in store.offers("account:1", league)] == [("a1",)]
    store._db.execute("UPDATE offers SET account = 'account:2' WHERE idea = ?", (first,))
    assert store.offers("account:2", league) == []
    other = store.league_tag("espn", "1")
    store._db.execute("UPDATE offers SET league = ? WHERE idea = ?", (other, second))
    assert store.offers("account:1", other) == []


def test_an_undone_mark_leaves_no_bytes_in_the_file(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "offers.sqlite3"
    kept = OfferStore(path, KEY)
    league = kept.league_tag("sleeper", "1")
    idea = _mark(kept, league, ("a1",), ("b1",))
    reader = sqlite3.connect(path)
    sealed = reader.execute("SELECT data FROM offers").fetchone()[0]
    reader.close()
    assert sealed.encode() in b"".join(p.read_bytes() for p in tmp_path.iterdir())
    kept.undo("account:1", league, idea)
    kept.close()
    assert sealed.encode() not in b"".join(p.read_bytes() for p in tmp_path.iterdir())


def test_a_players_name_is_kept_with_the_mark(store: OfferStore, league: str) -> None:
    store.mark(
        "account:1",
        league,
        team_id="2",
        label="t",
        gives=["a1"],
        gets=["b1"],
        week=9,
        yours=1.0,
        theirs=0.0,
        status=Status.OFFERED,
        names={"a1": ("Ann Arbor", "RB"), "b1": ("Bo Bunt", None), "zz": ("Not In It", "WR")},
        now=NOW,
    )
    [offer] = store.offers("account:1", league)
    assert offer.names == {"a1": ("Ann Arbor", "RB"), "b1": ("Bo Bunt", None)}
