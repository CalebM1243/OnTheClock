"""The expert-rank mix for the owner's account only (``ONTHECLOCK_ADVICE_CONSENSUS=owner``).

The ranks are for personal use, so on a server others use, only the operator's own drafts
may be advised on them. These tests pin: the switch's words, the start-up refusal, what
the service serves each kind of caller whichever asks first, and that every way into
advice (the routes, the channel) passes the caller's say along. A guard reads the API
code, so a new way in that forgets the caller fails here."""

from __future__ import annotations

import ast
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock import main
from ontheclock.accounts import Account, AccountStore
from ontheclock.api.security import Caller, Gate
from ontheclock.config import Settings
from ontheclock.features import EXPERT_MIX
from ontheclock.main import create_app
from ontheclock.sessions import advice as advice_module
from ontheclock.sessions import findings as findings_module
from ontheclock.sessions.advice import AdviceService
from ontheclock.sessions.consensus import ExpertMix
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api import (
    ADVICE,
    CHANNEL,
    FAST,
    FINISHED_ID,
    LIVE_ID,
    finished_projection_rows,
    models_dir,
    read_until,
    serve_projections,
)
from tests.unit.test_expert_ranks import (
    MIXED,
    ORDER,
    RAW,
    Followed,
    points,
    rankings,
    service,
    source,
)

__all__ = ["models_dir"]  # the fixture, used by name

BOSS = "boss@example.com"
FRIEND = "friend@example.com"


@pytest.fixture(autouse=True)
def in_the_fixtures_season(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(advice_module, "_today", lambda: date(2027, 9, 5))
    monkeypatch.setattr(findings_module, "_today", lambda: date(2027, 9, 5))


# --- the switch ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "meant"),
    [
        (None, "off"),
        ("off", "off"),
        ("owner", "owner"),
        ("all", "all"),
        ("OWNER", "owner"),
        ("true", "all"),
        ("True", "all"),
        ("1", "all"),
        ("false", "off"),
        ("0", "off"),
        ("", "off"),
        (True, "all"),
        (False, "off"),
    ],
)
def test_the_switch_takes_off_owner_all_and_the_old_true_false(given: Any, meant: str) -> None:
    values = {} if given is None else {"advice_consensus": given}
    assert Settings(_env_file=None, **values).advice_consensus == meant


def test_the_switch_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for word, meant in (("owner", "owner"), ("true", "all"), ("false", "off")):
        monkeypatch.setenv("ONTHECLOCK_ADVICE_CONSENSUS", word)
        assert Settings(_env_file=None).advice_consensus == meant


def test_an_unknown_word_is_refused() -> None:
    with pytest.raises(ValueError, match="advice_consensus"):
        Settings(_env_file=None, advice_consensus="everyone")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("signup", "switch", "refused"),
    [
        ("open", "all", True),
        ("open", "true", True),
        ("open", "owner", False),
        ("open", "off", False),
        ("invite", "all", False),
        ("invite", "owner", False),
    ],
)
def test_open_sign_up_with_the_ranks_for_everyone_does_not_start(
    signup: str, switch: str, refused: bool
) -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        signup=signup,  # type: ignore[arg-type]
        advice_consensus=switch,  # type: ignore[arg-type]
    )
    assert (settings.consensus_problem is not None) is refused
    if refused:
        with pytest.raises(RuntimeError, match="ADVICE_CONSENSUS=all"):
            create_app(settings)
    else:
        create_app(settings)


def test_the_owner_is_the_shared_token_or_an_admin_account() -> None:
    settings = Settings(_env_file=None, admin_emails=BOSS)
    features = Gate(settings, None).features

    def account(number: int, email: str) -> Caller:
        made = Account(
            number, f"a{number}", "otc_xxxx", datetime(2026, 1, 1, tzinfo=UTC), email=email
        )
        return Caller(f"account:{number}", made)

    assert features.on_for_caller(Caller("1.2.3.4"), EXPERT_MIX)
    assert features.on_for_caller(account(1, BOSS), EXPERT_MIX)
    assert not features.on_for_caller(account(2, FRIEND), EXPERT_MIX)
    nobody = Gate(Settings(_env_file=None), None).features
    assert not nobody.on_for_caller(account(2, FRIEND), EXPERT_MIX)
    off = Gate(Settings(_env_file=None, admin_emails=BOSS, features="expert_mix=off"), None)
    assert not off.features.on_for_caller(Caller("1.2.3.4"), EXPERT_MIX)  # the kill switch


# --- the service ---------------------------------------------------------------------


