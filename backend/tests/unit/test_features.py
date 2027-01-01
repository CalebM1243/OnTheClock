"""Feature switches (:mod:`ontheclock.features`): the setting, the one rule, the table of
chosen accounts, the admin tick, ``/auth/me`` and the first real switch (the stand-in)."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.accounts import Account, AccountStore
from ontheclock.api.auth import form_token
from ontheclock.api.security import Caller, require_token
from ontheclock.config import Settings
from ontheclock.features import (
    FEATURES,
    STAND_IN,
    Feature,
    Features,
    FeatureSettingError,
    Level,
    feature_on,
    feature_on_for,
    parse_levels,
)
from ontheclock.main import create_app
from ontheclock.signin import SESSION_COOKIE

ADMIN_EMAIL = "boss@example.com"
FRIEND = "friend@example.com"
OTHER = "other@example.com"
ORIGIN = "https://testserver"
SAME_SITE = {"Origin": ORIGIN}
TOKEN = "t" * 40

CATALOG = {
    "wide": Feature("wide", "open to anyone", widest="all"),
    "narrow": Feature("narrow", "owner only", widest="owner"),
    "mid": Feature("mid", "up to chosen", widest="chosen", default="owner"),
}


# --------------------------------------------------------------- the setting


def test_the_defaults_come_from_the_list() -> None:
    assert parse_levels("", CATALOG) == {"wide": "off", "narrow": "off", "mid": "owner"}
    assert parse_levels("") == {name: f.default for name, f in FEATURES.items()}


def test_levels_are_read_with_spaces_and_case_ignored() -> None:
    got = parse_levels(" Wide = ALL , mid=chosen,,", CATALOG)
    assert got == {"wide": "all", "narrow": "off", "mid": "chosen"}


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("nope=owner", "no feature called"),
        ("wide=everyone", "is not one of"),
        ("wide", "needs name=level"),
        ("wide=owner,wide=off", "named twice"),
        ("narrow=chosen", "owner at most"),
        ("narrow=all", "owner at most"),
        ("mid=all", "chosen at most"),
        ("x" * 3000, "too long"),
    ],
)
def test_a_wrong_setting_stops_startup_with_the_reason(text: str, message: str) -> None:
    with pytest.raises(FeatureSettingError, match=message):
        parse_levels(text, CATALOG)


def test_the_server_does_not_start_with_a_wrong_setting() -> None:
    with pytest.raises(ValueError, match="no feature called"):
        Settings(features="not_a_feature=owner")
    with pytest.raises(ValueError, match="at most"):
        Settings(features=f"{STAND_IN}=all")
    assert Settings(features=f"{STAND_IN}=off").feature_levels[STAND_IN] == "off"


def test_a_feature_cannot_be_listed_wider_than_its_default() -> None:
    with pytest.raises(ValueError, match="wider"):
        Feature("bad", "x", widest="owner", default="all")
    with pytest.raises(ValueError, match="name"):
        Feature("Bad Name", "x", widest="owner")


def test_the_stand_in_never_goes_past_the_owner() -> None:
    assert FEATURES[STAND_IN].widest == "owner"
    assert FEATURES[STAND_IN].default == "owner"  # as before the switches existed


# --------------------------------------------------------------- the one rule


@pytest.fixture
def store(tmp_path: Path) -> Iterator[AccountStore]:
    with AccountStore(
        tmp_path / "accounts.sqlite3", always_allowed=frozenset({ADMIN_EMAIL})
    ) as opened:
        yield opened


def _levels(**given: Level) -> dict[str, Level]:
    return {**{name: f.default for name, f in CATALOG.items()}, **given}


def _features(store: AccountStore | None, **levels: Level) -> Features:
    return Features(_levels(**levels), frozenset({ADMIN_EMAIL}), lambda: store, CATALOG)


class Cast:
    """The people a question is asked about."""

    def __init__(self, store: AccountStore) -> None:
        self.store = store
        self.owner = store.account_for_google("sub-owner", ADMIN_EMAIL)
        self.chosen = store.account_for_google("sub-chosen", FRIEND)
        self.other = store.account_for_google("sub-other", OTHER)
        self.disabled = store.account_for_google("sub-off", "off@example.com")
        store.set_disabled(self.disabled.name, True)
        self.disabled = store.get(self.disabled.name)
        store.set_feature(self.chosen.name, "mid", True)
        store.set_feature(self.disabled.name, "mid", True)
        store.set_feature(self.other.name, "narrow", True)  # by hand, past what is allowed


def _answers(features: Features, cast: Cast, name: str) -> dict[str, bool]:
    token = Caller("shared-token", None)
    got = {
        "owner": features.on_for(cast.owner, name),
        "chosen": features.on_for(cast.chosen, name),
        "other": features.on_for(cast.other, name),
        "disabled": features.on_for(cast.disabled, name),
        "token": features.on_for(None, name),
        "no caller": features.on_for_caller(None, name),
    }
    # Both ways in agree with the main rule.
    assert features.on_for_id(cast.owner.id, name) == got["owner"]
    assert features.on_for_id(cast.chosen.id, name) == got["chosen"]
    assert features.on_for_id(cast.other.id, name) == got["other"]
    assert features.on_for_id(cast.disabled.id, name) == got["disabled"]
    assert features.on_for_id(9999, name) is False
    assert features.on_for_caller(token, name) == got["token"]
    assert features.on_for_caller(Caller("a", cast.chosen), name) == got["chosen"]
    assert features.on_for_caller(Caller("a", cast.disabled), name) == got["disabled"]
    return got


@pytest.mark.parametrize(
    ("name", "level", "expected"),
    [
        # name, level, who has it: owner, chosen, other, disabled, token, no caller
        ("wide", "off", (0, 0, 0, 0, 0, 0)),
        ("wide", "owner", (1, 0, 0, 0, 1, 0)),
        ("wide", "chosen", (1, 0, 0, 0, 1, 0)),  # nobody is ticked for "wide"
        ("wide", "all", (1, 1, 1, 0, 1, 0)),
        ("mid", "off", (0, 0, 0, 0, 0, 0)),
        ("mid", "owner", (1, 0, 0, 0, 1, 0)),
        ("mid", "chosen", (1, 1, 0, 0, 1, 0)),
        ("narrow", "off", (0, 0, 0, 0, 0, 0)),
        ("narrow", "owner", (1, 0, 0, 0, 1, 0)),  # a row put in by hand changes nothing
    ],
)
def test_every_level_for_every_kind_of_caller(
    store: AccountStore, name: str, level: Level, expected: tuple[int, ...]
) -> None:
    cast = Cast(store)
    got = _answers(_features(store, **{name: level}), cast, name)
    assert tuple(int(v) for v in got.values()) == expected


def test_off_beats_a_stored_row_and_the_owner(store: AccountStore) -> None:
    cast = Cast(store)
    features = _features(store, mid="off")
    assert not features.on_for(cast.chosen, "mid")
    assert not features.on_for(cast.owner, "mid")
    assert not features.on_for(None, "mid")


def test_a_name_that_is_not_listed_is_a_mistake_in_the_code(store: AccountStore) -> None:
    features = _features(store)
    for ask in (
        lambda: features.on_for(None, "ghost"),
        lambda: features.on_for_id(1, "ghost"),
        lambda: features.on_for_caller(None, "ghost"),
        lambda: features.level("ghost"),
    ):
        with pytest.raises(KeyError, match="not a listed feature"):
            ask()


def test_a_server_without_accounts_has_only_the_operator(store: AccountStore) -> None:
    features = _features(None, mid="chosen", wide="all")
    cast = Cast(store)
    assert features.on_for(None, "mid")
    assert not features.on_for(cast.chosen, "mid")  # no store to read the tick from
    assert not features.on_for_id(cast.chosen.id, "wide")


def test_the_owner_is_known_by_email_and_an_account_without_one_is_not(
    store: AccountStore,
) -> None:
    features = _features(store, wide="owner")
    keyed, _ = store.create("keyed")
    assert keyed.email is None
    assert not features.on_for(keyed, "wide")
    assert features.is_owner(None)


def test_names_on_lists_what_is_on_sorted(store: AccountStore) -> None:
    cast = Cast(store)
    features = _features(store, wide="all", mid="chosen")
    assert features.names_on(cast.chosen) == ["mid", "wide"]
    assert features.names_on(cast.other) == ["wide"]
    assert features.names_on(cast.disabled) == []
    assert features.names_on(cast.owner) == ["mid", "wide"]


def test_levels_handed_straight_to_features_are_checked_too() -> None:
    with pytest.raises(ValueError, match="at most"):
        Features(_levels(narrow="all"), frozenset(), lambda: None, CATALOG)
    with pytest.raises(ValueError, match="at most"):
        Features(_levels(mid="all"), frozenset(), lambda: None, CATALOG)
    with pytest.raises(ValueError, match="bad feature level"):
        Features({**_levels(), "ghost": "owner"}, frozenset(), lambda: None, CATALOG)
    with pytest.raises(ValueError, match="bad feature level"):
        Features(_levels(mid="everyone"), frozenset(), lambda: None, CATALOG)  # type: ignore[arg-type]


def test_every_listed_feature_needs_a_level() -> None:
    with pytest.raises(ValueError, match="no level"):
        Features({}, frozenset(), lambda: None, CATALOG)


def test_taking_a_tick_off_works_on_the_next_question(store: AccountStore) -> None:
    cast = Cast(store)
    features = _features(store, mid="chosen")
    assert features.on_for(cast.chosen, "mid")
    store.set_feature(cast.chosen.name, "mid", False)
    assert not features.on_for(cast.chosen, "mid")
    store.set_feature(cast.chosen.name, "mid", True)
    store.set_feature(cast.chosen.name, "mid", True)  # twice is the same as once
    assert features.on_for(cast.chosen, "mid")
    with closing(sqlite3.connect(store.path)) as db:
        db.execute("DELETE FROM account_features")
        db.commit()
    assert not features.on_for(cast.chosen, "mid")  # read from the file, not remembered


# ------------------------------------------------------------- the table


def _rows(path: Path) -> list[tuple[int, str]]:
    with closing(sqlite3.connect(path)) as db:
        return [
            (int(a), str(f))
            for a, f in db.execute("SELECT account_id, feature FROM account_features")
        ]


def test_deleting_an_account_leaves_no_row_and_a_new_one_inherits_none(
    store: AccountStore,
) -> None:
    cast = Cast(store)
    assert (cast.chosen.id, "mid") in _rows(store.path)
    store.delete(cast.chosen.name)
    assert all(a != cast.chosen.id for a, _ in _rows(store.path))
    again = store.account_for_google("sub-chosen", FRIEND)
    assert again.id != cast.chosen.id
    assert not store.has_feature(again.id, "mid")


def test_a_person_deleting_their_own_account_leaves_no_row(store: AccountStore) -> None:
    cast = Cast(store)
    store.delete_own(cast.chosen.id)
    assert all(a != cast.chosen.id for a, _ in _rows(store.path))
    assert (cast.disabled.id, "mid") in _rows(store.path)  # others are untouched


def test_an_unknown_account_cannot_be_ticked(store: AccountStore) -> None:
    with pytest.raises(ValueError, match="no account"):
        store.set_feature("ghost", "mid", True)


def test_a_file_from_before_this_change_opens_keeps_its_data_and_gains_the_table(
    tmp_path: Path,
) -> None:
    path = tmp_path / "old.sqlite3"
    with AccountStore(path) as first:
        keep, key = first.create("jake")
    with closing(sqlite3.connect(path)) as db:
        db.execute("DROP TABLE account_features")
        db.commit()
    with AccountStore(path) as reopened:
        assert reopened.get("jake").id == keep.id
        assert reopened.authenticate(key) is not None
        reopened.set_feature("jake", "mid", True)
        assert reopened.has_feature(keep.id, "mid")


def test_features_of_lists_what_is_ticked_per_account(store: AccountStore) -> None:
    cast = Cast(store)
    got = store.features_of([cast.chosen.id, cast.owner.id])
    assert got == {cast.chosen.id: frozenset({"mid"}), cast.owner.id: frozenset()}
    assert store.features_of([]) == {}


# ------------------------------------------------------------- the server


def _settings(tmp_path: Path, **values: Any) -> Settings:
    return Settings(
        environment="test",
        accounts_db=tmp_path / "accounts.sqlite3",
        admin_emails=ADMIN_EMAIL,
        api_token=SecretStr(TOKEN),
        public_url=ORIGIN,
        api_requests_per_minute=100_000,
        sleeper_retry_backoff_seconds=0,
        **values,
    )


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    built = create_app(_settings(tmp_path))
    built.state.features = Features(
        _levels(mid="chosen"), frozenset({ADMIN_EMAIL}), lambda: built.state.accounts, CATALOG
    )

    @built.get("/api/v1/_probe", dependencies=[Depends(require_token)])
    def probe(request: Request) -> dict[str, bool]:
        if not feature_on(request, "mid"):
            raise HTTPException(status_code=404, detail="Not found")
        return {"ok": True}

    return built


@pytest.fixture
def api(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        yield client


def _accounts(api: TestClient) -> AccountStore:
    store: AccountStore = api.app.state.accounts  # type: ignore[attr-defined]
    return store


def _session(api: TestClient, subject: str, email: str) -> tuple[Account, str]:
    store = _accounts(api)
    store.allow_email(email)
    account = store.account_for_google(subject, email)
    return account, store.start_session(account.id, "web")[1]


def _as(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _probe(api: TestClient, token: str | None) -> Any:
    """The test route, asked by a signed-in browser (its cookie) or the shared token."""
    api.cookies.clear()
    if token is None:
        return api.get("/api/v1/_probe")
    if token == TOKEN:
        return api.get("/api/v1/_probe", headers=_as(token))
    api.cookies.set(SESSION_COOKIE, token)
    return api.get("/api/v1/_probe")


def test_a_route_is_404_for_an_account_without_the_feature_even_if_asked_directly(
    api: TestClient,
) -> None:
    friend, token = _session(api, "f", FRIEND)
    other, other_token = _session(api, "o", OTHER)
    _accounts(api).set_feature(friend.name, "mid", True)
    assert _probe(api, token).json() == {"ok": True}
    assert _probe(api, other_token).status_code == 404
    assert _probe(api, TOKEN).json() == {"ok": True}  # operator
    assert _probe(api, None).status_code == 401
    # Taking it off applies to the very next request, the same sign-in.
    _accounts(api).set_feature(friend.name, "mid", False)
    assert _probe(api, token).status_code == 404
    del other


def test_a_disabled_account_gets_nothing(api: TestClient) -> None:
    friend, token = _session(api, "f", FRIEND)
    _accounts(api).set_feature(friend.name, "mid", True)
    _accounts(api).set_disabled(friend.name, True)
    assert _probe(api, token).status_code in (401, 403, 404)


def test_auth_me_names_only_what_is_on_for_the_caller(api: TestClient) -> None:
    friend, token = _session(api, "f", FRIEND)
    _, other_token = _session(api, "o", OTHER)
    _, boss_token = _session(api, "b", ADMIN_EMAIL)
    _accounts(api).set_feature(friend.name, "mid", True)
    assert api.get("/auth/me").json()["features"] == []
    assert api.get("/auth/me", headers=_as(token)).json()["features"] == ["mid"]
    assert api.get("/auth/me", headers=_as(other_token)).json()["features"] == []
    assert api.get("/auth/me", headers=_as(boss_token)).json()["features"] == ["mid"]


def _admin(api: TestClient) -> str:
    _, token = _session(api, "b", ADMIN_EMAIL)
    api.cookies.clear()
    api.cookies.set(SESSION_COOKIE, token)
    return form_token(token)


def _button(page: str, name: str, feature: str) -> dict[str, str]:
    """The hidden fields of the page's own button for this account and feature."""
    forms = re.findall(
        r'<form class="inline" method="post" action="/admin/feature">(.*?)</form>', page
    )
    for form in forms:
        fields = dict(re.findall(r'name="(\w+)" value="([^"]*)"', form))
        if fields["name"] == name and fields["feature"] == feature:
            return fields
    raise AssertionError("no such button")


