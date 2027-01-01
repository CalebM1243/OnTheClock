"""Our own forecast of this week's points, a stand-in for Sleeper's weekly number (#619).

A fixed linear formula per position over free data (nflverse, ffopportunity, DynastyProcess).
It beat the season-long estimate (``FORM``) on 2025 and 2026 and was level with Sleeper's
own weekly number on both (squared error 41.79 against 41.75, #620), so it only stands in
when that one can't be read.

* :mod:`~ontheclock.waivers.own_week.model` -- the formula and the chance to play
* :mod:`~ontheclock.waivers.own_week.features` -- what was known before the week
* :mod:`~ontheclock.waivers.own_week.files` -- downloading and reading the public files

Points are PPR, for QB, RB, WR and TE. The constants are frozen: no tuning.
The preseason ranks behind it are for personal use only.
"""

from ontheclock.waivers.own_week.features import Forecast, UnavailableError, forecast
from ontheclock.waivers.own_week.files import OwnWeekStore
from ontheclock.waivers.own_week.model import league_points

__all__ = ["Forecast", "OwnWeekStore", "UnavailableError", "forecast", "league_points"]
