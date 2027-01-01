"""``ontheclock admin``: the operator's tools for a deployed server.

    ontheclock admin new-secret                 a random secret for ONTHECLOCK_ADMIN_TOKEN
    ontheclock admin accounts list              who has an account
    ontheclock admin accounts create NAME       a new account; prints its key once
    ontheclock admin accounts rotate NAME       a new key; the old one stops working
    ontheclock admin accounts disable NAME      the key stops working (enable undoes it)
    ontheclock admin accounts enable NAME
    ontheclock admin accounts delete NAME       forget the account
    ontheclock admin models ...                 new models on the server (models_cli)
    ontheclock admin captures pull --out DIR    copy the server's in-season captures here
                                                (--new-record: after a lost server disk)
    ontheclock admin trade-offers NAME --db F   what came of an account's marked trade offers
    ontheclock admin deletions save --out FILE  before a copy of the disk is put back: the
                                                numbers of the deleted accounts
    ontheclock admin deletions repeat FILE      after it: which accounts came back; with
                                                --yes, delete them again

The ``accounts`` commands talk to a server, ``--server https://...`` (or
``ONTHECLOCK_SERVER``), with the admin token from ``ONTHECLOCK_ADMIN_TOKEN``: never
from the command line, where it would end up in the shell's history. ``--db FILE``
works on an accounts file directly instead, for a server on this computer.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from ontheclock import models_cli
from ontheclock.account_data import caller_key
from ontheclock.accounts import Account, AccountError, AccountStore
from ontheclock.inseason import pull as captures_pull
from ontheclock.sealing import DataKey
from ontheclock.trades.offers import OFFERS_FILE, OfferStore, report

TIMEOUT_SECONDS = 20.0
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
ACTIONS = ("list", "create", "rotate", "disable", "enable", "delete", "drop-unreadable")
NO_NAME = ("list", "drop-unreadable")


def add_parser(groups: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    admin = groups.add_parser("admin", help="manage a deployed server's accounts")
    commands = admin.add_subparsers(dest="command", required=True)
    secret = commands.add_parser(
        "new-secret", help="print a random secret (tokens, ONTHECLOCK_DATA_KEY)"
    )
    secret.add_argument(
        "--hex", action="store_true", help="as hex digits (for ONTHECLOCK_IMPORT_SALT)"
    )
    accounts = commands.add_parser("accounts", help="list, create or change accounts")
    accounts.add_argument("action", choices=ACTIONS)
    accounts.add_argument("name", nargs="?", help="the account (not for list)")
    where = accounts.add_mutually_exclusive_group()
    where.add_argument("--server", help="the server's https address (or ONTHECLOCK_SERVER)")
    where.add_argument("--db", type=Path, help="work on this accounts file directly")
    offers = commands.add_parser(
        "trade-offers", help="print what came of one account's marked trade offers"
    )
    offers.add_argument("name", help="the account")
    offers.add_argument("--db", type=Path, required=True, help="the server's accounts file")
    deletions = commands.add_parser(
        "deletions", help="deleted accounts, around putting a copy of the disk back"
    )
    actions = deletions.add_subparsers(dest="action", required=True)
    save = actions.add_parser("save", help="save the deleted accounts' numbers")
    save.add_argument("--out", type=Path, required=True, help="the file to save them in")
    repeat = actions.add_parser("repeat", help="delete again the accounts that came back")
    repeat.add_argument("file", type=Path, help="the file `deletions save` wrote")
    repeat.add_argument("--yes", action="store_true", help="delete them (can't be undone)")
    for action in (save, repeat):
        action.add_argument("--server", help="the server's https address (or ONTHECLOCK_SERVER)")
    models_cli.add_parser(commands)
    captures = commands.add_parser("captures", help="copy the server's in-season captures")
    captures.add_argument("action", choices=("pull",))
    captures.add_argument("--out", type=Path, required=True, help="the folder to keep them in")
    captures.add_argument("--server", help="the server's https address (or ONTHECLOCK_SERVER)")
    captures.add_argument(
        "--new-record",
        action="store_true",
        help="only if the server is known to have lost its disk: keep the held record as "
        "before-<date>/ in --out and copy the server's new record beside it",
    )


def run(args: argparse.Namespace) -> int:
    if args.command == "new-secret":
        print(secrets.token_hex(32) if args.hex else secrets.token_urlsafe(32))
        return 0
    if args.command == "models":
        server = args.server or os.environ.get("ONTHECLOCK_SERVER", "")
        if not server:
            raise SystemExit("say which server: --server https://... (or set ONTHECLOCK_SERVER)")
        return models_cli.run(args, _base_url(server))
    if args.command == "captures":
        return _pull_captures(args)
    if args.command == "trade-offers":
        return _trade_offers(args)
    if args.command == "deletions":
        return _deletions(args)
    if args.action not in NO_NAME and not args.name:
        raise SystemExit(f"`accounts {args.action}` needs the account's NAME")
    if args.db is not None:
        if args.action == "drop-unreadable":
            # Only the server knows its data key; without it here, every sealed value
            # would look unreadable and be dropped.
            raise SystemExit("`accounts drop-unreadable` runs on the server: use --server")
        return _local(args.db, args.action, args.name)
    server = args.server or os.environ.get("ONTHECLOCK_SERVER", "")
    if not server:
        raise SystemExit("say which server: --server https://... (or set ONTHECLOCK_SERVER)")
    token = os.environ.get("ONTHECLOCK_ADMIN_TOKEN", "").strip()
    if not token:
        raise SystemExit(
            "set ONTHECLOCK_ADMIN_TOKEN to the server's admin token first (PowerShell: "
            "$env:ONTHECLOCK_ADMIN_TOKEN = Read-Host 'admin token')"
        )
    return _remote(_base_url(server), token, args.action, args.name)


def _trade_offers(args: argparse.Namespace) -> int:
    """Offers by what the plan cost the other team (trades/offers.py). Reads the file
    beside the accounts file with ONTHECLOCK_DATA_KEY, on the server's own computer."""
    key = os.environ.get("ONTHECLOCK_DATA_KEY", "").strip()
    if not key:
        raise SystemExit("set ONTHECLOCK_DATA_KEY to the server's data key first")
    try:
        with AccountStore(args.db) as accounts:
            account = accounts.get(args.name)
    except AccountError as exc:
        raise SystemExit(str(exc)) from exc
    file = args.db.with_name(OFFERS_FILE)
    if not file.exists():
        raise SystemExit(f"no offers file beside {args.db}")
    store = OfferStore(file, DataKey(key))
    try:
        print(report(store.offers(caller_key(account.id))))
    finally:
        store.close()
    return 0


