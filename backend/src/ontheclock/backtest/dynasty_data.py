"""Load what the dynasty replay needs (:class:`~ontheclock.backtest.dynasty.DynastyData`)
from files: the dynasty corpus, season stats and Sleeper's player list.

Every fitted piece is fitted per draft season Y on seasons up to Y - 1 only, and every
ADP table is week by week (:class:`~ontheclock.prediction.dataset.AdpBook`), so nothing
a replayed draft is given was known only after it.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.backtest.dynasty import KINDS, DynastyData, Points, has_idp
from ontheclock.backtest.scoring import points_by_player
from ontheclock.domain.enums import Position
from ontheclock.dynasty.aging import PlayerSeason, fit_curves, load_births
from ontheclock.dynasty.cli import STATS_FILE, load_folder
from ontheclock.dynasty.drafts import VETERANS_ONLY, DraftKind, classify, load_rookie_seasons
from ontheclock.dynasty.rank import DynastyModel
from ontheclock.dynasty.rookies import fit_rookie_map, rookie_seasons_played
from ontheclock.dynasty.value import DynastySettings
from ontheclock.prediction.adp import AdpTable
from ontheclock.prediction.corpus import CorpusDraft, read_drafts
from ontheclock.prediction.dataset import AdpBook, DatasetConfig

MAX_STATS_BYTES = 64 * 1024 * 1024


def of_kind(
    drafts: Iterable[CorpusDraft], rookies: Mapping[str, int], kind: DraftKind
) -> Iterable[CorpusDraft]:
    """The drafts of ``kind`` (veterans-only startups are a market of their own and
    left out of the startup one; leagues with defensive players are left out)."""
    for draft in drafts:
        if has_idp(draft) or classify(draft, rookies) is not kind:
            continue
        if kind is DraftKind.STARTUP and draft.platform_player_type == VETERANS_ONLY:
            continue
        yield draft


def kind_books(
    corpus: Path, rookies: Mapping[str, int], *, min_drafts: int
) -> dict[DraftKind, AdpBook]:
    """Week-by-week dynasty ADP for each kind of draft (one pass over the corpus each)."""
    config = DatasetConfig(min_adp_drafts=min_drafts)
    return {
        kind: AdpBook.build(of_kind(read_drafts(corpus), rookies, kind), config) for kind in KINDS
    }


def rookie_tables(book: AdpBook, seasons: Iterable[int]) -> dict[int, AdpTable]:
    """Each season's whole rookie-draft ADP (all formats), where there is one."""
    out: dict[int, AdpTable] = {}
    for season in seasons:
        table = book.tables.get(AdpBook.key(str(season)))
        if table is not None:
            out[season] = table
    return out


def fit_models(
    seasons: Mapping[int, Mapping[str, PlayerSeason]],
    births: Mapping[str, date],
    rookie_book: AdpBook,
    draft_seasons: Iterable[int],
    settings: DynastySettings,
) -> dict[int, DynastyModel]:
    """Draft season Y -> the model fitted on seasons up to Y - 1 only."""
    models: dict[int, DynastyModel] = {}
    for season in draft_seasons:
        until = season - 1
        curves = fit_curves(seasons, births, until=until)
        tables = rookie_tables(rookie_book, range(min(seasons), season))
        rows = rookie_seasons_played(tables, seasons, until=until)
        models[season] = DynastyModel(curves, fit_rookie_map(rows, until=until), settings)
    return models


class SeasonPoints:
    """Real season points per player in a league's scoring, from ``stats-<season>.json``
    files (unscaled: a season still being played counts the weeks played)."""

    def __init__(self, rows: Mapping[int, list[SleeperStatRow]]) -> None:
        self._rows = rows
        self._cache: dict[tuple[int, float, float], dict[str, float]] = {}

    def __call__(self, season: int, ppr: float, te_premium: float) -> Points:
        key = (season, ppr, te_premium)
        if key not in self._cache:
            rows = self._rows.get(season)
            if rows is None:
                raise ValueError(f"no stats for {season}")
            self._cache[key] = points_by_player(rows, ppr=ppr, te_premium=te_premium)
        return self._cache[key]

    @classmethod
    def load(cls, folder: Path, seasons: Iterable[int]) -> SeasonPoints:
        rows: dict[int, list[SleeperStatRow]] = {}
        for season in seasons:
            path = folder / f"stats-{season}.json"
            if not STATS_FILE.fullmatch(path.name) or not path.is_file():
                raise SystemExit(f"missing {path}")
            if path.stat().st_size > MAX_STATS_BYTES:
                raise SystemExit(f"{path} is too large to be a season of stats")
            rows[season] = STAT_ROWS.validate_python(json.loads(path.read_text(encoding="utf-8")))
        return cls(rows)


def load_positions(path: Path) -> dict[str, Position]:
    """Player id -> position from Sleeper's player list (unknown positions left out)."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path} is not Sleeper's player list")
    names = {position.value for position in Position}
    out: dict[str, Position] = {}
    for player_id, player in raw.items():
        value = player.get("position") if isinstance(player, dict) else None
        if value in names:
            out[str(player_id)] = Position(value)
    return out


def load_dynasty_data(
    *,
    corpus: Path,
    stats: Path,
    players: Path,
    snapshot: int,
    games: dict[int, int],
    draft_seasons: range,
    last_scored: int,
    settings: DynastySettings,
    min_adp_drafts: int,
) -> DynastyData:
    rookies = load_rookie_seasons(players, snapshot)
    books = kind_books(corpus, rookies, min_drafts=min_adp_drafts)
    seasons = load_folder(stats, games)
    births = load_births(players)
    return DynastyData(
        books=books,
        seasons=seasons,
        points=SeasonPoints.load(stats, range(draft_seasons.start, last_scored + 1)),
        births=births,
        rookies=rookies,
        models=fit_models(seasons, births, books[DraftKind.ROOKIE], draft_seasons, settings),
        positions=load_positions(players),
    )
