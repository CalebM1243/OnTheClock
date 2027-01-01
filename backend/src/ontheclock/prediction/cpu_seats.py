"""The platform's computer: the seats of a Sleeper or ESPN mock, and autopick in an
ESPN room.

A Sleeper mock fills every seat nobody joined with its computer, and says which seats
those are before the first pick: the draft has no league and the seat has no account.
Two things about such a seat are then known that the fitted model does not know:

* **It is on autopick for certain.** The model's autopick style holds about one seat
  in a hundred of the league drafts it was fitted on, and no empty-seat share is
  adopted in training (an empty team in a league is often drafted by hand). Starting
  a mock's computer seats there, their picks never moved the belief past a tenth: the
  fitted autopick style explains the computer too poorly to win the argument.
* **How the computer drafts.** It goes down the room's own list (the one for the
  draft's scoring), but not strictly (the first player left about one pick in four,
  one of the first five about three in four), it leaves kickers and defenses to the
  last rounds unless the list brings them up, and it rarely takes a second quarterback
  or tight end early. :data:`SLEEPER_CPU_STYLE` is the autopick style refitted on the
  computer's picks alone: the same free weights as in training
  (:func:`~ontheclock.prediction.models.autopick_free_mask`), fitted on the 600
  computer picks of four real mocks (December 2026; two 10-team standard, two 12-team
  PPR).

Measured on those mocks, each scored with a style fitted on the mocks of the *other*
format only, availability odds at the person's own turns (70 players a turn): Brier
0.049 as the model was, 0.042 with the seats started on autopick, 0.035 with this
style as well; lower in each of the four. The corpus holds no mocks (every draft in it
has a league), so the backtest neither sees nor is changed by this.

**ESPN rooms** all get the style. ESPN's computer drafts the same way down ESPN's own
ranking: on the first recorded ESPN mock (12-team PPR, December 2026, eleven computer
seats; no part of the fit), the style alone took the availability Brier at the
person's turns from 0.0550 to 0.0496 (change -0.0055, 95% interval -0.0096 to -0.0020
resampling the 15 turns; better at 14 of them) and the others' picks from 2.56 to
2.39 nats, because their picks now show them to be on autopick by the later rounds.

**An ESPN mock's computer seats get the start as well.** A room from ESPN's mock
lobby says so in its league settings, and its computer teams have no owner; the
extension passes both on, and only such a room sets ``Manager.has_account`` on ESPN
(a real league's team without an owner is drafted by hand or by the commissioner, as
in a Sleeper league, and an older extension says nothing). Measured on two recorded
ESPN mocks, both 12-team PPR with eleven computer seats and neither part of the fit:
the availability Brier at the person's turns went from 0.0496 to 0.0386 on the first
and from 0.0449 to 0.0343 on the second (change -0.0106, 95% interval -0.0182 to
-0.0044 resampling the 15 turns; better at 12 of them; the others' picks from 2.38 to
2.06 nats).

An empty team in a real Sleeper league keeps the fitted style and the model's own
start: on 300 held-out 2026 league drafts the computer's style changed nothing (all
picks -0.0002 nats, the 2,045 picks of seats without an account -0.002) and starting
those seats at even odds of autopick cost 0.02 to 0.04 there. They are mostly drafted
by hand.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from ontheclock.domain.enums import Platform
from ontheclock.domain.models import DraftContext
from ontheclock.prediction.features import FEATURE_NAMES, Weights
from ontheclock.prediction.models import LogitMixture, PickModel

SLEEPER_CPU_SHARE = 0.98
"""Where a computer seat's belief starts: on autopick, short of certain so that picks
no list explains (a person who took the seat over without the room saying so) can
still move it. Not fitted: 0.90, 0.98 and 0.999 scored the same on the four mocks."""

SLEEPER_CPU_STYLE: dict[str, float] = {
    "intercept_g0": -0.1300,
    "intercept_g1": 0.0032,
    "intercept_g2": -0.1963,
    "intercept_g3": -0.3903,
    "intercept_g4": 1.1351,
    "intercept_g5": -0.4216,
    "final_two_rounds_g0": 0.1013,
    "final_two_rounds_g1": -0.9655,
    "final_two_rounds_g2": -1.4304,
    "final_two_rounds_g3": -1.7738,
    "final_two_rounds_g4": 1.4980,
    "final_two_rounds_g5": 2.5704,
    "has_starters_g0": -1.2268,
    "has_starters_g1": -0.5432,
    "has_starters_g2": -0.3439,
    "has_starters_g3": -1.3959,
    "has_starters_g4": -0.0206,
    "has_starters_g5": -2.7299,
    "two_spare_g1": -0.3838,
    "two_spare_g2": -0.6732,
    "no_slot": -8.1238,
    "log_rank": -1.7136,
    "rank1": -1.0506,
    "rank_le3": -0.1607,
    "rank_le10": 0.2427,
    "log_rank_past10": -2.6345,
}
"""The computer's style by feature name; every other weight is zero, as for the
fitted autopick style. By name, so that features added later leave it as it is."""


def cpu_style() -> Weights:
    """:data:`SLEEPER_CPU_STYLE` as weights."""
    unknown = set(SLEEPER_CPU_STYLE) - set(FEATURE_NAMES)
    if unknown:  # pragma: no cover - a renamed feature; the unit test names it
        raise ValueError(f"the computer's style names unknown features: {sorted(unknown)}")
    return Weights.from_vector(
        np.array([SLEEPER_CPU_STYLE.get(name, 0.0) for name in FEATURE_NAMES])
    )


def has_cpu_seats(context: DraftContext) -> bool:
    """Whether the computer drafts for some seat from the first pick to the last: a
    Sleeper mock (no league) or an ESPN mock with a seat no account holds. An ESPN
    room says whether a seat has an account only when it is a mock (see
    :func:`ontheclock.adapters.espn.mapping.build_context`), so there the seats alone
    decide."""
    if not any(manager.has_account is False for manager in context.managers):
        return False
    if context.platform is Platform.SLEEPER:
        return context.league_id is None
    # ESPN says it in a mock lobby. Yahoo's room has not been recorded (#1133), so no
    # seat of a Yahoo draft is taken to be the computer's.
    return context.platform is Platform.ESPN


def model_for_room(model: PickModel, context: DraftContext) -> PickModel:
    """``model`` as it should read ``context``'s room: in a room with computer seats
    (:func:`has_cpu_seats`) its autopick style is the computer's and a seat without an
    account starts on it; in any other ESPN or Yahoo room its autopick style is the computer's
    and every seat starts as usual; in any other room, and for a model without an
    autopick style, ``model`` itself. The seats people hold keep their usual start
    (autopick at the model's small share), so one who leaves is drafted for in the
    same way."""
    if not isinstance(model, LogitMixture) or model.autopick is None:
        return model
    if has_cpu_seats(context):
        # Sharing beliefs across the room, and a start by format, were measured on
        # league drafts: a room of computer seats would pull its people towards them.
        return replace(
            model,
            autopick=cpu_style(),
            empty_seat_autopick=SLEEPER_CPU_SHARE,
            room_share=None,
            format_start=None,
        )
    if context.platform in (Platform.ESPN, Platform.YAHOO):
        # A Yahoo room's computer is taken to autopick as ESPN's does (#1134: the same
        # picks give the same odds); its own style is measured once a room is recorded.
        return replace(model, autopick=cpu_style())
    return model