def test_the_admin_ticks_a_feature_for_an_account(api: TestClient) -> None:
    friend, token = _session(api, "f", FRIEND)
    _admin(api)
    page = api.get("/admin").text
    assert "mid: off" in page
    assert "wide" not in page.replace("wide-", "")  # only "chosen" features are offered
    # The page's own button, posted as it stands, ticks; the one after it unticks.
    first = _button(page, friend.name, "mid")
    assert first["on"] == "1"
    done = api.post("/admin/feature", data=first, headers=SAME_SITE)
    assert done.status_code == 303
    assert _accounts(api).has_feature(friend.id, "mid")
    page = api.get("/admin").text
    assert "mid: on" in page
    assert api.get("/auth/me", headers=_as(token)).json()["features"] == ["mid"]
    second = _button(page, friend.name, "mid")
    assert second["on"] == "0"
    api.post("/admin/feature", data=second, headers=SAME_SITE)
    assert not _accounts(api).has_feature(friend.id, "mid")
    assert _button(api.get("/admin").text, friend.name, "mid")["on"] == "1"


@pytest.mark.parametrize(
    "form",
    [
        {"feature": "wide", "on": "1"},  # level "off": not for chosen accounts
        {"feature": "narrow", "on": "1"},
        {"feature": "ghost", "on": "1"},
        {"feature": "mid", "on": "yes"},
        {"feature": "mid", "on": "1", "name": "nobody"},
    ],
)
def test_the_admin_form_refuses_what_cannot_be_chosen(
    api: TestClient, form: dict[str, str]
) -> None:
    friend, _ = _session(api, "f", FRIEND)
    csrf = _admin(api)
    data = {"name": friend.name, "csrf": csrf, **form}
    api.post("/admin/feature", data=data, headers=SAME_SITE)
    assert _accounts(api).features_of([friend.id]) == {friend.id: frozenset()}


