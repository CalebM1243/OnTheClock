"""Keep Windows awake while a queued job runs, and only then.

A retrain can run for hours; without this, Windows may go to sleep in the middle of
one. While a job runs the runner asks Windows (``SetThreadExecutionState`` with
``ES_CONTINUOUS | ES_SYSTEM_REQUIRED``) not to sleep on its own, and gives the request
back when the job ends (always, whatever the first call returned), whether it finished,
failed, hit its time limit or the runner was interrupted. The screen may still turn off,
no power setting is changed, and a closed laptop lid still sleeps. Off Windows (and when
the call fails) it does nothing.

The call is per thread, so the request and its release are made by the same thread.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager

log = logging.getLogger(__name__)

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001

SetState = Callable[[int], int]


def _windows_set_state(flags: int) -> int:  # pragma: no cover - needs Windows
    import ctypes

    return int(ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags)))  # type: ignore[attr-defined,unused-ignore]


def _default_set_state() -> SetState | None:
    return _windows_set_state if sys.platform == "win32" else None


@contextmanager
def keep_awake(set_state: SetState | None = None) -> Iterator[None]:
    """Ask Windows to stay awake for the body of the ``with``; never raises itself.

    ``set_state`` stands in for the Windows call (tests); by default it is the real one
    on Windows and nothing elsewhere.
    """
    call = set_state if set_state is not None else _default_set_state()
    if call is not None:
        try:
            call(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        except Exception as exc:
            log.warning("could not ask Windows to stay awake: %s", exc)
    try:
        yield
    finally:
        # Always given back when there is a call: Windows reports the *previous* state,
        # which can't tell a refusal from success, and ES_CONTINUOUS alone is harmless
        # when nothing was asked.
        if call is not None:
            try:
                call(ES_CONTINUOUS)
            except Exception as exc:
                log.warning("could not give the stay-awake request back: %s", exc)
