"""Question 7 of the 2026 league test (issue #732): the new waiver version (Wednesday
and Sunday noon, a floor of 2, up to 4 moves, the Wednesday forecast) against the floor
of 6 read on Wednesday only, on competitive managers' seats.

A port of the replay the version was tested with, with its rules unchanged. It differs
from :mod:`ontheclock.waivers.replay` on purpose: every real move happens at the minute
it went through, and each look sees only what was out at that moment."""
