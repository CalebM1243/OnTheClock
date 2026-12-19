"""The operator's two steps for draft rewinds (docs/REWIND.md, "Setting a season up"):

    ontheclock backtest rewind-pack --corpus data/sleeper --season 2025 \\
        [--models data/models-train2024] --out data/rewind-pack-2025
        the season's ADP week by week (and a pick model that held it out), from the corpus
    ontheclock admin models rewind data/rewind-pack-2025 --season 2025
        upload it to the server (with ONTHECLOCK_MODELS_TOKEN, like a models push)

Sleeper's projections and stats the server reads itself, the first time a rewind of the
season is asked for.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

from ontheclock.backtest.rewind import CLEAN_SEASONS
from ontheclock.prediction.corpus import read_drafts
from ontheclock.rewind.data import MAX_PACK_BYTES, build_pack, zip_pack

TIMEOUT_SECONDS = 180.0


def add_pack_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    pack = commands.add_parser(
        "rewind-pack", help="a season's draft-rewind pack for the server (docs/REWIND.md)"
    )
    pack.add_argument("--corpus", type=Path, required=True, help="crawled drafts")
    pack.add_argument("--season", required=True, choices=sorted(CLEAN_SEASONS))
    pack.add_argument(
        "--models", type=Path, help="a pick model folder whose training held the season out"
    )
    pack.add_argument("--out", type=Path, required=True, help="an empty or new folder")


def run_pack(args: argparse.Namespace) -> int:
    if args.out.exists() and any(args.out.iterdir()):
        raise SystemExit(f"{args.out} is not empty")
    try:
        names = build_pack(read_drafts(args.corpus), args.season, args.out, args.models)
    except (OSError, ValueError, KeyError) as exc:
        raise SystemExit(f"no pack: {exc}") from exc
    size = len(zip_pack(args.out))
    print(f"{args.out}: {', '.join(names)} ({size / 1e6:.1f} MB zipped)")
    return 0


def push_pack(base: str, token: str, folder: Path, season: str) -> int:
    """Uploads the pack in ``folder`` for ``season``; 0 when the server took it."""
    if season not in CLEAN_SEASONS:
        raise SystemExit(f"--season must be one of {', '.join(sorted(CLEAN_SEASONS))}")
    content = zip_pack(folder)
    if len(content) > MAX_PACK_BYTES:
        raise SystemExit(f"{folder} is larger than the server takes")
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/zip"}
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False) as client:
            response = client.post(
                f"{base}/api/v1/admin/rewind/{season}", headers=headers, content=content
            )
    except httpx.HTTPError as exc:
        print(f"error: could not reach the server ({type(exc).__name__})", file=sys.stderr)
        return 1
    if response.status_code == 404:
        print(
            "error: the server has no rewind routes (it needs ONTHECLOCK_REWIND_DIR, set by"
            " the image on the volume, and a models or admin token)",
            file=sys.stderr,
        )
        return 1
    if response.status_code != 200:
        print(f"error ({response.status_code}): {response.text[:300]}", file=sys.stderr)
        return 1
    print(f"the {season} rewind pack is on the server: {response.json()}")
    return 0