def test_the_admin_post_needs_the_form_token_the_same_site_and_an_admin(
    api: TestClient,
) -> None:
    friend, token = _session(api, "f", FRIEND)
    csrf = _admin(api)
    form = {"name": friend.name, "feature": "mid", "on": "1"}
    no_token = api.post("/admin/feature", data=form, headers=SAME_SITE)
    assert no_token.status_code == 403
    other_site = api.post(
        "/admin/feature", data={**form, "csrf": csrf}, headers={"Origin": "https://evil.example"}
    )
    assert other_site.status_code == 403
    api.cookies.clear()
    api.cookies.set(SESSION_COOKIE, token)  # a signed-in person who is not the operator
    not_admin = api.post(
        "/admin/feature", data={**form, "csrf": form_token(token)}, headers=SAME_SITE
    )
    assert not_admin.status_code == 403
    assert not _accounts(api).has_feature(friend.id, "mid")


def test_the_alert_loops_way_in_uses_the_same_answer(api: TestClient) -> None:
    friend, _ = _session(api, "f", FRIEND)
    features: Features = api.app.state.features  # type: ignore[attr-defined]
    assert not feature_on_for(features, friend.id, "mid")
    _accounts(api).set_feature(friend.name, "mid", True)
    assert feature_on_for(features, friend.id, "mid")


# ------------------------------------------------------- the first real switch


def test_the_stand_in_is_for_the_owner_as_before_and_can_be_switched_off(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))
    features: Features = app.state.features
    with TestClient(app, base_url=ORIGIN):
        store: AccountStore = app.state.accounts
        boss = store.account_for_google("b", ADMIN_EMAIL)
        friend = store.account_for_google("f", FRIEND)
        assert features.on_for(boss, STAND_IN)
        assert features.on_for(None, STAND_IN)
        assert not features.on_for(friend, STAND_IN)
    killed = create_app(_settings(tmp_path, features=f"{STAND_IN}=off"))
    assert not killed.state.features.on_for(None, STAND_IN)
