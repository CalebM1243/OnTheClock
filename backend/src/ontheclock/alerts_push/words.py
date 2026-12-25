"""Words of the alert lines that a shortened message looks for
(:func:`~ontheclock.alerts_push.loop._compose`): one place, so the writer and the reader
can't drift apart (issue #1287). No imports, so any module here may use it."""

AGE_LINE = "As of ESPN at "
"""How an ESPN league's "as of" line starts; a shortened message keeps it."""
NOBODY_TO_FILL = "No one on your bench can fill in"
THEN_START = " Start "
"""Between what is wrong with a starter and who covers him."""
