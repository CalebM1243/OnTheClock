"""nflverse data for the in-house projection system (docs/PROJECTIONS.md).

* :mod:`ontheclock.nflverse.tables`: which tables exist, where they live, what each
  season file must contain.
* :mod:`ontheclock.nflverse.cache`: a download cache with a manifest (hash, size, rows,
  fetch time) so a past-preseason rebuild can be reproduced.
* :mod:`ontheclock.nflverse.check`: row-count checks per season, failing loudly on gaps.
"""
