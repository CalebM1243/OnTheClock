"""The plan's bids on three fixed boards against bids from the research code.

The expected bids were not made by ``recommend.auction_plan``: they come from the code
the method was measured with (a separate C++ kernel for the tables and its own headroom,
spread and price-draw formulas), given the same boards and the same standard normal draws.
So a changed number here means the advice no longer bids as measured: headroom, price
noise, the worth of a backup, the superflex, the money scale.
"""

from __future__ import annotations

import math

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.domain.models import RosterRequirements
from ontheclock.recommend.auction_plan import plan_bids
from ontheclock.recommend.team import Asset, TeamModel
from ontheclock.valuation.replacement import ReplacementLevels

QB, RB, WR, TE, K, DEF = (
    Position.QB,
    Position.RB,
    Position.WR,
    Position.TE,
    Position.K,
    Position.DEF,
)

PLAYERS = {
    # position: how many, the first one's points, points less each, price of the first and
    # how fast prices fall
    QB: (30, 360.0, 7.0, 35.0, 8.0),
    RB: (50, 290.0, 4.5, 60.0, 12.0),
    WR: (55, 280.0, 3.6, 55.0, 14.0),
    TE: (20, 220.0, 6.0, 30.0, 5.0),
    K: (12, 150.0, 2.0, 3.0, 6.0),
    DEF: (12, 140.0, 3.0, 3.0, 6.0),
}
LEVELS = ReplacementLevels(
    points={QB: 260.0, RB: 150.0, WR: 160.0, TE: 130.0, K: 132.0, DEF: 120.0},
    starters={},
    waiver={QB: 220.0, RB: 110.0, WR: 120.0, TE: 100.0, K: 126.0, DEF: 110.0},
    spread={QB: 0.14, RB: 0.37, WR: 0.27, TE: 0.27},
    wire_access={QB: 0.6, RB: 0.1, WR: 0.25, TE: 0.4, K: 1.0, DEF: 1.0},
)


class GoldenBoard:
    def __init__(
        self,
        lineup: dict[str, int],
        *,
        spots: int,
        money: int,
        budget_room: int,
        held: tuple[str, ...] = (),
    ) -> None:
        self.roster = RosterRequirements(slots={RosterSlot[s]: n for s, n in lineup.items()})
        self.spots, self.money, self.budget_room = spots, money, budget_room
        players: dict[str, Asset] = {}
        self.prices: dict[str, float] = {}
        for position, (count, first, step, dear, fall) in PLAYERS.items():
            for n in range(count):
                key = f"{position.value.lower()}{n}"
                players[key] = Asset(
                    player_id=key, name=key, position=position, points=first - step * n
                )
                self.prices[key] = max(1.0, dear * math.exp(-n / fall))
        self.mine = [players.pop(key) for key in held]
        self.available = list(players.values())


