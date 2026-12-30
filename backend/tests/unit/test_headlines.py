"""News headlines (issue #3107): what is kept, what is dropped, reading on, the route. Every
line here is made up."""

from __future__ import annotations

import asyncio
import gzip
import json
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock import headlines as module
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api import headlines as api_module
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.headlines import (
    HEADLINES_FILE,
    SITES,
    Headline,
    HeadlineKeeper,
    Headlines,
    Players,
    on_its_site,
    plain,
    without_site,
)
from ontheclock.main import create_app
from ontheclock.news import gdelt
from ontheclock.news.gdelt import build_body, read_file

NOW = datetime(2026, 12, 28, 18, 0, tzinfo=UTC)
AT = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
STAMP = "20261228120000"


def man(
    pid: str, name: str, team: str | None = "KC", position: Position | None = Position.WR
) -> SleeperPlayer:
    return SleeperPlayer(pid, name, position, team, espn_id=int(pid) + 1000)


LISTED = {
    p.player_id: p
    for p in (
        man("1", "Alan Pass", "KC", Position.QB),
        man("2", "Bo Runner Jr.", "DET", Position.RB),
        man("3", "D'Andre Swift", "CHI", Position.RB),
        man("4", "Cal Twin", "MIN"),
        man("5", "Cal Twin", "CLE", None),
        man("6", "Dee Double", "SF"),
        man("7", "Dee Double", "NYJ"),
        man("8", "Ed Clubless", None),
        man("9", "Alan Pass", None, None),
        man("10", "Vic Tackle", "KC", None),
    )
}
PLAYERS = Players(LISTED)


def line(title: str, **changes: Any) -> dict[str, Any]:
    return {
        "date": "2026-12-28T11:30:00Z",
        "url": "https://www.si.com/nfl/story-1",
        "domain": "si.com",
        "title": title,
        "desc": "A sentence.",
        "lang": "en",
        "image": "https://www.si.com/a.jpg",
        **changes,
    }


def packed(*lines: Mapping[str, Any]) -> bytes:
    return gzip.compress("\n".join(json.dumps(one) for one in lines).encode())


def kept(*lines: Mapping[str, Any], stamp: str = STAMP) -> list[Headline]:
    read = read_file(packed(*lines), stamp, "t", PLAYERS.names)
    pairs = zip(read.articles, read.langs, strict=True)
    return [row for a, lang in pairs if (row := module.headline(a, lang, PLAYERS)) is not None]


def test_a_headline_keeps_its_title_site_address_time_and_players() -> None:
    assert kept(line("Alan Pass hands off to Bo Runner")) == [
        Headline(
            "2026-12-28T11:30:00+00:00",
            "si.com",
            "Alan Pass hands off to Bo Runner",
            "https://www.si.com/nfl/story-1",
            ("1", "2"),
        )
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"lang": "es"},
        {"lang": None},
        {"title": "The Chiefs win again", "desc": "Alan Pass threw for three."},
        {"domain": "made-up-news.example", "url": "https://made-up-news.example/1"},
        {"domain": "am1340.si.com", "url": "https://am1340.si.com/1"},
        {"url": "https://si.com.evil.example/1"},
        {"url": "http://www.si.com/1"},
        {"date": "2026-12-20T11:30:00Z"},
        {"url": "https://www.si.com/2024/11/02/alan-pass"},
    ],
    ids=lambda c: ",".join(f"{k}={v}" for k, v in c.items())[:50],
)
def test_what_is_not_a_headline_for_us(changes: dict[str, Any]) -> None:
    good = line("Alan Pass out for the season")
    assert len(kept(good)) == 1
    assert kept(good | changes) == []


@pytest.mark.parametrize(
    ("title", "stays"),
    [
        ("Alan Pass wedding photos", False),
        ("Alan Pass and his girlfriend at the game", False),
        ("Taylor Swift cheers on Alan Pass", False),
        ("D'Andre Swift runs for 120 yards", True),
        ("Taylor Swift cheers on D\u2019Andre Swift", False),
        ("Alan Pass podcast: episode 12", False),
        ("Promo code for Alan Pass touchdowns", False),
        ("Alan Pass MVP odds", False),
        ("Alan Pass player props", False),
        ("Best parlay with Alan Pass", False),
        ("Get an Alan Pass jersey", False),
        ("Alan Pass returns to New Jersey to face the Jets", True),
        ("Alan Pass props up the offense", False),
        ("Raiders bet on Alan Pass", True),
        ("Alan Pass News, Stats, Bio", False),
        ("Alan Pass: Breaking News, Rumors & Highlights", False),
        ("Freshman Alan Pass starts for State", False),
        ("Alan Pass, Class of 2027, picks State", False),
        ("Four-star recruit Alan Pass visits", False),
        ("Alan Pass has his best game since 2023", False),
        ("Alan Pass and the 2027 draft", True),
    ],
)
def test_gossip_betting_profiles_college_and_old_seasons(title: str, stays: bool) -> None:
    assert bool(kept(line(title))) is stays


