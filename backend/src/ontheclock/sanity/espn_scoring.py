"""ESPN's standard league scoring, as a real ESPN mock draft room listed it.

Recorded in December 2026 from a public 12-team PPR mock (the one in
``tests/fixtures/espn``): ``statId:points``, and what a D/ST earns after a slash (ESPN
files that under ``pointsOverrides["16"]``, lineup slot 16 being D/ST, with ``points``
0). The sanity checker's ESPN league scores with it, through the ESPN adapter, so that
the advice is checked on scoring as an ESPN league really sends it.
"""

from __future__ import annotations

from ontheclock.adapters.espn.schemas import EspnScoringItem

STANDARD_MOCK_SCORING = (
    "20:-2 72:-2 85:-1 89:0/5 90:0/4 91:0/3 92:0/1 95:0/2 96:0/2 97:0/2 98:0/2 99:0/1 "
    "123:0/-1 124:0/-3 125:0/-5 128:0/5 129:0/3 130:0/2 132:0/-1 133:0/-3 134:0/-5 "
    "135:0/-6 136:0/-7 3:0.04 24:0.1 42:0.1 53:1 86:1 209:1/1 19:2 26:2 44:2 206:2/2 80:3 "
    "4:4 77:4 198:5 25:6 43:6 63:6 93:6/6 101:6/6 102:6/6 103:6/6 104:6/6 201:6"
)


RECEPTIONS = 53
"""ESPN's stat id for a reception; ``pointsOverrides["6"]`` on it is a TE premium."""


def standard_mock_items(
    reception: float | None = None, te_premium: float = 0.0
) -> list[EspnScoringItem]:
    """:data:`STANDARD_MOCK_SCORING` as the scoring items ESPN's API gives. With
    ``reception``, receptions pay that instead (0.5: half PPR; 0: standard), and a
    ``te_premium`` is added for a tight end's, as ESPN files one (lineup slot 6)."""
    items = []
    for word in STANDARD_MOCK_SCORING.split():
        stat, _, rest = word.partition(":")
        points, _, defense = rest.partition("/")
        overrides = {"16": float(defense)} if defense else {}
        if int(stat) == RECEPTIONS and reception is not None:
            points = str(reception)
        if int(stat) == RECEPTIONS and te_premium:
            overrides["6"] = float(points) + te_premium
        items.append(
            EspnScoringItem.model_validate(
                {"statId": int(stat), "points": float(points), "pointsOverrides": overrides}
            )
        )
    return items