async def test_in_owner_mode_the_owner_is_mixed_and_everyone_else_is_not_whoever_asks_first() -> (
    None
):
    for owner_first in (True, False):
        ranks = source([rankings(ORDER)])
        ranks.latest()
        await ranks.settled()
        advice = service(ExpertMix(ranks))
        asked = [True, False] if owner_first else [False, True]
        got = {who: await advice.inputs(Followed().session, owner=who) for who in asked}
        assert points(got[True].payload.rows) == pytest.approx(MIXED)
        assert got[True].payload.expert_ranks is not None
        assert points(got[False].payload.rows) == RAW
        assert got[False].payload.expert_ranks is None
        assert got[False].payload.stamp != got[True].payload.stamp
        # The default caller is not the owner.
        assert (await advice.inputs(Followed().session)).payload.expert_ranks is None
        await advice.close()


async def test_only_the_owner_is_ever_mixed_whatever_the_setting_word() -> None:
    ranks = source([rankings(ORDER)])
    ranks.latest()
    await ranks.settled()
    advice = service(ExpertMix(ranks))
    assert points((await advice.inputs(Followed().session, owner=True)).payload.rows) == (
        pytest.approx(MIXED)
    )
    assert points((await advice.inputs(Followed().session, owner=False)).payload.rows) == RAW
    await advice.close()


# --- the routes and the channel --------------------------------------------------------


def accounts_and_keys(tmp_path: Path) -> tuple[Path, str, str]:
    path = tmp_path / "accounts.sqlite3"
    with AccountStore(path, always_allowed=frozenset({BOSS})) as store:
        store.allow_email(FRIEND)
        boss = store.account_for_google("1", BOSS)
        friend = store.account_for_google("2", FRIEND)
        return (
            path,
            store.start_session(boss.id, "web")[1],
            store.start_session(friend.id, "web")[1],
        )


def owner_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    models_dir: Path | None = None,
    consensus: str = "owner",
) -> tuple[TestClient, dict[str, str], dict[str, str]]:
    """A server with ``owner`` on and the mix made up (every mix has the marker stamp)."""
    from ontheclock.sessions.consensus import ExpertRanksUsed, Mixed

    async def mixed(self: ExpertMix, rows: Any, stamp: int, **kw: Any) -> Mixed:
        used = ExpertRanksUsed(used=True, weight=0.25, scraped=date(2027, 8, 20), reason=None)
        return Mixed(tuple(rows), used, kw["new_stamp"]())

    monkeypatch.setattr(ExpertMix, "mixed", mixed)
    monkeypatch.setattr(main, "http_fetch", lambda: None)
    path, boss, friend = accounts_and_keys(tmp_path)
    settings = Settings(
        _env_file=None,
        environment="test",
        accounts_db=path,
        admin_emails=BOSS,
        api_requests_per_minute=100_000,
        sleeper_retry_backoff_seconds=0,
        advice_projections="sleeper",
        advice_consensus=consensus,  # type: ignore[arg-type]
        **({} if models_dir is None else {"models_dir": models_dir, "prediction_runs": 100}),  # type: ignore[arg-type]
    )
    client = TestClient(create_app(settings, polling=FAST))
    return client, {"Authorization": f"Bearer {boss}"}, {"Authorization": f"Bearer {friend}"}


@pytest.mark.parametrize("word", ["owner", "all"])
def test_advice_report_sheet_and_channel_give_the_mix_to_the_owner_only(
    word: str,
    fake_sleeper: FakeSleeperAPI,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    models_dir: Path,
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper)
    client, boss, friend = owner_api(tmp_path, monkeypatch, models_dir, word)
    sheet = f"/api/v1/sleeper/drafts/{LIVE_ID}/sheet"
    with client as api:
        for _ in range(2):  # whoever asks first, and again
            for headers, mixed in ((friend, False), (boss, True), (friend, False)):
                for route in (ADVICE, sheet):
                    body = api.get(route, params={"slot": 3}, headers=headers).json()
                    served = body["advice"] if route == sheet else body
                    assert ("expertRanks" in served["projections"]) is mixed, route
        # The channel: the same.
        for headers, mixed in ((friend, False), (boss, True)):
            token = headers["Authorization"].split()[1]
            with api.websocket_connect(CHANNEL) as socket:
                socket.send_json({"slot": 3, "advice": True, "adviceTop": 5, "token": token})
                message = read_until(socket, lambda m: m["type"] == "advice")
                assert ("expertRanks" in message["projections"]) is mixed