def test_last_season_may_be_named_until_april() -> None:
    def in_month(month: int) -> dict[str, Any]:
        return line("Alan Pass on his 2026 season", date=f"2027-{month:02}-10T11:30:00Z")

    assert len(kept(in_month(3), stamp="20270310120000")) == 1
    assert kept(in_month(9), stamp="20270910120000") == []


def test_one_name_and_two_people() -> None:
    assert PLAYERS.in_title("Dee Double scores twice") == ()  # two receivers: whose is it?
    assert PLAYERS.in_title("Ed Clubless hired as a coach") == ()
    assert PLAYERS.in_title("Vic Tackle has four sacks") == ()  # no fantasy position
    # A retired namesake or a defender on the list doesn't cost the star his news ...
    assert PLAYERS.in_title("Alan Pass is back") == ("1",)
    assert PLAYERS.in_title("Cal Twin is back") == ("4",)
    assert PLAYERS.in_title("Vikings' Cal Twin burns the Browns") == ("4",)
    # ... unless the title names the other man's club.
    assert PLAYERS.in_title("Browns bench Cal Twin") == ()


def test_a_title_is_one_plain_line() -> None:
    assert plain("Pass &amp; Runner\n lead\u202e the\x00 way\u200b") == "Pass & Runner lead the way"
    assert plain("Ja\u0301n Pa" + "\u0301" * 199 + "ss") == "J\u00e1n P\u00e1\u0301\u0301ss"
    long = plain("Alan Pass " + "word " * 80)
    assert len(long) <= 200
    assert long.endswith("word\u2026")


def test_the_sites_own_name_goes_from_the_end() -> None:
    assert without_site("Pass is out - AOL", "aol.com") == "Pass is out"
    assert without_site("Pass? | Silver And Black Pride", "silverandblackpride.com") == "Pass?"
    assert without_site("Pass, Runner and pride | Al Writer", "si.com").endswith("Al Writer")
    assert without_site("Pass is out", "si.com") == "Pass is out"


@pytest.mark.parametrize(
    ("url", "good"),
    [
        ("https://si.com/a", True),
        ("https://www.si.com/a?b=c#d", True),
        ("https://si.com:8443/a", False),
        ("https://user@si.com/a", False),
        ("https://evil.example%2F.si.com/a", False),
        ("https://.si.com/a", False),
        ("https://a..si.com/a", False),
        ("https://notsi.com/a", False),
        ("https://evil.example/si.com", False),
        ("https://evil.example\\@si.com/a", False),
        ("https://si.com/a b", False),
        ('https://si.com/"onclick', False),
        ("https://si.com/\u202ea", False),
        ("javascript:alert(1)//si.com", False),
        ("https://[si.com/a", False),
        ("https://si.com/" + "a" * 1000, False),
    ],
)
def test_the_address_is_an_https_one_of_the_site(url: str, good: bool) -> None:
    assert on_its_site(url, "si.com") is good


def test_the_list_of_sites() -> None:
    lists = json.loads(Path(module.__file__).with_name("news").joinpath("sites.json").read_text())
    assert len(lists["clubs"]) == 32
    every = [site for group in lists.values() for site in group]
    assert len(every) == len(set(every)) == len(SITES)
    assert all(s == s.lower() and "/" not in s and not s.startswith("www.") for s in every)
    assert not {"el-balad.com", "spotrac.com", "iheart.com"} & SITES


# ---------------------------------------------------------------- held


def row(n: int, at: datetime = AT, players: tuple[str, ...] = ("1",)) -> Headline:
    return Headline(at.isoformat(), "si.com", f"Story {n}", f"https://si.com/{n}", players)


