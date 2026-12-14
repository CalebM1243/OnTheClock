"""Dynasty leagues: what a player is worth over several seasons, not one.

Redraft value asks what a player scores this season. A dynasty team keeps its players,
so the same question is asked for each season ahead and the answers are added up, the
later ones counting less. :mod:`ontheclock.dynasty.aging` gives the piece that turns
one season's points into the seasons after: how points change from one season to the
next with age, by position, fitted only on seasons before the one it is used for.
"""
