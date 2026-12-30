"""Loggers as they were, after each test (tests/conftest.py).

A level, ``propagate`` or ``disabled`` left changed outlives its test: whatever runs next
in the same worker may write lines it didn't expect, or lose lines it reads. The server's
own start-up sets some, so does a command line run, and so does uvicorn.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager


def _loggers() -> list[logging.Logger]:
    named = list(logging.root.manager.loggerDict.values())
    return [logging.root, *(one for one in named if isinstance(one, logging.Logger))]


def _ours(logger: logging.Logger) -> bool:
    return logger.name == "ontheclock" or logger.name.startswith("ontheclock.")


@contextmanager
def restored_loggers() -> Iterator[None]:
    """Put every logger there was at the start back, and the app's own first made inside to
    how a new one is. A library's, first made inside, is left as the library set it up."""
    before = [(one, one.level, one.propagate, one.disabled) for one in _loggers()]
    known = {one for one, *_ in before}
    try:
        yield
    finally:
        new = (one for one in _loggers() if one not in known)
        before += [(one, logging.NOTSET, True, False) for one in new if _ours(one)]
        for logger, level, propagate, disabled in before:
            if logger.level != level:
                logger.setLevel(level)  # not by assignment: the cached answers go too
            logger.propagate, logger.disabled = propagate, disabled