BOARDS = {
    "12 teams, one QB": GoldenBoard(
        {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "K": 1, "DEF": 1, "BENCH": 5},
        spots=14,
        money=186,
        budget_room=2400,
    ),
    "14 teams, superflex, three held": GoldenBoard(
        {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPER_FLEX": 1, "BENCH": 6},
        spots=11,
        money=150,
        budget_room=2800,
        held=("rb3", "wr7", "qb5"),
    ),
    "12 teams, superflex, no flex": GoldenBoard(
        {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "SUPER_FLEX": 1, "BENCH": 5},
        spots=11,
        money=189,
        budget_room=2400,
    ),
    "8 teams, $100 each": GoldenBoard(
        {"QB": 1, "RB": 1, "WR": 1, "FLEX": 1, "BENCH": 3},
        spots=5,
        money=60,
        budget_room=800,
    ),
}
EXPECTED: dict[str, dict[str, float]] = {
    "12 teams, one QB": {
        "rb0": 49.066,
        "rb1": 46.133,
        "rb2": 43.634,
        "rb3": 41.938,
        "rb4": 39.025,
        "rb5": 36.602,
        "rb6": 34.754,
        "rb11": 23.227,
        "rb16": 14.104,
        "rb21": 7.554,
        "rb26": 4.31,
        "rb31": 1.332,
        "rb36": 0.302,
        "rb40": 0.129,
        "wr0": 44.054,
        "wr1": 42.525,
        "wr2": 41.329,
        "wr3": 39.701,
        "wr4": 37.24,
        "wr5": 35.526,
        "wr6": 33.661,
        "wr11": 23.828,
        "wr16": 14.634,
        "wr21": 9.08,
        "wr26": 5.536,
        "wr31": 2.764,
        "wr36": 1.004,
        "wr41": 0.286,
        "qb0": 33.896,
        "qb1": 30.009,
        "qb2": 27.318,
        "qb3": 23.877,
        "qb4": 18.117,
        "qb5": 14.728,
        "qb6": 10.976,
        "qb11": 2.825,
        "qb16": 0.761,
        "te0": 25.202,
        "te1": 22.081,
        "te2": 18.948,
        "te3": 15.73,
        "te4": 12.623,
        "te5": 9.267,
        "te6": 6.967,
        "te11": 1.796,
        "def0": 4.742,
        "def1": 2.495,
        "def2": 1.049,
        "k0": 4.405,
        "k1": 2.713,
        "k2": 1.382,
        "k3": 0.55,
        "k4": 0.173,
        "qb20": 0.0,
        "qb29": 0.0,
        "te19": 0.0,
        "def4": 0.0,
    },
    "14 teams, superflex, three held": {
        "rb0": 47.455,
        "rb1": 45.273,
        "rb2": 42.933,
        "rb4": 39.677,
        "rb5": 36.573,
        "rb6": 34.728,
        "rb7": 30.611,
        "rb12": 18.761,
        "rb17": 11.404,
        "rb22": 6.282,
        "rb27": 3.174,
        "rb32": 1.864,
        "rb37": 0.448,
        "wr0": 43.687,
        "wr1": 41.763,
        "wr2": 39.82,
        "wr3": 38.718,
        "wr4": 36.316,
        "wr5": 34.774,
        "wr6": 31.826,
        "wr12": 19.11,
        "wr17": 12.411,
        "wr21": 8.887,
        "wr27": 5.001,
        "wr32": 2.538,
        "wr37": 0.971,
        "wr42": 0.277,
        "qb0": 35.782,
        "qb1": 30.149,
        "qb2": 27.033,
        "qb3": 23.339,
        "qb4": 17.899,
        "qb6": 9.74,
        "qb7": 7.101,
        "qb12": 2.554,
        "qb17": 0.852,
        "te0": 25.14,
        "te1": 21.132,
        "te2": 19.099,
        "te3": 14.892,
        "te4": 12.505,
        "te5": 9.129,
        "te6": 6.532,
        "te12": 0.74,
        "qb19": 0.0,
        "qb28": 0.0,
        "wr43": 0.0,
        "k1": 0.0,
        "k10": 0.0,
        "def7": 0.0,
    },
    "12 teams, superflex, no flex": {
        "rb0": 47.799,
        "rb1": 45.761,
        "rb2": 43.243,
        "rb3": 41.042,
        "rb4": 40.255,
        "rb5": 37.132,
        "rb6": 34.977,
        "rb11": 21.611,
        "rb16": 12.613,
        "rb21": 7.155,
        "rb26": 3.62,
        "rb31": 0.88,
        "wr0": 44.054,
        "wr1": 42.194,
        "wr2": 40.271,
        "wr3": 38.7,
        "wr4": 37.079,
        "wr5": 35.466,
        "wr6": 33.12,
        "wr11": 23.602,
        "wr16": 13.422,
        "wr22": 9.095,
        "wr26": 5.102,
        "wr31": 1.667,
        "wr36": 0.144,
        "qb0": 38.177,
        "qb1": 34.073,
        "qb2": 29.419,
        "qb3": 26.192,
        "qb4": 22.876,
        "qb5": 18.008,
        "qb6": 13.139,
        "qb11": 0.901,
        "te0": 24.12,
        "te1": 20.955,
        "te2": 19.35,
        "te3": 15.207,
        "te4": 12.037,
        "te5": 9.246,
        "te6": 7.203,
        "te13": 0.606,
        "qb15": 0.0,
        "qb24": 0.0,
        "rb39": 0.0,
        "wr40": 0.0,
        "te19": 0.0,
        "k8": 0.0,
    },
    "8 teams, $100 each": {
        "rb0": 33.163,
        "rb1": 32.631,
        "rb2": 31.523,
        "rb3": 30.528,
        "rb4": 28.965,
        "rb5": 27.715,
        "rb6": 26.757,
        "rb11": 22.161,
        "rb16": 14.581,
        "rb21": 8.492,
        "rb26": 5.11,
        "rb31": 2.529,
        "rb36": 0.312,
        "wr0": 31.482,
        "wr1": 30.834,
        "wr2": 29.955,
        "wr3": 28.81,
        "wr4": 27.791,
        "wr5": 26.801,
        "wr6": 25.871,
        "wr11": 21.666,
        "wr16": 16.264,
        "wr21": 11.116,
        "wr26": 5.163,
        "wr31": 2.164,
        "wr36": 0.755,
        "wr41": 0.139,
        "qb0": 26.009,
        "qb1": 24.223,
        "qb2": 22.195,
        "qb3": 20.654,
        "qb4": 18.878,
        "qb5": 16.451,
        "qb6": 13.491,
        "qb11": 1.828,
        "qb16": 0.135,
        "te0": 15.067,
        "te1": 13.409,
        "te2": 11.159,
        "te3": 9.78,
        "te4": 7.699,
        "te5": 5.29,
        "te6": 3.996,
        "te11": 0.833,
        "te17": 0.137,
        "qb18": 0.0,
        "qb27": 0.0,
        "wr44": 0.0,
        "k6": 0.0,
        "def3": 0.0,
    },
}


@pytest.mark.parametrize("name", BOARDS)
def test_the_bids_are_the_research_codes(name: str) -> None:
    board = BOARDS[name]
    bids = plan_bids(
        TeamModel(board.roster, LEVELS),
        LEVELS,
        board.mine,
        board.available,
        board.prices,
        roster=board.roster,
        spots=board.spots,
        money=board.money,
        budget_room=board.budget_room,
    )
    assert bids is not None
    expected = EXPECTED[name]
    assert {key: bids[key] for key in expected} == pytest.approx(expected, abs=0.02)
