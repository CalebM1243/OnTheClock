"""Command-line tools for working with real drafts.

    ontheclock sleeper watch <draft_id>            print picks live as they happen
    ontheclock sleeper context <draft_id>          print the draft context as JSON
    ontheclock sleeper record <draft_id> <dir>     save raw Sleeper JSON as test fixtures
    ontheclock sleeper crawl --seed <username> --season 2026 --out data/sleeper
                                                   collect finished public drafts for training
    ontheclock sleeper predict <draft_id> --models models/ --slot 3
                                                   who will still be there at your next picks
    ontheclock sleeper exclude <username>          never profile this account
    ontheclock sleeper forget <username>           take it out of the training corpus
    ontheclock sleeper projections 2027 --league <league_id>
                                                   projected season points in a league's scoring
    ontheclock sleeper snapshot --out data/snapshots
                                                   keep a dated copy of the season projections
                                                   and ADP (run daily in July to September)
    ontheclock ffc snapshot --out data/ffc --season 2027
                                                   keep a dated copy of Fantasy Football
                                                   Calculator's ADP (daily, July to September)
    ontheclock predict stats|train|history|demo ...
                                                   train and check the pick-prediction models
    ontheclock research plan --projections payload.json --season 2027
                                                   what researching the top players would cost
    ontheclock backtest run|adp-check ...
                                                   replay past drafts with the advice
    ontheclock sanity run --synthetic | --projections payload.json [--models dir]
                                                   simulate drafts, flag silly advice rosters
    ontheclock dynasty curves --stats data/stats-history --players players.json --until 2022
                                                   fit age curves, check them on later seasons
    ontheclock jobs run --data data                 run queued jobs (data/jobs/queue) one at a time
    ontheclock nflverse fetch|check --out data/nflverse --seasons 2015-2025
                                                   download and check free nflverse tables
    ontheclock news collect|verify|list|coverage --out data/news
                                                   the news layer's evidence log (dated copies)
    ontheclock news extract --out data/news --cutoff TIME [--dry-run]
                                                   agents (on the subscription) turn logged
                                                   news into events
    ontheclock projection teams --data data/nflverse --seasons 2016-2025
                                                   compare the as-of team-assignment rules
    ontheclock fantasypros capture|plan|list --out data/fantasypros --season 2027
                                                   dated private copies of FantasyPros data
                                                   (your own API key; run by hand)
    ontheclock admin accounts create <name> --server https://...
                                                   give someone a key to a deployed server

Tip: start a Sleeper mock draft, copy the draft id from its URL, and ``watch`` it.
"""

from __future__ import annotations

import argparse
import logging
import sys

from ontheclock import admin_cli, sleeper_cli
from ontheclock.backtest import cli as backtest_cli
from ontheclock.dynasty import cli as dynasty_cli
from ontheclock.fantasypros import cli as fantasypros_cli
from ontheclock.ffc import cli as ffc_cli
from ontheclock.jobs import cli as jobs_cli
from ontheclock.news import cli as news_cli
from ontheclock.nflverse import cli as nflverse_cli
from ontheclock.prediction import cli as predict_cli
from ontheclock.projection import cli as projection_cli
from ontheclock.recommend import keepers_cli
from ontheclock.research import cli as research_cli
from ontheclock.sanity import cli as sanity_cli
from ontheclock.story import cli as story_cli
from ontheclock.time_out import cli as time_out_cli


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ontheclock", description=__doc__.splitlines()[0])
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    platforms = parser.add_subparsers(dest="platform", required=True)

    sleeper_cli.add_parser(platforms)
    predict_cli.add_parser(platforms)
    research_cli.add_parser(platforms)
    admin_cli.add_parser(platforms)
    backtest_cli.add_parser(platforms)
    sanity_cli.add_parser(platforms)
    jobs_cli.add_parser(platforms)
    dynasty_cli.add_parser(platforms)
    keepers_cli.add_parser(platforms)
    nflverse_cli.add_parser(platforms)
    projection_cli.add_parser(platforms)
    news_cli.add_parser(platforms)
    fantasypros_cli.add_parser(platforms)
    ffc_cli.add_parser(platforms)
    story_cli.add_parser(platforms)
    time_out_cli.add_parser(platforms)

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    runs = {
        "sleeper": sleeper_cli.run,
        "predict": predict_cli.run,
        "research": research_cli.run,
        "admin": admin_cli.run,
        "backtest": backtest_cli.run,
        "sanity": sanity_cli.run,
        "jobs": jobs_cli.run,
        "dynasty": dynasty_cli.run,
        "keepers": keepers_cli.run,
        "nflverse": nflverse_cli.run,
        "projection": projection_cli.run,
        "news": news_cli.run,
        "fantasypros": fantasypros_cli.run,
        "ffc": ffc_cli.run,
        "story": story_cli.run,
        "time-out": time_out_cli.run,
    }
    try:
        return runs[args.platform](args)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
