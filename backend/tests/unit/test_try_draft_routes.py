"""The two public try-draft routes (#1185): who gets an answer, what is in it, and that
they reach nothing but the bytes kept in memory."""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.config import Settings
from ontheclock.features import (
    FEATURES,
    GRADE_DRAFT,
    RECAP_LINK,
    TRY_DRAFT,
    Feature,
    Features,
    Level,
)
from ontheclock.main import create_app
from ontheclock.practice.league import PracticeSettings
from ontheclock.recommend.team import Role
from ontheclock.signin import SESSION_COOKIE
from ontheclock.trydraft.answers import answers_of
from ontheclock.trydraft.keeper import PackKeeper
from ontheclock.trydraft.pack import (
    BOARD_PATHS,
    ENDING_PATHS,
    Board,
    Choice,
    Ending,
    Kept,
    Pack,
    PackStore,
    Passed,
    Result,
    Seen,
)

ADMIN_EMAIL = "boss@example.com"
FRIEND = "friend@example.com"
OTHER = "other@example.com"
TOKEN = "t" * 40
FIRST = "/api/v1/try"


def pack(pack_id: str = "a" * 16) -> Pack:
    seen = Seen(pick_no=1, player_id="1", name="Some Player", position=None, nfl_team=None)

    def choice(n: int) -> Choice:
        return Choice(
            player_id=f"id{n}",
            name=f"Name {n}",
            position=None,
            nfl_team=None,
            role=Role.STARTER,
            slot=None,
            depth=None,
            replaces=None,
            behind_best=0.0,
            stays=0.5,
            next_best=None,
        )

    board = Board(
        pick_no=6,
        round=1,
        round_pick=6,
        since=(seen,),
        team=(),
        open_slots=(),
        ordered_by="advice",
        choices=tuple(choice(n) for n in range(4)),
    )
    ending = Ending(
        since=(seen,),
        passed=tuple(
            Passed(
                player_id=f"p{n}",
                name="N",
                position=None,
                nfl_team=None,
                chance=0.5,
                taken_at=None,
            )
            for n in range(12)
        ),
        result=Result(
            grade="B+",
            win_rate=0.6,
            playoffs=0.5,
            rank=3,
            strengths=(),
            weak_spots=(),
            team=(seen,),
        ),
    )
    return Pack(
        id=pack_id,
        made=datetime(2027, 8, 1, tzinfo=UTC),
        took_seconds=1,
        season="2027",
        numbers_season="2027",
        numbers_date=date(2027, 8, 1),
        stands_in=False,
        models="secretmodelname",
        boards={p: board for p in BOARD_PATHS},
        endings={p: ending for p in ENDING_PATHS},
        kept=Kept(
            seed=123456789,
            settings=PracticeSettings(),
            picks={p: ("keptpickid",) for p in ENDING_PATHS},
        ),
    )


def settings(tmp_path: Path, level: str | None) -> Settings:
    return Settings(
        environment="test",
        api_token=SecretStr(TOKEN),
        accounts_db=tmp_path / "accounts.sqlite3",
        admin_emails=ADMIN_EMAIL,
        data_key=SecretStr("k" * 44),
        features="" if level is None else f"try_draft={level}",
    )


def with_pack(client: TestClient, tmp_path: Path, *packs: Pack) -> PackKeeper:
    async def unused(*_: object) -> Pack:
        raise AssertionError("a pack must not be made by a request")

    keeper = PackKeeper(
        PackStore(tmp_path / "packs"),
        unused,
        busy=lambda: False,
        season=lambda: "2027",
        models=lambda: "m",
    )
    keeper._hand_out([answers_of(p) for p in packs])
    client.app.state.try_draft = keeper  # type: ignore[attr-defined]
    return keeper


@pytest.fixture
def make(tmp_path: Path) -> Iterator[Any]:
    clients: list[TestClient] = []

    def build(level: str | None = "all", *packs: Pack) -> TestClient:
        client = TestClient(create_app(settings(tmp_path, level)), base_url="https://testserver")
        client.__enter__()
        clients.append(client)
        with_pack(client, tmp_path, *(packs or (pack(),)))
        return client

    yield build
    for client in clients:
        client.__exit__(None, None, None)


def cast(client: TestClient) -> dict[str, dict[str, str]]:
    """Headers for a stranger, the owner, a chosen account, another and a disabled one."""
    store = client.app.state.accounts  # type: ignore[attr-defined]
    cookies = {}
    for who, email in (("owner", ADMIN_EMAIL), ("chosen", FRIEND), ("other", OTHER),
                       ("disabled", "off@example.com")):  # fmt: skip
        store.allow_email(email)
        account = store.account_for_google(f"sub-{who}", email)
        _session, token = store.start_session(account.id, "browser")
        cookies[who] = {"Cookie": f"{SESSION_COOKIE}={token}"}
        if who == "disabled":
            store.set_disabled(account.name, True)
        if who in ("chosen", "disabled"):
            store.set_feature(account.name, TRY_DRAFT, True)
    return {"stranger": {}, **cookies}


@pytest.mark.parametrize(
    ("level", "may"),
    [
        (None, set()),  # off by default
        ("off", set()),
        ("owner", {"owner"}),
        ("chosen", {"owner", "chosen"}),
        ("all", {"stranger", "owner", "chosen", "other", "disabled"}),
    ],
)
def test_who_gets_an_answer_at_each_level(make: Any, level: str | None, may: set[str]) -> None:
    client = make(level)
    people = cast(client)
    got = {
        who
        for who, headers in people.items()
        if client.get(FIRST, headers=headers).status_code == 200
    }
    assert got == may
    refused = {who for who, headers in people.items() if who not in may}
    for who in refused:
        for url in (FIRST, f"{FIRST}/{'a' * 16}/0"):
            answer = client.get(url, headers=people[who])
            assert (answer.status_code, answer.json()) == (404, {"detail": "Not Found"}), (who, url)