def _deletions(args: argparse.Namespace) -> int:
    """Save the deleted accounts' numbers, or send a saved list back (docs/DEPLOY.md,
    "Putting a copy of the disk back"). Numbers only: the file says nothing about
    anyone."""
    server = args.server or os.environ.get("ONTHECLOCK_SERVER", "")
    if not server:
        raise SystemExit("say which server: --server https://... (or set ONTHECLOCK_SERVER)")
    token = os.environ.get("ONTHECLOCK_ADMIN_TOKEN", "").strip().lstrip("\ufeff")
    if not token:
        raise SystemExit(
            "set ONTHECLOCK_ADMIN_TOKEN to the server's admin token first (PowerShell: "
            "$env:ONTHECLOCK_ADMIN_TOKEN = Read-Host 'admin token')"
        )
    url = f"{_base_url(server)}/api/v1/admin/deleted-accounts"
    body: dict[str, Any] | None = None
    if args.action == "repeat":
        body = _repeat_body(args.file, bool(args.yes))
        if body is None:
            return 1
        url += "/repeat"
    elif args.out.exists():
        # The list saved before the restore is the only one that is right.
        print(f"error: {args.out} exists already; it is not overwritten", file=sys.stderr)
        return 1
    data = _ask_deletions(url, token, body)
    if data is None:
        return 1
    if body is None:
        args.out.write_text(json.dumps(data), encoding="utf-8")
        print(f"{len(data['numbers'])} deleted accounts' numbers saved in {args.out}")
        return 0
    return _report_repeat(data, _shown_file(args.file))


