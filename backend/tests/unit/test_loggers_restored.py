"""Every test leaves the loggers as it found them (tests/loggers.py)."""

from __future__ import annotations

import logging

from tests.loggers import restored_loggers


def test_what_a_test_changes_is_put_back() -> None:
    logger = logging.getLogger("ontheclock.test_loggers_restored")
    logger.setLevel(logging.WARNING)
    assert not logger.isEnabledFor(logging.INFO)
    with restored_loggers():
        logger.setLevel(logging.DEBUG)
        logger.propagate = False
        logger.disabled = True
        made = logging.getLogger("ontheclock.test_loggers_restored.made_inside")
        made.setLevel(logging.ERROR)
    assert (logger.level, logger.propagate, logger.disabled) == (logging.WARNING, True, False)
    assert not logger.isEnabledFor(logging.INFO)
    assert made.level == logging.NOTSET
