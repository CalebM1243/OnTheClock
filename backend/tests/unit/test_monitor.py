"""The server's watch on itself (``ontheclock.monitor``) and what /healthz shows of it."""

from __future__ import annotations

import logging
import logging.config
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from uvicorn.config import LOGGING_CONFIG

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.monitor import ERRORS, SLOW_ADVICE, Monitor, MonitorLimits, counting_errors
from tests.conftest import FakeSleeperAPI


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_a_quiet_server_is_ok() -> None:
    health = Monitor().health()
    assert (health.status, health.alerts) == ("ok", ())


def test_three_errors_in_the_hour_raise_the_alert_until_they_are_an_hour_old() -> None:
    clock = Clock()
    monitor = Monitor(clock=clock)
    monitor.error()
    monitor.error()
    assert monitor.health().alerts == ()  # two may be flukes
    clock.now += 1800
    monitor.error()
    assert (monitor.health().status, monitor.health().alerts) == ("degraded", (ERRORS,))
    clock.now += 1801  # the first two are past the hour
    assert monitor.health().alerts == ()


def test_slow_advice_is_judged_by_its_90th_percentile_once_there_are_enough() -> None:
    clock = Clock()
    monitor = Monitor(clock=clock)
    for _ in range(4):
        monitor.advice(30.0)
    assert monitor.health().alerts == ()  # four are too few to judge
    for _ in range(36):
        monitor.advice(1.0)
    assert monitor.health().alerts == ()  # 4 slow in 40: the 90th percentile is fast
    for _ in range(2):
        monitor.advice(9.0)
    assert monitor.health().alerts == (SLOW_ADVICE,)  # 6 slow in 42
    clock.now += 3601
    assert monitor.health().alerts == ()


def test_slow_advice_counts_for_an_hour_late_in_the_servers_life_too() -> None:
    """The window is measured on when advice was timed, not on how long it took: a
    server up for many hours (a monotonic clock far past the hour) still raises the
    alert on fresh slow advice, and drops it only once that advice is an hour old."""
    clock = Clock()
    clock.now = 50_000.0
    monitor = Monitor(MonitorLimits(advice_samples=1), clock=clock)
    monitor.advice(30.0)
    clock.now += 3599
    assert monitor.health().alerts == (SLOW_ADVICE,)
    clock.now += 2
    assert monitor.health().alerts == ()


def test_the_threshold_itself_is_not_slow_and_nonsense_times_are_ignored() -> None:
    monitor = Monitor(MonitorLimits(advice_samples=1))
    monitor.advice(8.0)
    monitor.advice(float("nan"))
    monitor.advice(-1.0)
    monitor.advice(float("inf"))
    assert monitor.health().alerts == ()
    monitor.advice(8.01)
    assert monitor.health().alerts == (SLOW_ADVICE,)


def test_both_alerts_at_once() -> None:
    monitor = Monitor(MonitorLimits(error_alert=1, advice_samples=1))
    monitor.error()
    monitor.advice(60.0)
    assert monitor.health().alerts == (ERRORS, SLOW_ADVICE)


def test_what_is_kept_is_bounded() -> None:
    monitor = Monitor(MonitorLimits(max_events=10, error_alert=11))
    for _ in range(1000):
        monitor.error()
    assert monitor.health().alerts == ()  # only ten are kept: under the eleven needed


@pytest.mark.parametrize(
    "bad",
    [
        {"window_seconds": 0},
        {"slow_advice_seconds": -1},
        {"advice_quantile": 0},
        {"advice_quantile": 1.5},
        {"error_alert": 0},
        {"advice_samples": 0},
        {"max_events": 0},
    ],
)
def test_limits_cannot_be_configured_away(bad: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="must be"):
        MonitorLimits(**bad)  # type: ignore[arg-type]


def test_error_log_records_anywhere_count_only_while_counting() -> None:
    monitor = Monitor(MonitorLimits(error_alert=2))
    elsewhere = logging.getLogger("ontheclock.somewhere")
    with counting_errors(monitor):
        elsewhere.warning("a warning is not an error")
        elsewhere.error("one")
        try:
            raise RuntimeError("boom")
        except RuntimeError:
            elsewhere.exception("two")
    elsewhere.error("after: not counted")
    assert monitor.health().alerts == (ERRORS,)
    monitor2 = Monitor(MonitorLimits(error_alert=1))
    with counting_errors(monitor2):
        pass
    elsewhere.error("not counted by a monitor that stopped counting")
    assert monitor2.health().alerts == ()


def test_one_count_left_listening_does_not_use_up_anothers_errors() -> None:
    elsewhere = logging.getLogger("ontheclock.somewhere")
    first, second = Monitor(MonitorLimits(error_alert=1)), Monitor(MonitorLimits(error_alert=1))
    with counting_errors(first), counting_errors(second):
        elsewhere.error("both count it")
    assert first.health().alerts == second.health().alerts == (ERRORS,)


def test_healthz_says_ok_then_degraded_with_the_alert_names_only(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    with TestClient(create_app(Settings(environment="test"))) as api:
        body = api.get("/healthz").json()
        assert (body["health"], body["alerts"]) == ("ok", [])
        for n in range(3):
            logging.getLogger("ontheclock.test").error("draft d%d failed: secret detail", n)
        body = api.get("/healthz").json()
        assert (body["health"], body["alerts"]) == ("degraded", ["errors"])
        assert "secret" not in str(body)
        assert "d1" not in str(body)


@pytest.fixture
def uvicorn_logging() -> Iterator[None]:
    """Logging as ``uvicorn ...`` sets it up (the Dockerfile's command): ``uvicorn``
    keeps its records from the root. Put back as it was after."""
    names = ("uvicorn", "uvicorn.error", "uvicorn.access")
    saved = {
        name: (lg.handlers[:], lg.propagate, lg.level)
        for name in names
        if (lg := logging.getLogger(name))
    }
    logging.config.dictConfig(LOGGING_CONFIG)
    try:
        yield
    finally:
        for name, (handlers, propagate, level) in saved.items():
            lg = logging.getLogger(name)
            lg.handlers[:] = handlers
            lg.propagate, lg.level = propagate, level


def test_uvicorns_unhandled_exceptions_count_though_they_never_reach_the_root(
    uvicorn_logging: None,
) -> None:
    assert logging.getLogger("uvicorn").propagate is False  # the trap
    monitor = Monitor(MonitorLimits(error_alert=3))
    with counting_errors(monitor):
        for _ in range(3):
            logging.getLogger("uvicorn.error").error("Exception in ASGI application")
    assert monitor.health().alerts == (ERRORS,)
    after = Monitor(MonitorLimits(error_alert=1))
    with counting_errors(after):
        pass
    logging.getLogger("uvicorn.error").error("not counted once it stopped counting")
    assert after.health().alerts == ()


def test_a_record_seen_twice_on_its_way_up_is_one_error() -> None:
    # Without uvicorn's setup, ``uvicorn`` passes records up: the handler on it and the
    # one on the root see the same record.
    monitor = Monitor(MonitorLimits(error_alert=2))
    uvicorn = logging.getLogger("uvicorn")
    propagate, uvicorn.propagate = uvicorn.propagate, True
    try:
        with counting_errors(monitor):
            logging.getLogger("uvicorn.error").error("one")
    finally:
        uvicorn.propagate = propagate
    assert monitor.health().alerts == ()