def _repeat_body(saved: Path, yes: bool) -> dict[str, Any] | None:
    """What to send back: the saved list and, with --yes, the accounts the run without
    it showed. ``None`` (said on stderr) when either can't be read."""
    try:
        body = json.loads(saved.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        print(f"error: {saved} can't be read ({type(exc).__name__})", file=sys.stderr)
        return None
    if not isinstance(body, dict):
        print(f"error: {saved} is not a saved list", file=sys.stderr)
        return None
    body["apply"] = yes
    if yes:
        # Only what the run without --yes showed is deleted.
        try:
            body["expect"] = json.loads(_shown_file(saved).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(
                "error: run the command without --yes first, to see which accounts are back",
                file=sys.stderr,
            )
            return None
    return body


def _ask_deletions(url: str, token: str, body: dict[str, Any] | None) -> dict[str, Any] | None:
    """The server's answer, or ``None`` (said on stderr) when it can't be had."""
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False) as client:
            response = client.request(
                "GET" if body is None else "POST",
                url,
                json=body,
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError as exc:
        print(f"error: could not reach the server ({type(exc).__name__})", file=sys.stderr)
        return None
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except (ValueError, AttributeError):
            detail = response.text[:200]
        print(f"error ({response.status_code}): {detail}", file=sys.stderr)
        return None
    data: dict[str, Any] = response.json()
    return data


def _report_repeat(data: dict[str, Any], shown: Path) -> int:
    """Say what the server answered, and keep beside the list what --yes may delete."""
    if not data["applied"]:
        shown.write_text(json.dumps(data["restored"]), encoding="utf-8")
        print(
            f"{len(data['restored'])} deleted accounts are back in this copy: "
            f"{data['restored']}. Nothing was deleted; run again with --yes to delete them."
        )
        if len(data["restored"]) > data["most"]:
            print(
                f"That is more than the {data['most']} the server deletes at once, so "
                "--yes will be refused. Check the list; if it is right, delete them "
                "one by one (`admin accounts delete NAME`)."
            )
        return 0
    print(f"deleted again: {len(data['deleted'])} accounts {data['deleted']}")
    shown.write_text(json.dumps(data["kept"]), encoding="utf-8")
    if data["kept"]:
        print(
            f"error: {len(data['kept'])} accounts were kept because some of their data "
            f"couldn't be deleted: {data['kept']}. Run the command again.",
            file=sys.stderr,
        )
        return 1
    shown.unlink(missing_ok=True)
    return 0


def _shown_file(saved: Path) -> Path:
    """Beside the saved list: the accounts the run without --yes showed."""
    return saved.with_name(saved.name + ".shown")


def _base_url(server: str) -> str:
    parts = urlsplit(server.strip())
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise SystemExit(f"--server must be an https:// address, not {server!r}")
    if parts.scheme == "http" and parts.hostname not in LOCAL_HOSTS:
        # The admin token would cross the network in the clear.
        raise SystemExit("--server must use https:// (plain http only for localhost)")
    return f"{parts.scheme}://{parts.netloc}"


def _pull_captures(args: argparse.Namespace) -> int:
    server = args.server or os.environ.get("ONTHECLOCK_SERVER", "")
    if not server:
        raise SystemExit("say which server: --server https://... (or set ONTHECLOCK_SERVER)")
    base = _base_url(server)
    token = os.environ.get("ONTHECLOCK_MODELS_TOKEN", "") or os.environ.get(
        "ONTHECLOCK_ADMIN_TOKEN", ""
    )
    token = token.strip().lstrip("\ufeff")  # PowerShell 5.1 pipes a byte-order mark
    if not token:
        raise SystemExit(
            "set ONTHECLOCK_MODELS_TOKEN (or ONTHECLOCK_ADMIN_TOKEN) first (PowerShell: "
            "$env:ONTHECLOCK_MODELS_TOKEN = Read-Host 'models token')"
        )
    pulled = captures_pull.Pulled()
    code = 0
    try:
        asyncio.run(
            captures_pull.pull(
                base,
                token,
                args.out,
                pulled=pulled,
                new_record=args.new_record,
                # A proxy from the environment has no business with a local server.
                trust_env=urlsplit(base).hostname not in LOCAL_HOSTS,
            )
        )
    except captures_pull.PullError as exc:
        print(f"error: {exc}", file=sys.stderr)
        code = exc.exit_code
    print(
        f"{pulled.lines} new manifest lines, {pulled.files} files downloaded "
        f"({pulled.bytes // 1000} KB) into {args.out}"
        + (f"; head {pulled.head[:12]}" if pulled.head else "")
        + f"; {pulled.stores} ESPN number and Wednesday files copied"
    )
    for note in pulled.notes:
        print(note)
    return code


# ------------------------------------------------------------------ printing


def _when(moment: datetime | str | None) -> str:
    if moment is None:
        return "never"
    if isinstance(moment, str):
        moment = datetime.fromisoformat(moment)
    return moment.strftime("%Y-%m-%d %H:%M UTC")


def _row(name: str, hint: str, disabled: bool, created: Any, seen: Any) -> str:
    state = "DISABLED" if disabled else "active"
    return f"{name:<20} {hint}...  {state:<8}  created {_when(created)}  last seen {_when(seen)}"


def _print_key(name: str, key: str) -> None:
    print(f"Key for {name} (shown once; the server keeps only its hash):\n")
    print(f"    {key}\n")
    print("Give it to them privately. They paste it into the extension or dashboard.")


# ------------------------------------------------------------------ the two ways


def _local(path: Path, action: str, name: str | None) -> int:
    store = AccountStore(path)
    try:
        if action == "list":
            accounts: list[Account] = store.accounts()
            for account in accounts:
                print(
                    _row(
                        account.name,
                        account.key_hint,
                        account.disabled,
                        account.created_at,
                        account.last_seen_at,
                    )
                )
            if not accounts:
                print("no accounts yet")
            return 0
        if name is None:  # run() checks this; for the type checker
            raise SystemExit("an account NAME is needed")
        if action in ("create", "rotate"):
            account, key = store.create(name) if action == "create" else store.rotate(name)
            _print_key(account.name, key)
        elif action in ("disable", "enable"):
            account = store.set_disabled(name, action == "disable")
            print(f"{account.name}: {'disabled' if account.disabled else 'enabled'}")
        else:
            store.delete(name)
            print(f"deleted {name}")
        return 0
    except AccountError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        store.close()


def _request(base: str, action: str, name: str | None) -> tuple[str, str, dict[str, Any] | None]:
    """The method, URL and body that ask the server for ``action``."""
    url = f"{base}/api/v1/admin/accounts"
    if action == "drop-unreadable":
        return "POST", f"{base}/api/v1/admin/sign-in-data/drop-unreadable", None
    if name is not None and action != "create":
        url += "/" + quote(name.strip(), safe="")
    if action == "list":
        return "GET", url, None
    if action == "create":
        return "POST", url, {"name": name}
    if action == "delete":
        return "DELETE", url, None
    return "POST", f"{url}/{action}", None


def _remote(base: str, token: str, action: str, name: str | None) -> int:
    method, url, body = _request(base, action, name)
    headers = {"Authorization": f"Bearer {token}"}
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False) as client:
            response = client.request(method, url, json=body, headers=headers)
    except httpx.HTTPError as exc:
        print(f"error: could not reach {base} ({type(exc).__name__})", file=sys.stderr)
        return 1
    if response.status_code == 404 and action == "list":
        print(
            "error: the server has no admin routes: is ONTHECLOCK_ADMIN_TOKEN set on it?",
            file=sys.stderr,
        )
        return 1
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text[:200]
        print(f"error ({response.status_code}): {detail}", file=sys.stderr)
        return 1
    if action == "delete":
        print(f"deleted {name}")
        return 0
    data = response.json()
    if action == "list":
        for row in data:
            print(
                _row(
                    row["name"],
                    row["keyHint"],
                    row["disabled"],
                    row["createdAt"],
                    row["lastSeenAt"],
                )
            )
        if not data:
            print("no accounts yet")
    elif action in ("create", "rotate"):
        _print_key(data["account"]["name"], data["key"])
    elif action == "drop-unreadable":
        print(
            f"dropped {data['emails']} emails, {data['googleIds']} Google ids and "
            f"{data['invites']} invite-list entries that the server's data key can't open"
        )
        if data.get("alertsRestart"):
            print(
                f"phone alerts: forgot {data.get('phones', 0)} phones and made a new signing "
                "key. Restart the service; people then turn alerts on again on each phone"
            )
    else:
        print(f"{data['name']}: {'disabled' if data['disabled'] else 'enabled'}")
    return 0
