"""What a player is worth to a fantasy team: research findings combined into one number.

No model is called here and nothing is fetched. Research agents (a later piece) write
:class:`~ontheclock.valuation.findings.Finding` records; this package is the arithmetic
that turns a baseline projection plus those findings into risk-adjusted value over
replacement, for one league's settings and, during a draft, for the board as it stands.
"""
