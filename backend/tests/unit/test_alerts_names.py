"""Which league each line is about when two or more have alerts on (issue #818)."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import timedelta

import pytest

from ontheclock.alerts_push.loop import (
    MAX_LINES,
    TITLE_CHARS,
    Read,
    _compose,
    _Due,
    _lineup_link,
    _urgent_first,
    clean_title,
)
from ontheclock.alerts_push.store import League, PushStore, Told
from ontheclock.alerts_push.webpush import MAX_PAYLOAD
from tests.unit.test_alerts_loop import (
    SUNDAY,
    World,
    a_out,
    both_sunday,
    device,
    fine,
    player,
    store,  # noqa: F401 - the fixture
    week,
)

OUT = "Player A is out. Start Player B (+8.4)."


def named(name: str, squad=None, starters=None):  # type: ignore[no-untyped-def]
    return Read(replace(week(squad or a_out(), starters or ["A"]), league_name=name))


def world_of(store: PushStore, *, minutes: int = 40) -> World:  # noqa: F811
    return World(store, both_sunday(), SUNDAY - timedelta(minutes=minutes))


def test_two_leagues_due_at_once_each_under_its_own_name(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    world.watch("1", named("Alpha"))
    world.watch("2", named("Beta"))
    world.run_to(SUNDAY)
    assert world.bodies == [f"Alpha:\n{OUT}\nBeta:\n{OUT}"]


def test_two_leagues_on_and_one_due_still_names_it(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    world.watch("1", named("Alpha"))
    world.watch("2", named("Beta", fine()))
    world.run_to(SUNDAY)
    assert world.bodies == [f"Alpha:\n{OUT}"]


def test_one_league_on_is_unchanged_byte_for_byte(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    world.watch("1", named("Alpha"))
    world.run_to(SUNDAY)
    assert world.bodies == [OUT]


def test_two_unreadable_leagues_give_two_blocks_with_their_last_names(
    store: PushStore,  # noqa: F811
) -> None:
    world = World(store, both_sunday(), SUNDAY - timedelta(minutes=40))
    store.add(1, device("p"))
    for lid, title in (("1", "Alpha"), ("2", "Beta")):
        world.reads[lid] = Read(failed=True)
        store.watch(1, League("sleeper", lid, "someone", title=title))
    world.run_to(SUNDAY)
    line = "Couldn't check your Sleeper lineup. Look before kickoff."
    assert world.bodies == [f"Alpha:\n{line}\nBeta:\n{line}"]


def test_the_name_is_kept_from_the_last_good_read(store: PushStore) -> None:  # noqa: F811
    world = world_of(store, minutes=90)
    world.watch("1", named("Alpha", fine()))
    world.watch("2", named("Beta", fine()))
    world.run_to(SUNDAY - timedelta(minutes=35))
    assert {lg.title for lg in store.leagues(1)} == {"Alpha", "Beta"}
    # A later read that fails keeps what was saved.
    world.reads["1"] = Read(failed=True)
    world.run_to(SUNDAY)
    assert {lg.title for lg in store.leagues(1)} == {"Alpha", "Beta"}


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("x" * 200, "x" * TITLE_CHARS),
        ("Line one\nLine two\r\n\tthree", "Line one Line two three"),
        ("Bad\x00\x1b[31mname\u202e", "Bad [31mname"),
        ("Gridiron \U0001f3c8 Gang", "Gridiron \U0001f3c8 Gang"),
        ("   ", ""),
        ("x" * 39 + " yyy", "x" * 39),
        (
            "Fam \U0001f468\u200d\U0001f469\u200d\U0001f467",
            "Fam \U0001f468\u200d\U0001f469\u200d\U0001f467",
        ),
        ("a\u202eb\u202ac", "a b c"),
        ("", ""),
    ],
)
def test_a_name_is_made_safe(raw: str, clean: str) -> None:
    assert clean_title(raw) == clean


def test_an_empty_name_falls_back_and_equal_names_get_their_place(
    store: PushStore,  # noqa: F811
) -> None:
    world = world_of(store)
    world.watch("1", named(""))
    world.watch("2", named("Same"))
    world.watch("3", named("Same"))
    world.run_to(SUNDAY)
    assert world.bodies == [f"Sleeper league:\n{OUT}\nSame 1:\n{OUT}\nSame 2:\n{OUT}"]


def test_two_leagues_on_the_same_platform_with_no_name_are_numbered(
    store: PushStore,  # noqa: F811
) -> None:
    world = world_of(store)
    world.watch("1", named(""))
    world.watch("2", named(""))
    world.run_to(SUNDAY)
    assert world.bodies == [f"Sleeper league 1:\n{OUT}\nSleeper league 2:\n{OUT}"]


def test_the_limit_counts_the_names_and_never_ends_on_one(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    for lid, name in (("1", "Alpha"), ("2", "Beta")):
        squad = [player(f"{name}{i}", "BUF", 1.0, "Out") for i in range(6)]
        world.watch(lid, named(name, squad, [p.player_id for p in squad]))
    world.run_to(SUNDAY)
    lines = world.bodies[0].split("\n")
    assert len(lines) <= 12
    assert lines[-1] == "More in your lineup."
    assert not lines[-2].endswith(":")


def test_a_name_that_would_end_the_list_is_dropped(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    # 11 lines for league one fill the list up to the name of league two.
    squad = [player(f"H{i}", "BUF", 1.0, "Out") for i in range(10)]
    world.watch("1", named("Alpha", squad, [p.player_id for p in squad]))
    world.watch("2", named("Beta"))
    world.run_to(SUNDAY)
    lines = world.bodies[0].split("\n")
    # Beta's swap matters more than Alpha's ten "no one can fill in" lines: Beta comes
    # first, Alpha is cut to fit (#926), and the list never ends on a name.
    assert lines[0] == "Beta:"
    assert lines[-1] == "More in your lineup."
    assert len(lines) <= 12
    assert not lines[-2].endswith(":")


def test_no_league_name_reaches_a_log_line(
    store: PushStore,  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    world = world_of(store)
    world.watch("1", named("SecretAlpha"))
    world.watch("2", Read(failed=True))
    with caplog.at_level(logging.DEBUG):
        world.run_to(SUNDAY)
    assert "SecretAlpha" not in caplog.text


def test_a_saved_league_without_a_name_still_loads(store: PushStore) -> None:  # noqa: F811
    league = League("sleeper", "1", "someone")
    store.add(1, device("p"))
    store.watch(1, league)
    tag = store._league_key("sleeper", "1")
    old = json.dumps(
        {
            "platform": "sleeper",
            "leagueId": "1",
            "username": "someone",
            "teams": [],
            "week": 0,
            "waivers": False,
            "zone": "",
            "warned": 0,
        }
    ).encode()
    with store._writing() as db:
        db.execute(
            "UPDATE leagues SET data = ? WHERE account = 1",
            (store._key.seal_bytes(old, store._league_context(1, tag)),),
        )
    assert store.leagues(1) == [league]
    store.watch(1, replace(league, title="Alpha"))
    assert store.leagues(1)[0].title == "Alpha"


def test_an_espn_league_is_called_by_the_persons_team(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    store.add(1, device("p"))
    found = week(a_out(), ["A"])
    mine = replace(found.mine, label="  Team Rocket\n")
    world.reads["e1"] = Read(replace(found, mine=mine), note="As of ESPN at Sun 9:00 AM.")
    world.reads["s1"] = named("Alpha")
    store.watch(1, League("espn", "e1", ""))
    store.watch(1, League("sleeper", "s1", "someone"))
    world.run_to(SUNDAY)
    note = "As of ESPN at Sun 9:00 AM."
    assert world.bodies == [f"Team Rocket:\n{OUT}\n{note}\nAlpha:\n{OUT}"]


def _due(name: str, *lines: str) -> _Due:
    from datetime import UTC, datetime

    return _Due(League("sleeper", name), datetime(2027, 1, 1, tzinfo=UTC), lines, Told(), Told())


def _names_of(*ids: str) -> dict[tuple[str, str], str]:
    return {("sleeper", i): f"N{i}" for i in ids}


def test_exactly_twelve_rows_stay_whole() -> None:
    body = _compose(
        [_due("1", *map(str, range(5))), _due("2", *map(str, range(5, 10)))],
        _names_of("1", "2"),
        "More",
    )
    assert len(body) == MAX_LINES
    assert "More" not in body


def test_a_name_in_row_eleven_with_more_to_come_is_dropped() -> None:
    first = [str(i) for i in range(9)]
    body = _compose([_due("1", *first), _due("2", "a", "b")], _names_of("1", "2"), "More")
    # Each league is shortened before one is dropped (#926): both stay.
    assert body == ["N1:", *first[:7], "N2:", "a", "b", "More"]


def test_the_same_line_twice_in_one_league_is_said_once() -> None:
    body = _compose([_due("1", "x", "x"), _due("1", "x", "y")], _names_of("1", "2"), "More")
    assert body == ["N1:", "x", "y"]


def test_a_league_not_read_by_the_loop_isnt_counted(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    world.watch("1", named("Alpha"))
    store.watch(1, League("yahoo", "y1", "someone"))
    world.run_to(SUNDAY)
    assert world.bodies == [OUT]


def test_a_good_read_with_no_name_keeps_the_last_and_a_new_name_is_saved(
    store: PushStore,  # noqa: F811
) -> None:
    world = world_of(store, minutes=90)
    world.watch("1", named("Alpha", fine()))
    world.watch("2", named("Beta", fine()))
    world.run_to(SUNDAY - timedelta(minutes=80))
    world.reads["1"] = named("", fine())
    world.reads["2"] = named("Gamma", fine())
    world.run_to(SUNDAY - timedelta(minutes=70))
    assert {lg.league_id: lg.title for lg in store.leagues(1)} == {"1": "Alpha", "2": "Gamma"}
    # An empty name with other teams on the roster is saved too, without losing the name.
    world.reads["1"] = named("", [player("B", "MIA", 5.0)], ["B"])
    world.run_to(SUNDAY - timedelta(minutes=60))
    [one] = [lg for lg in store.leagues(1) if lg.league_id == "1"]
    assert (one.title, one.teams) == ("Alpha", ("MIA",))


def test_equal_names_skip_a_number_that_is_another_leagues_name(
    store: PushStore,  # noqa: F811
) -> None:
    world = world_of(store)
    for lid, name in (("1", "Same"), ("2", "Same"), ("3", "Same 1")):
        world.watch(lid, named(name))
    world.run_to(SUNDAY)
    heads = [line for line in world.bodies[0].split("\n") if line.endswith(":")]
    assert heads == ["Same 2:", "Same 3:", "Same 1:"]


def test_switching_a_setting_keeps_the_name_last_read(store: PushStore) -> None:  # noqa: F811
    league = League("sleeper", "1", "someone", title="Alpha")
    store.add(1, device("p"))
    store.watch(1, league)
    store.watch(1, replace(league, title="", waivers=True))
    [kept] = store.leagues(1)
    assert (kept.title, kept.waivers) == ("Alpha", True)
    store.watch(1, replace(league, title="Beta"))
    assert store.leagues(1)[0].title == "Beta"


def test_a_long_message_with_emoji_names_fits_the_push(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    for i in range(6):
        world.watch(
            str(i), named("\U0001f3c8" * 40, [player(f"X{i}", "BUF", 1.0, "Out")], [f"X{i}"])
        )
    world.run_to(SUNDAY)
    assert len(world.raw[0]) < MAX_PAYLOAD
    assert "\\u" not in world.raw[0].decode()  # emoji sent as themselves, 4 bytes each


def test_the_real_sleeper_reader_passes_the_leagues_name() -> None:
    from tests.unit.test_sleeper_average import _lineup, _service

    service, _ = _service()
    original = service.client.get_raw

    async def named_league(path: str):  # type: ignore[no-untyped-def]
        found = await original(path)
        return {**found, "name": "The Name"} if path == "/league/1" else found

    service.client.get_raw = named_league  # type: ignore[method-assign]
    assert _lineup(service).league_name == "The Name"


STUCK = "Player C is out. No one on your bench can fill in."
UNREAD = "Couldn't check your Sleeper lineup. Look before kickoff."
AGE = "As of ESPN at Sat 8:10 PM."


def due(number: str, *lines: str) -> _Due:
    return _Due(League("sleeper", number, "jo"), SUNDAY, lines, Told(), Told())


def test_the_most_urgent_league_comes_first() -> None:
    """A locked phone shows the first lines only."""
    given = [
        due("nobody", STUCK),
        due("unread", UNREAD),
        due("small", "Start Player E over Player F (+1.2)."),
        due("big", "Start Player E over Player F (+4.0).", AGE),
        due("pickup", f"{STUCK} Add free agent Player G."),
        due("out", STUCK, OUT),
    ]
    order = [item.league.league_id for item in _urgent_first(given)]
    assert order == ["out", "pickup", "big", "small", "unread", "nobody"]


def test_equal_leagues_keep_their_order_and_a_league_stays_together() -> None:
    given = [due("1", STUCK), due("2", OUT), due("3", OUT), due("1", UNREAD)]
    order = [item.league.league_id for item in _urgent_first(given)]
    assert order == ["2", "3", "1", "1"]


def test_the_league_to_act_on_is_named_first(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    world.watch("1", named("Alpha", [player("A", "BUF", 12.0, "Out")]))
    world.watch("2", named("Beta"))
    world.run_to(SUNDAY)
    assert world.bodies[0].startswith(f"Beta:\n{OUT}\nAlpha:\n")
    assert world.sent[0]["url"] == "/app/league/#leagues"


@pytest.mark.parametrize(
    ("lines", "tab"),
    [
        ((f"{STUCK} Add free agent Player G.",), "waivers"),
        ((f"{STUCK} Add free agent Player G.", AGE), "waivers"),
        ((f"{STUCK} Add free agent Player G.", OUT), "lineup"),
        ((STUCK,), "lineup"),
        ((UNREAD,), "lineup"),
    ],
)
def test_a_free_agent_to_add_opens_the_waivers_tab(lines: tuple[str, ...], tab: str) -> None:
    assert _lineup_link([due("1", *lines)]) == f"/app/league/#{tab}/sleeper/1/jo"
    assert _lineup_link([due("1", *lines), due("2", OUT)]) == "/app/league/#leagues"


def test_a_tap_on_two_leagues_opens_your_leagues(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    world.watch("1", named("Alpha"))
    world.watch("2", named("Beta"))
    world.run_to(SUNDAY)
    assert world.sent
    assert all(s["url"] == "/app/league/#leagues" for s in world.sent)


def test_of_two_leagues_the_one_with_nothing_to_do_does_not_count(store: PushStore) -> None:  # noqa: F811
    world = world_of(store)
    world.watch("1", named("Alpha"))
    world.watch("2", named("Beta", fine()))
    world.run_to(SUNDAY)
    assert world.sent
    assert all(s["url"] == "/app/league/#lineup/sleeper/1/someone" for s in world.sent)