def test_a_title_held_is_not_taken_again_even_after_a_restart(tmp_path: Path) -> None:
    held = Headlines(tmp_path / HEADLINES_FILE)
    assert held.add(AT, [row(1), row(2), row(1)]) == 2
    held.save()
    again = Headlines(tmp_path / HEADLINES_FILE)
    assert again.rows() == held.rows()
    assert (again.read_to(), again.last_file()) == (AT, AT)
    assert again.add(AT + timedelta(minutes=1), [row(2), row(3)]) == 1


def test_newest_first_two_weeks_and_no_more_than_the_most(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "MAX_ROWS", 3)
    held = Headlines()
    held.add(AT, [row(n, AT - timedelta(minutes=n)) for n in (4, 2, 1, 3)])
    assert [r.title for r in held.rows()] == ["Story 1", "Story 2", "Story 3"]
    held.add(AT + timedelta(days=14, minutes=-2), [])
    assert [r.title for r in held.rows()] == ["Story 1", "Story 2"]
    assert held.add(AT + timedelta(days=15), [row(1, AT + timedelta(days=15))]) == 1


def test_a_broken_file_starts_over_and_a_site_off_the_list_goes(tmp_path: Path) -> None:
    path = tmp_path / HEADLINES_FILE
    path.write_text("{not json", "utf-8")
    held = Headlines(path)
    assert (held.rows(), held.read_to()) == ([], None)
    held.add(
        AT, [row(1), Headline(AT.isoformat(), "gone.example", "x", "https://gone.example", ())]
    )
    held.save()
    assert [r.title for r in Headlines(path).rows()] == ["Story 1"]


# ---------------------------------------------------------------- reading on

Answer = Callable[[str], httpx.Response]


