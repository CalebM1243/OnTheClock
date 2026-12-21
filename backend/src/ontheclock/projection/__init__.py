"""The in-house projection system (docs/PROJECTIONS.md, issue #412).

* :mod:`ontheclock.projection.asof`: the as-of dataset builder, the one door through which
  every projection model and backtest reads past data, so that nothing after the cutoff
  can reach a model.
"""