@pytest.mark.parametrize("level", ["off", "owner", "chosen", "all"])
def test_a_feature_not_meant_for_strangers_is_never_on_for_one(level: Level) -> None:
    catalog = {"x": Feature("x", "x", widest="all")}
    features = Features({"x": level}, frozenset(), lambda: None, catalog)
    assert not features.on_for_stranger("x")
    assert features.names_for_strangers() == []


@pytest.mark.rule
def test_only_these_features_are_meant_for_strangers_and_start_off() -> None:
    meant = [n for n, f in FEATURES.items() if f.strangers]
    assert meant == [TRY_DRAFT, RECAP_LINK, GRADE_DRAFT]
    assert all(FEATURES[name].default == "off" for name in meant)


@pytest.mark.parametrize(("level", "named"), [("owner", False), ("all", True)])
def test_the_signed_out_me_names_it_only_when_open_to_all(
    make: Any, level: str, named: bool
) -> None:
    features = make(level).get("/auth/me").json()["features"]
    assert features == ([TRY_DRAFT] if named else [])


@pytest.mark.parametrize(
    "path",
    ["", "01234", "4", "0a", "%2e%2e", "%2e%2e%2f", "0%2F1", "%00", "x" * 5000, "0/1"],
)
def test_an_odd_path_is_the_same_404(make: Any, path: str) -> None:
    client = make()
    answer = client.get(f"{FIRST}/{'a' * 16}/{path}", follow_redirects=False)
    assert answer.status_code in (404, 307), path
    assert answer.status_code != 500


def test_an_old_or_made_up_pack_is_404(make: Any) -> None:
    client = make("all", pack("b" * 16), pack("a" * 16))
    assert client.get(FIRST).json()["pack"] == "b" * 16
    assert client.get(f"{FIRST}/{'a' * 16}/0").status_code == 200  # the one before stays
    for gone in ("c" * 16, "x", "A" * 16):
        assert client.get(f"{FIRST}/{gone}/0").status_code == 404


def test_without_a_pack_there_is_nothing(make: Any, tmp_path: Path) -> None:
    client = make()
    with_pack(client, tmp_path)
    assert client.get(FIRST).status_code == 404
    client.app.state.try_draft = None
    assert client.get(FIRST).status_code == 404


def test_every_board_and_ending_comes_back_gzipped_with_its_caching(make: Any) -> None:
    client = make()
    first = client.get(FIRST)
    assert first.headers["cache-control"] == "no-store"
    assert first.headers["content-encoding"] == "gzip"
    assert first.json()["numbersFrom"] == "2027-08-01"
    assert first.json()["board"]["pickNo"] == 6
    for path in ("0", "31", "210", "3333"):
        answer = client.get(f"{FIRST}/{'a' * 16}/{path}")
        assert answer.status_code == 200
        assert answer.headers["cache-control"] == "private, max-age=86400"
    plain = client.get(FIRST, headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers
    assert plain.json() == first.json()


def test_nothing_kept_back_is_ever_sent(make: Any) -> None:
    client = make()
    texts = [client.get(FIRST).text]
    for path in [p for p in (*BOARD_PATHS, *ENDING_PATHS) if p]:
        texts.append(client.get(f"{FIRST}/{'a' * 16}/{path}").text)
        if len(texts) % 100 == 0:
            client.app.state.client_limit._buckets.clear()
    for word in (
        "keptpickid",
        "123456789",
        "secretmodelname",
        "kept",
        "seed",
        "models",
        "settings",
    ):
        assert not any(word in t for t in texts), word


def test_no_cookie_is_set_or_looked_at_when_open_to_all(
    make: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = make()

    def never(*_: object) -> None:
        raise AssertionError("a key was checked")

    monkeypatch.setattr(client.app.state.gate, "check", never)
    answer = client.get(FIRST, headers={"Cookie": f"{SESSION_COOKIE}=junk"})
    assert answer.status_code == 200
    assert "set-cookie" not in answer.headers


def test_the_routes_reach_no_service_and_no_disk(
    make: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = make()

    class Refuses:
        def __getattr__(self, name: str) -> object:
            raise AssertionError(f"{name} was used")

    state = client.app.state
    for name in ("predictions", "advice", "practice_drafts", "draft_hub", "sleeper_client"):
        monkeypatch.setattr(state, name, Refuses(), raising=False)

    def no_disk(*_: object, **__: object) -> None:
        raise AssertionError("the disk was read")

    for name in ("current", "before", "save", "_read"):
        monkeypatch.setattr(PackStore, name, no_disk)
    assert client.get(FIRST).status_code == 200
    assert client.get(f"{FIRST}/{'a' * 16}/01").status_code == 200


def test_the_normal_limit_per_address_applies(make: Any) -> None:
    client = make()
    statuses = [client.get(FIRST).status_code for _ in range(600)]
    assert statuses[:240] == [200] * 240
    assert 429 in statuses  # the bucket refills a few while this runs


def test_no_other_practice_route_opens(make: Any) -> None:
    client = make()
    for url in ("/api/v1/practice", "/api/v1/practice/drafts/practice-" + "0" * 32):
        assert client.get(url).status_code in (401, 404, 405)
    assert client.post("/api/v1/practice", json={}).status_code == 401


def test_the_answers_are_made_of_json_bytes() -> None:
    made = answers_of(pack())
    assert json.loads(gzip.decompress(made.first.gzipped)) == json.loads(made.first.plain)
    assert set(made.by_path) == {p for p in (*BOARD_PATHS, *ENDING_PATHS) if p}