class Source:
    """The bucket: a file for some minutes, 404 for the rest."""

    def __init__(self, files: Mapping[str, bytes | int | Exception]) -> None:
        self.files = dict(files)
        self.asked: list[str] = []

    def answer(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "storage.googleapis.com"
        stamp = request.url.path.rpartition("/")[2].partition(".")[0]
        self.asked.append(stamp)
        found = self.files.get(stamp, 404)
        if isinstance(found, Exception):
            raise found
        if isinstance(found, int):
            return httpx.Response(found)
        headers = {"last-modified": "Mon, 28 Dec 2026 12:02:00 GMT"}
        return httpx.Response(200, stream=httpx.ByteStream(found), headers=headers)


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def keeper(
    source: Source, held: Headlines, clock: Clock, *, on: bool = True, listed: Any = LISTED
) -> HeadlineKeeper:
    client = httpx.Client(transport=httpx.MockTransport(source.answer))
    return HeadlineKeeper(held, lambda: listed, lambda: on, client=client, now=clock, pause_s=0)


def stamp(at: datetime) -> str:
    return f"{at:%Y%m%d%H%M%S}"


def test_a_start_reads_one_day_and_then_only_what_is_new() -> None:
    source = Source({STAMP: packed(line("Alan Pass is out"))})
    held, clock = Headlines(), Clock(NOW + timedelta(seconds=31))
    keeping = keeper(source, held, clock)
    assert asyncio.run(keeping.tick()) == 1
    assert source.asked[0] == stamp(NOW - timedelta(hours=24))
    assert source.asked[-1] == stamp(NOW - timedelta(minutes=3))
    assert len(source.asked) == 24 * 60 - 2  # the minutes without a file are no trouble
    assert held.last_file() == AT
    source.asked.clear()
    clock.now += timedelta(minutes=5)
    assert asyncio.run(keeping.tick()) == 0
    assert source.asked == [stamp(NOW + timedelta(minutes=n)) for n in range(-2, 3)]


def test_a_restart_in_the_middle_goes_on_from_there(tmp_path: Path) -> None:
    path = tmp_path / HEADLINES_FILE
    after = stamp(AT + timedelta(minutes=1))
    source = Source({STAMP: packed(line("Alan Pass is out")), after: 503})
    asyncio.run(keeper(source, Headlines(path), Clock(NOW)).tick())
    source.asked.clear()
    source.files[after] = packed(line("Bo Runner is in"))
    held = Headlines(path)
    assert [r.title for r in held.rows()] == ["Alan Pass is out"]
    asyncio.run(keeper(source, held, Clock(NOW)).tick())
    assert source.asked[0] == after
    assert {r.title for r in held.rows()} == {"Alan Pass is out", "Bo Runner is in"}


def test_a_long_pause_goes_back_one_day_and_a_clock_set_back_is_no_trouble() -> None:
    for read_to in (NOW - timedelta(days=9), NOW + timedelta(days=9)):
        source, held = Source({}), Headlines()
        held.add(read_to, None)
        asyncio.run(keeper(source, held, Clock(NOW)).tick())
        assert source.asked[0] == stamp(NOW - timedelta(hours=24))


@pytest.mark.parametrize("broken", [b"not gzip", packed(line("Alan Pass"))[:-9], b""])
def test_a_file_that_cannot_be_read_is_left_out(broken: bytes) -> None:
    source = Source({STAMP: broken, stamp(AT + timedelta(minutes=1)): packed(line("Alan Pass"))})
    held = Headlines()
    assert asyncio.run(keeper(source, held, Clock(NOW)).tick()) == 1


@pytest.mark.parametrize("trouble", [503, 302, httpx.ConnectError("down")])
def test_a_silent_source_ends_the_round_and_one_bad_minute_is_given_up(
    trouble: int | Exception,
) -> None:
    source = Source({STAMP: trouble})
    held = Headlines()
    keeping = keeper(source, held, Clock(NOW))
    for _ in range(2):
        asyncio.run(keeping.tick())
        assert source.asked[-1] == STAMP
        assert held.read_to() == AT - timedelta(minutes=1)
    asyncio.run(keeping.tick())
    assert held.read_to() == NOW - timedelta(minutes=3)


@pytest.mark.parametrize(
    ("limit", "value"),
    [("MOST_PACKED", 100), ("MOST_UNPACKED", 300), ("MOST_FOUND", 1), ("READ_DEADLINE_S", -1)],
)
def test_a_file_past_a_limit_is_left_out_at_once(
    limit: str, value: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One no real minute has, sent to keep the server busy: nothing of it is kept, and the
    next minute is read in the same round."""
    monkeypatch.setattr(gdelt, "LOOK_UP_EVERY", 2)
    after = stamp(AT + timedelta(minutes=1))
    files: dict[str, bytes | int | Exception] = {
        STAMP: packed(line("Alan Pass is out"), line("Bo Runner is in")),
        after: 404,
    }
    held = Headlines()
    asyncio.run(keeper(Source(files), held, Clock(NOW)).tick())
    assert len(held.rows()) == 2
    monkeypatch.setattr(module, limit, value)
    held = Headlines()
    asyncio.run(keeper(Source(files), held, Clock(NOW)).tick())
    assert held.rows() == []
    assert held.read_to() == NOW - timedelta(minutes=3)


def test_reading_stops_when_the_server_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gdelt, "LOOK_UP_EVERY", 1)
    keeping = keeper(Source({}), Headlines(), Clock(NOW))
    data = packed(line("Alan Pass is out"))

    def got(*_: Any) -> tuple[bytes, str]:
        keeping._closing.set()
        return data, "t"

    monkeypatch.setattr(module, "download", got)
    with pytest.raises(module._StoppedError), httpx.Client() as client:
        keeping._minute(client, AT, PLAYERS)


def test_nothing_is_asked_while_off_or_without_the_player_list() -> None:
    source = Source({})
    asyncio.run(keeper(source, Headlines(), Clock(NOW), on=False).tick())
    asyncio.run(keeper(source, Headlines(), Clock(NOW), listed={}).tick())
    assert source.asked == []


def test_a_bug_or_an_outage_never_ends_the_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "FIRST_DELAY_S", 0)
    monkeypatch.setattr(module, "EVERY_S", 0)
    keeping = keeper(Source({}), Headlines(), Clock(NOW))
    ticks = 0
    third = asyncio.Event()

    async def tick() -> int:
        nonlocal ticks
        ticks += 1
        if ticks == 3:
            third.set()
        raise RuntimeError("made up")

    monkeypatch.setattr(keeping, "tick", tick)

    async def go() -> None:
        task = asyncio.create_task(keeping.run())
        await third.wait()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(asyncio.wait_for(go(), 5))
    assert keeping._closing.is_set()


def test_the_research_body_does_not_change() -> None:
    """The language stands beside the articles: the bytes that are hashed have none."""
    read = read_file(packed(line("Alan Pass is out")), STAMP, "t", PLAYERS.names)
    assert read.langs == ["en"]
    assert build_body(read.articles) == (
        b'{"dated": true, "desc": "A sentence.", "domain": "si.com", "file": "20261228120000", '
        b'"item": 1, "players": ["1"], "published": "2026-12-28T11:30:00+00:00", '
        b'"stored_at": "t", "title": "Alan Pass is out", "url": "https://www.si.com/nfl/story-1"}\n'
    )


# ---------------------------------------------------------------- the route


def serve(held: Headlines | None, query: str = "", *, features: str = "") -> Any:
    settings = Settings(environment="test", api_requests_per_minute=100_000, features=features)
    app = create_app(settings)
    with TestClient(app) as api:
        app.state.headlines = held

        class Players_:
            def positions(self) -> Mapping[str, SleeperPlayer]:
                return LISTED

            async def close(self) -> None: ...

        app.state.sleeper_players = Players_()
        return api.get(f"/api/v1/headlines{query}")


def recent(minutes: int = 0) -> datetime:
    return datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=minutes)


def test_the_route_answers_for_both_kinds_of_league() -> None:
    held = Headlines()
    at = recent(5)
    held.add(at, [row(1, at, ("1", "2")), row(2, recent(9), ("99",))])
    body = serve(held).json()
    assert body["lastRead"] == at.isoformat()
    assert body["next"] is None
    (only,) = body["headlines"]  # one about nobody on the list any more isn't shown
    assert set(only) == {"time", "site", "title", "url", "players"}
    assert only["players"][0] == {
        "playerId": "1",
        "espnId": 1001,
        "name": "Alan Pass",
        "position": "QB",
        "team": "KC",
    }


def test_the_route_narrows_by_player_day_and_time() -> None:
    held = Headlines()
    old, new = recent(3 * 24 * 60), recent(10)
    held.add(recent(), [row(1, new, ("1",)), row(2, new, ("2",)), row(3, old, ("1",))])

    def titles(query: str) -> list[str]:
        return [h["title"] for h in serve(held, query).json()["headlines"]]

    assert titles("?players=1") == ["Story 1", "Story 3"]
    assert titles("?players=1&days=1") == ["Story 1"]
    assert titles("?players=") == []
    assert titles(f"?before={new.isoformat().replace('+', '%2B')}") == ["Story 3"]


def test_the_route_takes_espns_numbers() -> None:
    held = Headlines()
    held.add(recent(), [row(1, recent(5), ("1",)), row(2, recent(6), ("2",))])

    def titles(query: str) -> list[str]:
        return [h["title"] for h in serve(held, query).json()["headlines"]]

    assert titles("?players=1001&platform=espn") == ["Story 1"]
    assert titles("?players=1&platform=espn") == []  # Sleeper's number is not ESPN's
    nobody = SleeperPlayer("9", "No Number", None, "KC")
    assert api_module._sleeper_ids(frozenset(["None"]), {"9": nobody}) == frozenset()
    assert titles("?players=1001") == []


@pytest.mark.parametrize(
    "query",
    [
        "?platform=yahoo",
        "?days=0",
        "?days=15",
        "?before=soon",
        "?before=2026-12-28",
        "?players=" + "1,2," * 400,
        "?players=" + ",".join(str(n) for n in range(61)),
    ],
)
def test_the_route_refuses_what_it_cannot_read(query: str) -> None:
    assert serve(Headlines(), query).status_code == 422


def test_before_the_first_look_and_with_the_switch_off() -> None:
    empty: dict[str, Any] = {"lastRead": None, "headlines": [], "next": None}
    assert serve(Headlines()).json() == empty
    assert serve(None).json() == empty
    assert serve(Headlines(), features="headlines=off").status_code == 404


def test_a_source_silent_for_hours_says_since_when() -> None:
    held = Headlines()
    held.add(recent(7 * 60), [])
    held.add(recent(4), None)
    assert serve(held).json()["lastRead"] == held.last_file().isoformat()  # type: ignore[union-attr]
    assert datetime.now(UTC) - held.last_file() > timedelta(hours=6)  # type: ignore[operator]


def test_a_page_never_splits_one_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_module, "SHOWN", 3)
    rows = [row(n, AT - timedelta(minutes=m)) for n, m in enumerate((0, 1, 2, 2, 3))]
    shown, more = api_module.page(rows)
    assert [r.title for r in shown] == ["Story 0", "Story 1"]
    assert more == rows[1].time
    assert [r for r in rows if more and r.time < more] == rows[2:]
    assert api_module.page(rows[:3]) == (rows[:3], None)
    same = [row(n) for n in range(5)]
    assert api_module.page(same)[0] == same[:3]
