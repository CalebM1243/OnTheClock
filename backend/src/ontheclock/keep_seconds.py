"""How long a kept ESPN read lives (docs/DATA_MAP.md)."""

WEEK_SECONDS = 7 * 24 * 3600.0
"""A read of a league whose season is on: older than this, the page asks for a new one."""
SEASON_OVER_SECONDS = 180 * 24 * 3600.0
"""The history read of a league whose season is over (issue #813): people look back at
it for months, and it never changes again. The waivers read keeps the week."""