@pytest.mark.parametrize("who", ["boss", "friend"])
def test_a_finished_drafts_report_is_for_the_owner_only(
    who: str,
    fake_sleeper: FakeSleeperAPI,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_sleeper.load_scenario("mock_linear")
    serve_projections(fake_sleeper, finished_projection_rows())
    client, boss, friend = owner_api(tmp_path, monkeypatch)
    report = f"/api/v1/sleeper/drafts/{FINISHED_ID}/report"
    with client as api:
        # One caller per server: the fake serves a finished draft to its first reader.
        answer = api.get(report, headers=boss if who == "boss" else friend)
        assert answer.status_code == 200, answer.text
        assert ("expertRanks" in answer.json()["projections"]) is (who == "boss")


def test_every_call_into_the_inputs_carries_the_callers_say(
    fake_sleeper: FakeSleeperAPI,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    models_dir: Path,
) -> None:
    """The sheet's board comes from ``inputs`` as well as its advice: both must be asked
    for as the caller is, whichever of the two the answer happens to show."""
    fake_sleeper.load_scenario("league_snake_3rr")
    serve_projections(fake_sleeper)
    seen: list[bool] = []
    real = AdviceService.inputs

    async def spy(self: AdviceService, session: Any, **kwargs: Any) -> Any:
        seen.append(bool(kwargs.get("owner")))
        return await real(self, session, **kwargs)

    monkeypatch.setattr(AdviceService, "inputs", spy)
    client, boss, friend = owner_api(tmp_path, monkeypatch, models_dir)
    sheet = f"/api/v1/sleeper/drafts/{LIVE_ID}/sheet"
    with client as api:
        for headers, owner in ((friend, False), (boss, True)):
            seen.clear()
            assert api.get(sheet, params={"slot": 3}, headers=headers).status_code == 200
            assert seen
            assert set(seen) == {owner}


def test_the_channels_of_every_platform_know_who_the_operator_is(
    fake_sleeper: FakeSleeperAPI,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path, boss_key, friend_key = accounts_and_keys(tmp_path)
    settings = Settings(
        _env_file=None,
        environment="test",
        accounts_db=path,
        admin_emails=BOSS,
        advice_consensus="owner",
    )
    with TestClient(create_app(settings, polling=FAST)) as api:
        state = api.app.state  # type: ignore[attr-defined]
        store = state.gate.accounts
        boss = store.authenticate(boss_key)
        friend = store.authenticate(friend_key)
        for name in ("live_channels", "espn_channels", "practice_channels"):
            channels = getattr(state, name)
            assert channels.is_owner(Caller("account:b", boss)), name
            assert not channels.is_owner(Caller("account:f", friend)), name
            assert channels.is_owner(Caller("1.2.3.4")), name  # the shared token


def test_a_channel_with_no_owner_check_knows_only_the_token() -> None:
    from ontheclock.api.channel import LiveChannels
    from ontheclock.sessions import DraftHub

    channels = LiveChannels(DraftHub.__new__(DraftHub), None, lambda *_: 401)  # type: ignore[arg-type]
    assert channels.is_owner(Caller("1.2.3.4"))
    assert not channels.is_owner(Caller("account:1", object()))  # type: ignore[arg-type]


# --- the guard -----------------------------------------------------------------------

API = Path(__file__).parents[2] / "src" / "ontheclock"


def calls_missing_the_caller() -> list[str]:
    """Every call in the server code to the three things that mix in ranks that does not
    say ``owner=``: advice, a draft's inputs and the report (and the sheet that wraps them)."""
    watched = {"advice", "inputs", "report", "make_sheet"}
    missing = []
    for path in sorted(API.rglob("*.py")):
        if path.parts[-3:-1] == ("ontheclock", "sessions") and path.name in {
            "advice.py",
            "report.py",
            "sheet.py",
        }:
            continue
        if path.relative_to(API).parts[0] in {"backtest", "waivers"}:
            continue  # their own `reports` and `advice`, not the draft's
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(
                node.func, ast.Attribute | ast.Name
            ):
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else func.id
            if name not in watched or not node.args:
                continue
            first = ast.unparse(node.args[0])
            drafts = re.fullmatch(r"(self\.)?(session|draft_session)", first) is not None
            if isinstance(func, ast.Attribute):
                # Or whatever the first argument is called, on a receiver that is the
                # advice or report service.
                drafts = (
                    drafts
                    or re.fullmatch(
                        r"(self\.|channels\.)?_?(advice|reports)", ast.unparse(func.value)
                    )
                    is not None
                )
            if name == "make_sheet":
                drafts = True
            elif name in {"advice", "inputs", "report"} and (
                not drafts or not isinstance(func, ast.Attribute)
            ):
                continue
            owner_given = any(keyword.arg == "owner" for keyword in node.keywords)
            if not owner_given:
                missing.append(f"{path.relative_to(API)}:{node.lineno} {name}(...)")
    return missing


def test_every_way_into_a_drafts_advice_says_who_is_asking() -> None:
    assert calls_missing_the_caller() == []


def test_the_expert_mix_switch_off_stops_the_mix_for_everyone() -> None:
    on = Settings(_env_file=None, advice_consensus="all")
    assert main._expert_mix(on) is not None
    off = Settings(_env_file=None, advice_consensus="all", features="expert_mix=off")
    assert main._expert_mix(off) is None
