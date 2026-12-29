"""Words of the alert lines that a shortened message looks for
(:func:`~ontheclock.alerts_push.loop._compose`): one place, so the writer and the reader
can't drift apart (issue #1287). No imports, so any module here may use it."""

AGE_LINE = "From ESPN, "
"""How an ESPN league's "as of" line starts; a shortened message keeps it."""
SEEN_LINE = "From Yahoo, "
"""The same for a Yahoo lineup that was read at an earlier check."""
NOBODY_TO_FILL = "No one on your bench can fill in"
THEN_START = " Start "
"""Between what is wrong with a starter and who covers him."""
PICKUP = ". Add free agent "
"""Between "nobody on the bench" and the free player who can fill the spot."""
OPEN_SATURDAY = "Open your league on ESPN before Sunday, so your lineup can be checked."
"""The Saturday evening message's line for an ESPN league not read this NFL week."""
NOT_READ = ("Couldn't check ", "Open your league ")
"""How a line starts when it holds nothing to do, only that a league wasn't read."""

DROP_FIRST = "Drop a player first: "
LOCKED = f"{DROP_FIRST}your lineup is locked."
"""Before everything else said of a Sleeper team with too many players (issue #1634)."""
PICKUPS_LOCKED = f"{DROP_FIRST}your pickups are locked."
"""The same, before moves that only add players."""


def stop(text: str) -> str:
    """``text`` as a sentence: a full stop after it, unless it already ends with one
    ("Add free agent Tyrone Tracy Jr." not "... Jr..")."""
    return text if text.endswith(".") else f"{text}."
