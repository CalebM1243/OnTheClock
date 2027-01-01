"""Each ESPN team's starting style, from the past drafts the extension sent for Scouting,
kept for that league's practice drafts (#2335). Numbers per team id only: no picks, no
owner keys, no players."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Sequence
from dataclasses import dataclass, fields, replace
from typing import Any

import numpy as np

from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Platform, RosterSlot
from ontheclock.domain.models import (
    DraftContext,
    DraftSettings,
    Manager,
    RosterRequirements,
    ScoringSettings,
)
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import AdpBook, DatasetConfig
from ontheclock.prediction.models import LogitMixture, PickModel
from ontheclock.prediction.priors import PastDraft, Starts, starting_points
from ontheclock.scouting.report import Leaguemate

VERSION = 1
"""Of the saved form. A saved copy with another is read as having no styles."""


@dataclass(frozen=True)
class TeamStyles:
    model: str
    """:func:`model_mark` of the pick model they were worked out with."""
    seasons: int
    """Past seasons they come from."""
    priors: dict[str, tuple[float, ...]]
    """ESPN team id -> log-probability of each of the model's styles."""
    same_league: tuple[str, ...]
    """The teams whose past drafts are this league's own."""
    last_year: bool = False
    """Worked out from last season's copy, where a team stands for its manager: the notes
    say so. Not part of the saved form."""

    def starts(self, model: PickModel) -> Starts | None:
        """The priors for ``model``; ``None`` for any other model than theirs."""
        if model_mark(model) != self.model:
            return None
        return Starts(
            {team: np.array(values) for team, values in self.priors.items()}, self.same_league
        )

    def only(self, teams: Collection[str]) -> TeamStyles:
        """Without the teams that are not in ``teams`` (they left the league)."""
        return replace(
            self,
            priors={t: v for t, v in self.priors.items() if t in teams},
            same_league=tuple(t for t in self.same_league if t in teams),
        )

    @property
    def mark(self) -> str:
        """Changes when any of the styles does."""
        return hashlib.sha256(json.dumps(self.saved(), sort_keys=True).encode()).hexdigest()[:16]

    def saved(self) -> dict[str, Any]:
        return {
            "version": VERSION,
            "model": self.model,
            "seasons": self.seasons,
            "priors": self.priors,
            "sameLeague": self.same_league,
        }

    @classmethod
    def read(cls, saved: object) -> TeamStyles | None:
        """The styles from :meth:`saved`; ``None`` for anything else."""
        if not isinstance(saved, dict) or saved.get("version") != VERSION:
            return None
        try:
            return cls(
                model=str(saved["model"]),
                seasons=int(saved["seasons"]),
                priors={
                    str(team): tuple(float(v) for v in values)
                    for team, values in saved["priors"].items()
                },
                same_league=tuple(str(team) for team in saved["sameLeague"]),
            )
        except (AttributeError, KeyError, TypeError, ValueError):
            return None


def model_mark(model: PickModel) -> str:
    """A short mark that changes when the pick model's styles do."""
    if not isinstance(model, LogitMixture):
        return ""
    seen = hashlib.sha256(np.asarray(model.log_prior, dtype=np.float64).tobytes())
    for component in model.components:
        for part in fields(component):
            seen.update(np.asarray(getattr(component, part.name), dtype=np.float64).tobytes())
    return seen.hexdigest()[:16]


def team_styles(
    model: PickModel,
    book: AdpBook,
    max_rounds: int | None,
    mates: Sequence[Leaguemate],
    drafts: Sequence[CorpusDraft],
    excluded: frozenset[str],
    season: str,
) -> TeamStyles | None:
    """Where each team of ``mates`` starts for the draft of ``season``; ``None`` when past
    drafts say nothing of anyone. People in ``excluded`` start like anyone else."""
    if not mates or not drafts:
        return None
    # Only who is who and which season: the past drafts carry their own settings.
    context = DraftContext(
        platform=Platform.SLEEPER,
        draft_id="espn-styles",
        league_id=None,
        league_name="ESPN league",
        season=season,
        league_kind=LeagueKind.REDRAFT,
        status=DraftStatus.DRAFTING,
        roster=RosterRequirements(slots={RosterSlot.BENCH: 1}),
        scoring=ScoringSettings(),
        settings=DraftSettings(draft_type=DraftType.SNAKE, teams=max(len(mates), 2), rounds=1),
        managers=tuple(Manager(platform_id=m.manager_id, user_id=m.account) for m in mates),
    )
    priors, report = starting_points(
        model,
        context,
        [PastDraft(d) for d in drafts],
        book,
        dataset=DatasetConfig(max_rounds=max_rounds),
        exclude=excluded,
    )
    if not priors:
        return None
    return TeamStyles(
        model=model_mark(model),
        seasons=len(report.seasons),
        priors={team: tuple(float(v) for v in values) for team, values in priors.items()},
        same_league=tuple(sorted(getattr(priors, "same_league", ()))),
    )
