"""``ontheclock projection``: tools for the in-house projection system.

    ontheclock projection teams --data data/nflverse --seasons 2016-2025
        how the prior-team and week-1-roster rules differ each season, for players
        who played the year before (the size of the week-1 roster's late-cut leak), after
        building and auditing each as-of dataset

Reads the cache that ``ontheclock nflverse fetch`` fills (player_stats, schedules,
draft_picks, rosters and weekly_rosters). Free data, no cost. See docs/PROJECTIONS.md.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ontheclock.nflverse.cache import Cache, NflverseError
from ontheclock.nflverse.cli import DEFAULT_OUT, parse_seasons
from ontheclock.projection.asof import TeamMode, build_asof, team_assignment_report


def add_parser(platforms: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    proj = platforms.add_parser("projection", help="in-house projection system tools")
    commands = proj.add_subparsers(dest="command", required=True)
    teams = commands.add_parser("teams", help="compare the two team-assignment rules")
    teams.add_argument("--data", type=Path, default=DEFAULT_OUT, help="nflverse cache directory")
    teams.add_argument("--seasons", type=parse_seasons, required=True)
    teams.add_argument(
        "--first-season", type=int, default=2012, help="oldest season of history to read"
    )


def run(args: argparse.Namespace) -> int:
    cache = Cache(args.data)
    print("season  played_last_year  week1  same  moved  new  missing_from_week1")
    try:
        for season in args.seasons:
            # the audited builds first: a leak here must stop the report
            prior = build_asof(cache, season, first_season=args.first_season)
            build_asof(
                cache, season, team_mode=TeamMode.WEEK1_ROSTER, first_season=args.first_season
            )
            r = team_assignment_report(cache, season, first_season=args.first_season, prior=prior)
            print(
                f"{r.season}  {r.prior_team_players:16}  {r.week1_players:5}  {r.same_team:4}  "
                f"{r.moved:5}  {r.new_to_the_league:3}  {r.missing_from_week1:18}"
            )
    except NflverseError as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    return 0
