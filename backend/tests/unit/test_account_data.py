"""The registry of per-account stores, and deleting one's own account in the store."""

from __future__ import annotations

from pathlib import Path

import pytest

from ontheclock.account_data import AccountDataHolders, caller_key
from ontheclock.accounts import AccountNotFoundError, AccountStore
from ontheclock.waivers.espn_store import EspnWaiverStore


def test_a_holder_registers_once() -> None:
    holders = AccountDataHolders()
    holders.register("a", "A", count=lambda _: 0, forget=lambda _: 0)
    with pytest.raises(ValueError, match="already registered"):
        holders.register("a", "A again", count=lambda _: 0, forget=lambda _: 0)


def test_forget_asks_every_holder_even_after_one_fails() -> None:
    holders = AccountDataHolders()
    asked: list[tuple[str, int]] = []

    def good(name: str, dropped: int) -> object:
        def forget(account_id: int) -> int:
            asked.append((name, account_id))
            return dropped

        return forget

    def bad(_: int) -> int:
        raise OSError("gone")

    holders.register("z", "Z", count=lambda _: 1, forget=good("z", 3))  # type: ignore[arg-type]
    holders.register("b", "B", count=lambda _: 1, forget=bad)
    holders.register("a", "A", count=lambda _: 0, forget=good("a", 0))  # type: ignore[arg-type]
    result = holders.forget(7)
    assert sorted(asked) == [("a", 7), ("z", 7)]
    assert result.counts == {"z": 3}  # holders that dropped nothing are left out
    assert result.failed == ("b",)


def test_counts_name_every_holder_and_unknown_as_minus_one() -> None:
    holders = AccountDataHolders()

    def bad(_: int) -> int:
        raise OSError("gone")

    holders.register("x", "X", count=lambda account_id: account_id * 2, forget=lambda _: 0)
    holders.register("y", "Y", count=bad, forget=lambda _: 0)
    assert holders.counts(4) == {"x": 8, "y": -1}
    assert holders.label("y") == "Y"


def test_the_espn_store_forgets_one_caller_only() -> None:
    store = EspnWaiverStore()
    advice: object = object()
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    store.put("account:1", "11", 2026, advice, now)  # type: ignore[arg-type]
    store.put("account:1", "12", 2026, advice, now)  # type: ignore[arg-type]
    store.put("account:2", "21", 2026, advice, now)  # type: ignore[arg-type]
    assert store.forget(caller_key(1)) == 2
    assert store.forget(caller_key(1)) == 0
    assert store.leagues("account:1") == []
    assert [k.league_id for k in store.leagues("account:2")] == ["21"]


def test_deleting_ones_own_key_account_ends_its_sessions(tmp_path: Path) -> None:
    with AccountStore(tmp_path / "a.sqlite3") as store:
        account, key = store.create("jake")
        store.start_session(account.id, "extension")
        deleted = store.delete_own(account.id)
        assert deleted.sessions == 1
        assert deleted.invite_removed is False
        assert store.authenticate(key) is None
        assert store.sessions_of(account.id) == []
        with pytest.raises(AccountNotFoundError):
            store.delete_own(account.id)


def test_the_operators_own_email_has_no_invite_to_remove(tmp_path: Path) -> None:
    boss = "boss@example.com"
    with AccountStore(tmp_path / "a.sqlite3", always_allowed=frozenset({boss})) as store:
        account = store.account_for_google("sub-boss", boss)
        deleted = store.delete_own(account.id)
        assert deleted.invite_removed is False
        assert store.may_sign_in(boss)  # still allowed: it is the operator's
        assert store.accounts() == []


def test_another_persons_invite_is_left_alone(tmp_path: Path) -> None:
    with AccountStore(tmp_path / "a.sqlite3") as store:
        store.allow_email("one@example.com")
        store.allow_email("two@example.com")
        account = store.account_for_google("sub-1", "one@example.com")
        assert store.delete_own(account.id).invite_removed is True
        assert [e.email for e in store.allowed_emails()] == ["two@example.com"]
