"""How long a kept ESPN read lives (docs/DATA_MAP.md)."""

WEEK_SECONDS = 7 * 24 * 3600.0
"""A read of a league whose season is on: older than this, the page asks for a new one."""
SEASON_OVER_SECONDS = 180 * 24 * 3600.0
"""The history read of a league whose season is over (issue #813): people look back at
it for months, and it never changes again. The waivers read keeps the week."""
LAST_SEASON_SECONDS = 400 * 24 * 3600.0
"""A finished ESPN league's teams, settings and draft (issue #3044): nobody opens a finished
league on ESPN, and people practice against it until it is renewed and read again."""
UNDRAFTED_SECONDS = 100 * 24 * 3600.0
"""The waivers and scouting reads of a league that has not drafted this season (issue
#997): time away from the computer in the summer must not make the league look as if it
was never read. ESPN leagues are renewed from June and draft until early September
(issue #1616). Nothing in them changes before the draft. The one place that says it:
the memory stores and the file (:mod:`ontheclock.league_copies`) take it from here."""


def keep_for(drafted: bool | None) -> float:
    """How long a waivers or scouting read lives. ``drafted`` is what the extension
    said (``False``: the league has not drafted); ``None`` (an older extension) is
    treated as drafted."""
    return UNDRAFTED_SECONDS if drafted is False else WEEK_SECONDS
